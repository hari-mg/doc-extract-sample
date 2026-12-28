"""The limits of live reading (SPEC section 9): three a visitor a day, fifteen for one IPv6 /48, and a daily budget set aside before a reading.

What the code must offer, in doc_extract/limits.py:
  Limits(store, settings, secret, clock) with status, take, sent, settle and pause
  MemoryStore() and SqliteStore(path), each with update(day, change), which is all or nothing
"""
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fake_firestore import Google
from samples import ROOT  # noqa: F401  (puts the project on the path)

from doc_extract import firestore, limits

SETTINGS = {"visitor_per_day": 3, "block_per_day": 15, "readings_per_day": 75, "neurons_per_day": 1500, "check_neurons": 240,
            "release_after_seconds": 300}
NOON = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def shared():
    return firestore.FirestoreStore(Google(), sleep=lambda s: None)


class Clock:
    def __init__(self):
        self.now = NOON

    def __call__(self):
        return self.now


def made(store=None, **more):
    clock = Clock()
    return limits.Limits(store or limits.MemoryStore(), {**SETTINGS, **more}, "a secret", clock), clock


def why(limit, *ask, **how):
    try:
        limit.take(*ask, **how)
    except limits.Stop as stop:
        return stop.why
    return None


class Visitors(unittest.TestCase):
    def test_three_readings_a_day_and_then_no_more(self):
        limit, _ = made()
        for left in (2, 1, 0):
            limit.settle(limit.take("1.2.3.4", 0), 0)
            self.assertEqual(limit.status("1.2.3.4")["left"], left)
        self.assertEqual(why(limit, "1.2.3.4", 0), "used")
        self.assertEqual(limit.status("1.2.3.4")["state"], "used")

    def test_another_address_has_its_own_three(self):
        limit, _ = made()
        for _ in range(3):
            limit.take("1.2.3.4", 0)
        self.assertEqual(limit.status("1.2.3.5")["left"], 3)

    def test_one_home_s_block_of_ipv6_addresses_is_one_visitor(self):
        """A device picks new addresses inside its /64 by itself, so counting each one would
        give it three readings per address."""
        limit, _ = made()
        for tail in ("::1", "::2", ":a:b:c:d"):
            limit.take("2001:db8:1:2" + tail, 0)
        self.assertEqual(limit.status("2001:0DB8:0001:0002:ffff::9")["left"], 0)
        self.assertEqual(limit.status("2001:db8:1:3::1")["left"], 3)

    def test_an_older_address_written_the_newer_way_stays_its_own(self):
        limit, _ = made()
        for _ in range(3):
            limit.take("::ffff:1.2.3.4", 0)
        self.assertEqual(limit.status("1.2.3.4")["left"], 0)
        self.assertEqual(limit.status("::ffff:1.2.3.5")["left"], 3)
        self.assertEqual(limit.status("not an address")["left"], 3)

    def test_the_three_come_back_at_midnight_utc(self):
        limit, clock = made()
        for _ in range(3):
            limit.take("1.2.3.4", 0)
        self.assertEqual(limit.status("1.2.3.4")["resets_at"], "2026-12-27T00:00:00Z")
        clock.now += timedelta(hours=12)
        self.assertEqual(limit.status("1.2.3.4")["left"], 3)

    def test_a_reading_that_failed_on_our_side_is_given_back(self):
        limit, _ = made()
        limit.settle(limit.take("1.2.3.4", 100), 40, give_back=True)
        self.assertEqual(limit.status("1.2.3.4")["left"], 3)

    def test_the_address_is_never_stored(self):
        store = limits.MemoryStore()
        limit, _ = made(store)
        limit.take("203.0.113.77", 1)
        kept = repr(store.days)
        self.assertNotIn("203.0.113.77", kept)

    def test_no_secret_no_limits(self):
        with self.assertRaises(ValueError):
            limits.Limits(limits.MemoryStore(), SETTINGS, "", Clock())


