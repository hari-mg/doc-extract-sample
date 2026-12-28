"""The shared counter on Cloud Run (SPEC section 9): the same store as memory or a file, kept in Firestore.

What the code must offer, in doc_extract/firestore.py:
  FirestoreStore(send, clock, sleep) with read(day) and update(day, change), all or nothing across machines
  StoreError, raised when Google says no or says nothing that can be used
"""
import json
import threading
import time
import unittest
from unittest import mock

import test_live
from fake_firestore import Google
from samples import ROOT  # noqa: F401  (puts the project on the path)

from doc_extract import adapters, firestore, limits
from doc_extract.model import Timeout

DAY = "2026-12-26"


def store(google=None, **more):
    google = google or Google()
    return firestore.FirestoreStore(google, **{"sleep": lambda s: None, **more}), google


def add(key, by=1):
    def change(record):
        record[key] = record.get(key, 0) + by
        return record[key]
    return change


class Keeping(unittest.TestCase):
    def test_a_day_with_nothing_reads_as_empty_and_writes_nothing(self):
        kept, google = store()
        self.assertEqual(kept.read(DAY), {})
        self.assertEqual(google.commits, 0)

    def test_a_change_is_kept_and_what_it_returns_is_given(self):
        kept, google = store()
        self.assertEqual(kept.update(DAY, add("readings")), 1)
        self.assertEqual(kept.update(DAY, add("readings")), 2)
        self.assertEqual((kept.read(DAY), google.record(DAY)), ({"readings": 2}, {"readings": 2}))

    def test_each_day_is_its_own_record(self):
        kept, google = store()
        kept.update(DAY, add("readings"))
        self.assertEqual(kept.read("2026-12-27"), {})

    def test_nothing_is_kept_when_the_change_raises(self):
        kept, google = store()
        kept.update(DAY, add("readings"))

        def change(record):
            record["readings"] = 99
            raise limits.Stop("used")

        with self.assertRaises(limits.Stop):
            kept.update(DAY, change)
        self.assertEqual((google.record(DAY), google.commits), ({"readings": 1}, 1))


class AnotherMachine(unittest.TestCase):
    def test_one_that_wrote_first_is_not_written_over(self):
        for already in (None, {"readings": 5}):
            with self.subTest(already=already):
                kept, google = store()
                if already:
                    google.put(DAY, already)
                google.before_commit.append(lambda: google.put(DAY, {"readings": 10, "theirs": 1}))
                self.assertEqual(kept.update(DAY, add("readings")), 11)
                self.assertEqual(google.record(DAY), {"readings": 11, "theirs": 1})

    def test_a_record_that_has_gone_is_made_again(self):
        kept, google = store()
        google.put(DAY, {"readings": 5})
        google.before_commit.append(google.documents.clear)
        self.assertEqual(kept.update(DAY, add("readings")), 1)

    def test_one_that_never_stops_writing_ends_as_busy_and_nothing_of_ours_is_kept(self):
        waits = []
        kept, google = store(sleep=waits.append)
        google.before_commit.extend(lambda n=n: google.put(DAY, {"theirs": n}) for n in range(100))
        with self.assertRaises(limits.Stop) as stopped:
            kept.update(DAY, add("readings"))
        self.assertEqual(stopped.exception.why, "busy")
        self.assertNotIn("readings", google.record(DAY))
        self.assertEqual(len(waits), firestore.TRIES - 1)
        self.assertTrue(all(0 <= one <= 2 for one in waits), waits)

    def test_two_at_once_from_two_machines_both_count(self):
        google = Google()
        kept = [store(google)[0] for _ in range(2)]
        google.tokens = 0
        for one in kept:  # one token each would do; the stand-in takes only the newest
            one.token = lambda: "token-0"
        def twenty(one):
            done = 0
            while done < 20:
                try:
                    one.update(DAY, add("readings"))
                    done += 1
                except limits.Stop:  # the other won five times running: nothing of this one was written
                    pass

        threads = [threading.Thread(target=twenty, args=(one,)) for one in kept]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(google.record(DAY), {"readings": 40})