class LargeBlocks(unittest.TestCase):
    """An IPv6 /48 (what a business is given, RIPE-690) holds 65,536 of the /64 blocks counted as visitors, so one
    holder could use the whole day. All of one /48 together get 15 (2026-12-28)."""

    @staticmethod
    def filled(limit, readings=15, block="2001:db8:7"):
        for n in range(readings):
            limit.sent(hold := limit.take(f"{block}:{n // 3:x}::1", 0))
            limit.settle(hold, 0)

    def test_one_block_gets_fifteen_and_others_are_not_held_back(self):
        limit, _ = made()
        self.filled(limit)
        self.assertEqual(why(limit, "2001:db8:7:ffff::1", 0), "paused")
        self.assertEqual(limit.status("2001:0DB8:0007:abcd::9")["state"], "paused")
        self.assertEqual(limit.status("2001:db8:8::1")["state"], "ready")
        self.assertIsNone(why(limit, "2001:db8:8::1", 0))
        self.assertIsNone(why(limit, "203.0.113.9", 0))

    def test_a_visitor_who_used_their_own_three_is_still_told_so(self):
        limit, _ = made()
        self.filled(limit)
        self.assertEqual(why(limit, "2001:db8:7::1", 0), "used")
        self.assertEqual(limit.status("2001:db8:7::1")["state"], "used")

    def test_addresses_of_the_older_kind_have_no_wider_block(self):
        limit, _ = made()
        for n in range(20):
            self.assertIsNone(why(limit, f"198.51.100.{n}", 0))
            self.assertIsNone(why(limit, f"::ffff:192.0.2.{n}", 0))

    def test_a_reading_given_back_frees_its_block_too(self):
        for sent in (False, True):
            with self.subTest(sent=sent):
                limit, _ = made()
                self.filled(limit, 14)
                hold = limit.take("2001:db8:7:aaaa::1", 0)
                if sent:
                    limit.sent(hold)
                self.assertTrue(limit.settle(hold, 0, give_back=True))
                self.assertIsNone(why(limit, "2001:db8:7:bbbb::1", 0))
                self.assertEqual(why(limit, "2001:db8:7:cccc::1", 0), "paused")

    def test_what_a_crash_left_behind_frees_the_block(self):
        limit, clock = made()
        self.filled(limit, 14)
        limit.take("2001:db8:7:aaaa::1", 0)
        clock.now = NOON + timedelta(seconds=301)
        self.assertIsNone(why(limit, "2001:db8:7:bbbb::1", 0))

    def test_the_daily_check_is_not_counted_in_a_block(self):
        limit, _ = made()
        for _ in range(20):
            self.assertIsNone(why(limit, "2001:db8:7::1", 0, check=True))
        self.assertEqual(limit.status("2001:db8:7::1")["left"], 3)
        self.filled(limit)

    def test_neither_the_address_nor_the_block_is_stored(self):
        store = limits.MemoryStore()
        limit, _ = made(store)
        limit.take("2001:db8:7:1::1", 0)
        kept = str(store.read(NOON.date().isoformat()))
        self.assertNotIn("2001", kept)
        self.assertNotIn("db8", kept)


class Budget(unittest.TestCase):
    """1,500 a day, of which 240 are kept for the daily check: 1,260 for visitors."""

    def test_the_most_a_reading_could_cost_is_set_aside_and_must_fit(self):
        limit, _ = made()
        first = limit.take("a", 700)
        self.assertEqual(why(limit, "c", 700), "busy", "a second 700 does not fit beside the first")
        limit.settle(first, 30)
        self.assertIsNone(why(limit, "c", 700), "once the true cost is known there is room")

    def test_a_cost_that_is_not_known_stays_at_the_high_figure(self):
        limit, _ = made()
        limit.settle(limit.take("a", 700), None)
        self.assertEqual(why(limit, "c", 700), "paused")

    def test_a_refusal_takes_nothing(self):
        limit, _ = made()
        limit.take("a", 1200)
        self.assertEqual(why(limit, "c", 100), "busy")
        self.assertEqual(limit.status("c")["left"], 3)

    def test_two_at_once_on_the_last_of_the_budget_give_one_reading(self):
        for store in (limits.MemoryStore(), limits.SqliteStore(Path(tempfile.mkdtemp()) / "limits.db"), shared()):
            limit, _ = made(store)
            outcomes, start = [], threading.Barrier(8)

            def one(n):
                start.wait()
                outcomes.append(why(limit, f"{n}", 1000))

            threads = [threading.Thread(target=one, args=(n,)) for n in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(sorted(outcomes, key=str), [None] + ["busy"] * 7, type(store).__name__)

    def test_an_amount_left_by_a_crash_before_any_call_comes_back(self):
        limit, clock = made()
        limit.take("a", 1000)
        clock.now += timedelta(seconds=299)
        self.assertEqual(why(limit, "c", 1000), "busy")
        clock.now += timedelta(seconds=2)
        self.assertIsNone(why(limit, "c", 1000))
        self.assertEqual(limit.status("a")["left"], 3, "and the visitor's reading with it")

    def test_an_amount_whose_call_was_sent_is_never_released(self):
        limit, clock = made()
        limit.sent(limit.take("a", 1000))
        clock.now += timedelta(hours=1)
        self.assertEqual(why(limit, "c", 1000), "paused")

    def test_the_daily_check_has_its_own_part_that_visitors_cannot_use_up(self):
        limit, _ = made()
        limit.take("a", 1260)
        self.assertIsNone(why(limit, None, 240, check=True))
        self.assertEqual(why(limit, None, 1, check=True), "busy")

    def test_there_is_a_limit_to_the_count_of_readings_too(self):
        limit, _ = made(readings_per_day=2)
        for who in ("a", "b"):
            limit.settle(limit.take(who, 0), 0)
        self.assertEqual(why(limit, "c", 0), "paused")

    def test_when_the_provider_says_the_allowance_is_gone_it_is_paused_for_the_day(self):
        limit, clock = made()
        limit.pause(limit.take("z", 0))
        self.assertEqual(why(limit, "a", 0), "paused")
        self.assertEqual(limit.status("a")["state"], "paused")
        clock.now += timedelta(days=1)
        self.assertIsNone(why(limit, "a", 0))

    def test_settling_twice_counts_once(self):
        limit, _ = made()
        hold = limit.take("a", 1000)
        limit.settle(hold, 100)
        limit.settle(hold, 100)
        self.assertEqual(why(limit, "c", 1161), "paused")
        self.assertIsNone(why(limit, "c", 1160))

    def test_a_reading_that_runs_over_midnight_is_settled_on_its_own_day(self):
        limit, clock = made()
        clock.now = NOON.replace(hour=23, minute=59)
        hold = limit.take("a", 1000)
        clock.now += timedelta(minutes=2)
        limit.settle(hold, 100)
        self.assertIsNone(why(limit, "c", 1260))


class FromTheReview(unittest.TestCase):
    def test_a_hold_that_was_released_can_no_longer_be_spent(self):
        limit, clock = made()
        hold = limit.take("a", 1000)
        clock.now += timedelta(seconds=301)
        limit.take("c", 0)  # releases what looked like a crash's leftover
        with self.assertRaises(limits.Gone):
            limit.sent(hold)

    def test_a_pause_that_arrives_after_midnight_does_not_stop_the_new_day(self):
        limit, clock = made()
        clock.now = NOON.replace(hour=23, minute=59)
        hold = limit.take("a", 0)
        clock.now += timedelta(minutes=2)
        limit.pause(hold)
        self.assertIsNone(why(limit, "c", 0))

    def test_tries_are_given_back_only_so_often_and_every_one_sent_is_still_counted(self):
        limit, _ = made(readings_per_day=8)
        lefts = []
        for _ in range(6):
            hold = limit.take("a", 0)
            limit.sent(hold)
            lefts.append(limit.settle(hold, 0, give_back=True))
        self.assertEqual(lefts, [True, True, True, False, False, False])
        self.assertEqual(why(limit, "a", 0), "used")
        for who in ("c", "d"):
            limit.settle(limit.take(who, 0), 0)
        self.assertEqual(why(limit, "e", 0), "paused", "the six that were sent count towards the day's eight")

    def test_looking_writes_nothing(self):
        class Watched(limits.MemoryStore):
            writes = 0

            def update(self, day, change):
                self.writes += 1
                return super().update(day, change)

        store = Watched()
        limit, _ = made(store)
        limit.status("a")
        limit.status("a")
        self.assertEqual((store.writes, store.days), (0, {}))
        path = Path(tempfile.mkdtemp()) / "limits.db"
        self.assertEqual(limits.SqliteStore(path).read("2026-12-26"), {})

    def test_it_says_paused_when_the_next_reading_would_not_fit(self):
        limit, _ = made()
        limit.settle(limit.take("a", 800), None)
        self.assertEqual(limit.status("c", 400)["state"], "ready")
        self.assertEqual(limit.status("c", 461)["state"], "paused")

    def test_while_others_are_being_read_it_is_busy_and_not_paused_for_the_day(self):
        limit, clock = made()
        hold = limit.take("a", 840)
        limit.sent(hold)
        self.assertEqual(limit.status("c", 500)["state"], "busy")
        self.assertEqual(why(limit, "c", 500), "busy")
        self.assertEqual(limit.status("c", 500)["left"], 3, "nothing was taken")
        clock.now += timedelta(seconds=301)  # no reading lasts that long: this one is not coming back
        self.assertEqual(limit.status("c", 500)["state"], "paused")
        self.assertEqual(why(limit, "c", 500), "paused")

    def test_the_checks_part_can_be_raised_and_never_lowered(self):
        limit, _ = made()
        limit.keep_for_check(420)
        self.assertIsNone(why(limit, None, 420, check=True))
        self.assertEqual(why(limit, "a", 1081), "paused")
        limit.keep_for_check(10)
        self.assertEqual(why(limit, "a", 1081), "paused")


class Kept(unittest.TestCase):
    def test_the_counts_on_disk_outlive_the_program(self):
        path = Path(tempfile.mkdtemp()) / "limits.db"
        made(limits.SqliteStore(path))[0].take("a", 5)
        self.assertEqual(made(limits.SqliteStore(path))[0].status("a")["left"], 2)

    def test_a_change_that_fails_part_way_changes_nothing(self):
        for store in (limits.MemoryStore(), limits.SqliteStore(Path(tempfile.mkdtemp()) / "limits.db"), shared()):
            def half(day):
                day["n"] = 1
                raise KeyError("stop")

            with self.assertRaises(KeyError):
                store.update("2026-12-26", half)
            self.assertEqual(store.update("2026-12-26", dict), {}, type(store).__name__)


if __name__ == "__main__":
    unittest.main()