class AnswersThatDoNotCome(unittest.TestCase):
    """A call that fails for a moment is tried again, and a change still lands once."""

    def test_a_write_that_landed_without_an_answer_is_not_applied_again(self):
        kept, google = store()
        google.fail["commit"] = ["lost"]
        self.assertEqual(kept.update(DAY, add("readings")), 1)
        self.assertEqual((google.record(DAY), google.commits), ({"readings": 1}, 1))

    def test_a_write_that_never_arrived_is_sent_again(self):
        for failure in ("silent", (503, "UNAVAILABLE"), (500, "INTERNAL"), (504, "DEADLINE_EXCEEDED"), (409, "ABORTED"),
                        (404, "NOT_FOUND")):
            with self.subTest(failure=failure):
                kept, google = store()
                google.fail["commit"] = [failure]
                self.assertEqual(kept.update(DAY, add("readings")), 1)
                self.assertEqual(google.record(DAY), {"readings": 1})

    def test_what_is_given_back_belongs_to_the_write_that_landed(self):
        kept, google = store()
        late, asked = [], []

        def send(url, headers, body, timeout):
            if url.endswith(":commit"):
                asked.append(body)
                if len(asked) == 1:  # it is still on its way when we give up on it
                    late.append((url, headers, body, timeout))
                    raise Timeout("no reply: TimeoutError")
                if late:
                    google(*late.pop())  # and lands just before the second
            return google(url, headers, body, timeout)

        kept.send = send
        tries = iter(["first", "second", "third"])

        def change(record):
            record["n"] = record.get("n", 0) + 1
            return next(tries)

        self.assertEqual((kept.update(DAY, change), google.record(DAY)), ("first", {"n": 1}))

    def test_a_look_that_fails_for_a_moment_is_tried_again(self):
        for failure in ("silent", (503, "UNAVAILABLE"), (500, "INTERNAL")):
            with self.subTest(failure=failure):
                kept, google = store()
                google.fail["batchGet"] = [failure]
                self.assertEqual(kept.read(DAY), {})

    def test_one_that_stays_down_is_an_error_and_not_busy(self):
        for verb, failure, kind in (("commit", "silent", Timeout), ("commit", (503, "UNAVAILABLE"), firestore.StoreError),
                                    ("batchGet", "silent", Timeout)):
            with self.subTest(verb=verb, failure=failure):
                kept, google = store()
                before = len(google.asked)
                google.fail[verb] = failure
                with self.assertRaises(kind):
                    kept.update(DAY, add("readings"))
                self.assertEqual(sum(url.endswith(f":{verb}") for url, *_ in google.asked[before:]), firestore.TRIES)
                self.assertIsNone(google.record(DAY))

    def test_trying_stops_when_the_time_is_up(self):
        now = [0.0]
        kept, google = store(clock=lambda: now[0])

        def slow(url, headers, body, timeout):
            now[0] += firestore.WITHIN / 2 + 0.1
            raise Timeout("no reply: TimeoutError")

        seen = []
        kept.send = lambda *asked: (seen.append(asked), slow(*asked))[1]
        for what in (lambda: kept.read(DAY), lambda: kept.update(DAY, add("readings"))):
            seen.clear()
            with self.assertRaises(Timeout):
                what()
            self.assertEqual(len(seen), 2)


class GoogleSaysNo(unittest.TestCase):
    def test_what_will_not_get_better_is_raised_at_once_and_names_no_token(self):
        for verb, failure in (("batchGet", (403, "PERMISSION_DENIED")), ("commit", (429, "RESOURCE_EXHAUSTED")),
                              ("commit", (403, "PERMISSION_DENIED")), ("batchGet", (404, "NOT_FOUND"))):
            with self.subTest(verb=verb, failure=failure):
                kept, google = store()
                before = len(google.asked)
                google.fail[verb] = failure
                with self.assertRaises(firestore.StoreError) as said:
                    kept.update(DAY, add("readings"))
                self.assertIn(failure[1], str(said.exception))
                self.assertNotIn("token-", str(said.exception))
                self.assertEqual(sum(url.endswith(f":{verb}") for url, *_ in google.asked[before:]), 1)

    def test_a_token_that_is_turned_away_is_fetched_again(self):
        kept, google = store()
        google.tokens += 1  # ours is now an old one
        self.assertEqual(kept.update(DAY, add("readings")), 1)

    def test_an_error_inside_a_list_is_read(self):
        kept, google = store()
        kept.send = lambda *asked: (403, b'[{"error": {"status": "PERMISSION_DENIED"}}]')
        with self.assertRaisesRegex(firestore.StoreError, "PERMISSION_DENIED"):
            kept.read(DAY)

    def test_a_reply_may_say_other_things_before_the_record(self):
        kept, google = store()
        google.put(DAY, {"readings": 4})

        def send(url, headers, body, timeout):
            status, raw = google(url, headers, body, timeout)
            return status, json.dumps([{"readTime": "x"}, *json.loads(raw)]).encode() if url.endswith(":batchGet") else raw

        kept.send = send
        self.assertEqual(kept.read(DAY), {"readings": 4})

    def test_a_reply_that_is_not_what_was_asked_for_is_an_error_never_an_empty_day(self):
        for raw in (b"not json", b"[]", b"{}", b'[{"readTime": "x"}]', b'[{"found": {"name": "n", "fields": {}}}]',
                    b'[{"found": {"name": "n", "updateTime": "t", "fields": {"record": {"stringValue": "["}}}}]'):
            with self.subTest(raw=raw):
                kept, google = store()
                kept.send = lambda url, headers, body, timeout: (200, raw) if "firestore" in url else google(url, headers, body, timeout)
                with self.assertRaises(firestore.StoreError):
                    kept.read(DAY)


class LookingCostsLittle(unittest.TestCase):
    """The page asks for the count with no bot check, so a flood of asking must not be a flood of reads."""

    def test_many_looks_are_one_read_for_a_few_seconds(self):
        now = [0.0]
        kept, google = store(clock=lambda: now[0])
        google.put(DAY, {"readings": 1})
        reads = lambda: sum(url.endswith(":batchGet") for url, *_ in google.asked)
        before = reads()
        for _ in range(100):
            self.assertEqual(kept.read(DAY), {"readings": 1})
        self.assertEqual(reads() - before, 1)
        google.put(DAY, {"readings": 2})
        now[0] += firestore.FRESH + 0.1
        self.assertEqual(kept.read(DAY), {"readings": 2})

    def test_many_looks_at_the_same_moment_are_one_read(self):
        kept, google = store()
        google.put(DAY, {"readings": 1})
        send = kept.send
        kept.send = lambda *asked: (time.sleep(0.05), send(*asked))[1]
        before = len(google.asked)
        seen = []
        threads = [threading.Thread(target=lambda: seen.append(kept.read(DAY))) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((seen, len(google.asked) - before), ([{"readings": 1}] * 4, 1))

    def test_what_this_machine_wrote_or_saw_is_seen_at_once_and_is_ours_to_change(self):
        kept, google = store()
        kept.read(DAY)
        kept.update(DAY, add("readings"))
        self.assertEqual(kept.read(DAY), {"readings": 1})
        kept.read(DAY)["readings"] = 99
        self.assertEqual(kept.read(DAY), {"readings": 1})
        google.put(DAY, {"readings": 7})

        def no(record):
            raise limits.Stop("used")

        with self.assertRaises(limits.Stop):
            kept.update(DAY, no)
        self.assertEqual(kept.read(DAY), {"readings": 7})


class OneAtATime(unittest.TestCase):
    def test_readings_on_one_machine_do_not_get_in_each_others_way(self):
        kept, google = store()
        send = kept.send
        kept.send = lambda url, *rest: (time.sleep(0.01), send(url, *rest))[1]
        before = len(google.asked)
        threads = [threading.Thread(target=kept.update, args=(DAY, add("readings"))) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((google.record(DAY), len(google.asked) - before), ({"readings": 8}, 16))


class SigningIn(unittest.TestCase):
    def test_one_token_is_used_until_it_is_nearly_out(self):
        now = [1000.0]
        kept, google = store(clock=lambda: now[0])
        ask = lambda: kept.update(DAY, add("readings"))  # a write always goes to Google
        for _ in range(3):
            ask()
        self.assertEqual(google.tokens, 1)
        now[0] += 3599 - 61
        ask()
        self.assertEqual(google.tokens, 1)
        now[0] += 2
        ask()
        self.assertEqual(google.tokens, 2)

    def test_every_call_has_a_short_time_limit(self):
        kept, google = store()
        kept.update(DAY, add("readings"))
        self.assertTrue(all(0 < timeout <= 5 for *_, timeout in google.asked))

    def test_no_metadata_server_no_store(self):
        for failure in ("silent", (404, "")):
            google = Google()
            google.fail["metadata"] = failure
            with self.assertRaises((firestore.StoreError, Timeout)):
                firestore.FirestoreStore(google)

    def test_a_database_that_cannot_be_read_is_found_at_the_start(self):
        for failure in ((403, "PERMISSION_DENIED"), (404, "NOT_FOUND"), "silent"):
            google = Google()
            google.fail["batchGet"] = failure
            with self.assertRaises((firestore.StoreError, Timeout)):
                firestore.FirestoreStore(google, sleep=lambda s: None)


class TheRequest(unittest.TestCase):
    def test_no_body_is_a_get(self):
        seen = []

        class Opener:
            def open(self, request, timeout):
                seen.append(request.get_method())
                raise OSError("stop here")

        with mock.patch.object(adapters, "_OPENER", Opener()):
            for body in (None, b"{}"):
                with self.assertRaises(Timeout):
                    adapters.send("http://metadata.google.internal/x", {}, body, 1)
        self.assertEqual(seen, ["GET", "POST"])


class TheLimitsOnIt(unittest.TestCase):
    """Two machines share one day's counts."""

    SETTINGS = {"visitor_per_day": 3, "block_per_day": 15, "readings_per_day": 75, "neurons_per_day": 1500, "check_neurons": 240,
                "release_after_seconds": 300}

    def machines(self):
        google = Google()
        kept = [store(google)[0] for _ in range(2)]
        for one in kept:
            one.token = lambda: f"token-{google.tokens}"
        return [limits.Limits(one, self.SETTINGS, "a secret") for one in kept], google

    def test_three_a_visitor_across_both(self):
        (first, second), _ = self.machines()
        first.take("a", 1)
        second.take("a", 1)
        first.take("a", 1)
        with self.assertRaises(limits.Stop) as stopped:
            second.take("a", 1)
        self.assertEqual((stopped.exception.why, second.status("a")["left"]), ("used", 0))

    def test_the_last_of_the_budget_is_taken_once(self):
        (first, second), google = self.machines()
        second_takes = []
        google.before_commit.append(lambda: second_takes.append(second.take("2", 1000)))
        with self.assertRaises(limits.Stop):
            first.take("1", 1000)
        day = next(iter(google.documents)).rsplit("/", 1)[-1]
        self.assertEqual((len(second_takes), google.record(day)["used"]["demo"], google.record(day)["readings"]), (1, 1000, 1))


@unittest.skipIf(test_live.live is None, "needs the packages in .venv")
class AReadingOnIt(unittest.TestCase):
    """One whole reading with the counts in Firestore, and Google failing at each step of it."""

    def made(self):
        first, second = test_live.Fake(), test_live.Fake(name="fake:two")
        service, _ = test_live.service(first, second)
        google = Google()
        service.limit.store = store(google)[0]
        return service, google, (first, second)

    def test_it_is_read_counted_and_settled(self):
        service, google, _ = self.made()
        out = test_live.ask(service)[1][-1]
        self.assertEqual((out["outcome"], out["left"], out["counted"], google.commits), ("read", 2, True, 3))
        record = google.record(next(iter(google.documents)).rsplit("/", 1)[-1])
        self.assertEqual((record["holds"], record["readings"]), ({}, 1))

    def test_no_model_is_asked_when_the_reading_cannot_be_counted(self):
        service, google, models = self.made()
        google.fail["commit"] = (503, "UNAVAILABLE")
        with self.assertRaises(firestore.StoreError):
            test_live.ask(service)
        self.assertEqual([len(model.asked) for model in models], [0, 0])

    # a hook runs as a commit arrives, so what it breaks is every commit after that one
    def test_no_model_is_asked_when_it_cannot_be_marked_as_sent(self):
        service, google, models = self.made()
        stop = lambda: google.fail.update(commit=(503, "UNAVAILABLE"))
        google.before_commit.append(stop)
        with self.assertLogs(level="ERROR"):
            out = test_live.ask(service)[1][-1]
        self.assertEqual((out["outcome"], [len(model.asked) for model in models]), ("failed", [0, 0]))

    def test_a_reading_already_made_is_still_shown_when_it_cannot_be_settled(self):
        service, google, _ = self.made()
        stop = lambda: google.fail.update(commit=(503, "UNAVAILABLE"))
        google.before_commit.extend([lambda: None, stop])
        with self.assertLogs(level="ERROR"):
            out = test_live.ask(service)[1][-1]
        self.assertEqual(out["outcome"], "read")
        record = google.record(next(iter(google.documents)).rsplit("/", 1)[-1])
        (held,) = record["holds"].values()  # the high figure stays
        self.assertEqual((held["sent"], record["used"]["demo"]), (True, service.most))


if __name__ == "__main__":
    unittest.main()
