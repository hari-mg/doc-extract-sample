"""The server's answer to one live reading (SPEC sections 7, 9 and 10), with the models stood in for.

What the code must offer, in doc_extract/live.py:
  settings(env) -> the live settings, or ValueError
  most_neurons(first, second, settings) -> the most one reading could cost
  turnstile(secret, send) -> passes(token, address)
  Service(settings, limits, passes, first, second, check_key)
    .status(caller) -> (code, {"state", "left", "resets_at"})
    .read(caller, request) -> (code, events): an iterator of dicts, {"done": "first"} ... then the outcome
  Caller(origin, address, token, check_key)
"""
import importlib
import json
import threading
import unittest

from samples import ROOT

try:
    import PIL  # noqa: F401
except ImportError:  # python3 without the packages in .venv
    live = None
else:
    from doc_extract import limits, live
    from doc_extract.model import ModelGone, QuotaExceeded, Timeout

OURS = "https://doc-extract.hariharanmohan.com"
PAGE = {"page": "h-inv", "blur": 2, "smudge": "values.total"}


def said(page="h-inv", **change):
    truth = next(p for p in json.loads((ROOT / "examples" / "hard.json").read_text(encoding="utf-8")) if p["id"] == page)
    cell = lambda value: {"value": value, "words": value, "page": 1}
    values = {column: cell(value) for column, value in truth["values"].items()}
    values.update({column: cell(value) if value else None for column, value in change.items()})
    rows = [{column: cell(value) for column, value in row.items()} for row in truth["rows"]]
    return json.dumps({"type": truth["type"], "instructions": None, "values": values, "rows": rows})


class Fake:
    def __init__(self, *says, name="fake:one", usage={"inputTokens": 3000, "outputTokens": 600}, wait=None):
        self.id, self.says, self.asked, self.usage, self.wait = name, list(says) or [said()], [], usage, wait

    def chat(self, **ask):
        self.asked.append(ask)
        if self.wait:
            self.wait.wait(10)
        got = self.says.pop(0) if len(self.says) > 1 else self.says[0]
        if isinstance(got, Exception):
            raise got
        return {"text": got, "usage": self.usage, "latencyMs": 5}


GEMMA = "workers-ai:@cf/google/gemma-4-26b-a4b-it"
TWO = "workers-ai:@cf/other/two"


def service(first=None, second=None, passes=lambda token, address: token == "good", **settings):
    base = live.settings({})
    base["neurons_per_million"] = {GEMMA.split(":", 1)[1]: {"input": 9091, "output": 27273}, "@cf/other/two": {"input": 9091, "output": 27273}}
    base.update({"on": True, **settings})
    store = limits.MemoryStore()
    first, second = first or Fake(), second or Fake(name="fake:two")
    limit = limits.Limits(store, base, "a secret")
    return live.Service(base, limit, passes, first, second, "the-check-key"), store


def caller(**more):
    return live.Caller(**{"origin": OURS, "address": "1.2.3.4", "token": "good", "check_key": None, **more})


def ask(made, who=None, request=PAGE):
    code, events = made.read(who or caller(), request)
    return code, list(events)


def used(store):
    (day,) = store.days.values()
    return day["used"]["demo"]


@unittest.skipIf(live is None, "needs the packages in .venv")
class Reading(unittest.TestCase):
    def test_each_reader_is_told_of_and_then_the_flags(self):
        made, _ = service(Fake(said(total=None)), Fake(said(total=None), name="fake:two"))
        code, events = ask(made)
        self.assertEqual(code, 200)
        self.assertEqual(sorted(e["done"] for e in events[:-1]), ["first", "second"])
        out = events[-1]
        self.assertEqual(out["outcome"], "read")
        self.assertIn("values.total", [f["key"] for f in out["result"]["flagged"]])
        self.assertEqual(out["result"]["readers"], [made.models["first"].id, "fake:two"])
        self.assertEqual(out["left"], 2)

    def test_the_readers_are_given_the_spoiled_page_and_the_demo_limits(self):
        first = Fake()
        made, _ = service(first)
        ask(made)
        ((asked,),) = [first.asked]
        self.assertEqual(asked["messages"][0]["images"][0][:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(asked["max_output_tokens"], live.settings({})["max_output_tokens"])

    def test_a_second_reader_that_fails_leaves_the_first_reading(self):
        made, _ = service(second=Fake(Timeout("slow"), name="fake:two"))
        out = ask(made)[1][-1]
        self.assertEqual(out["outcome"], "read")
        self.assertTrue(out["result"]["second_failed"])
        self.assertEqual(out["left"], 2)

    def test_a_first_reader_that_does_not_answer_is_not_counted(self):
        made, _ = service(Fake(Timeout("slow"), Timeout("slow")))
        out = ask(made)[1][-1]
        self.assertEqual((out["outcome"], out["left"]), ("failed", 3))

    def test_a_page_the_readers_cannot_name_is_said_and_counted(self):
        other = json.dumps({"type": "other", "instructions": None, "values": {}, "rows": []})
        made, _ = service(Fake(other), Fake(other, name="fake:two"))
        out = ask(made)[1][-1]
        self.assertEqual((out["outcome"], out["result"], out["left"]), ("read", {"problem": "type_unknown", "readers": [made.models["first"].id, "fake:two"]}, 2))

    def test_no_allowance_pauses_it_for_everyone(self):
        made, _ = service(Fake(QuotaExceeded("used up")))
        out = ask(made)[1][-1]
        self.assertEqual((out["outcome"], out["left"]), ("paused", 3))
        code, events = ask(made, caller(address="9.9.9.9"))
        self.assertEqual((code, events[-1]["outcome"]), (429, "paused"))

    def test_a_model_that_is_not_there_is_off(self):
        made, _ = service(Fake(ModelGone("wrong key")))
        out = ask(made)[1][-1]
        self.assertEqual((out["outcome"], out["left"]), ("off", 3))

    def test_a_fault_of_our_own_is_not_counted_and_keeps_the_high_figure(self):
        first, second = Fake(RuntimeError("our bug"), name=GEMMA), Fake(name=TWO)
        made, store = service(first, second)
        with self.assertLogs(level="ERROR"):
            out = ask(made)[1][-1]
        self.assertEqual((out["outcome"], out["left"], out["counted"]), ("failed", 3, False))
        self.assertEqual(used(store), made.most)
        self.assertNotIn("our bug", json.dumps(out))

    def test_the_reading_is_finished_and_settled_when_nobody_is_listening(self):
        go = threading.Event()
        made, store = service(Fake(name=GEMMA, wait=go), Fake(name=TWO))
        made.read(caller(), PAGE)  # and the events are never looked at
        go.set()
        for thread in [t for t in threading.enumerate() if t.name == "reading"]:
            thread.join(20)
        (day,) = store.days.values()
        self.assertEqual((day["holds"], day["used"]["demo"]), ({}, 2 * 44))


@unittest.skipIf(live is None, "needs the packages in .venv")
class FromTheReview(unittest.TestCase):
    def test_a_second_reader_with_no_allowance_pauses_the_day(self):
        made, _ = service(second=Fake(QuotaExceeded("used up"), name="fake:two"))
        with self.assertLogs(level="WARNING"):
            out = ask(made)[1][-1]
        self.assertEqual((out["outcome"], out["result"]["second_failed"]), ("read", True))
        self.assertEqual(made.status(caller(address="9.9.9.9"))[1]["state"], "paused")

    def test_the_status_says_paused_when_a_reading_would_not_fit(self):
        made, _ = service(Fake(name=GEMMA), Fake(name=TWO), neurons_per_day=800)
        self.assertEqual(made.status(caller())[1]["state"], "paused")

    def test_while_others_are_being_read_a_new_one_is_told_to_try_again_shortly(self):
        go = threading.Event()
        made, _ = service(Fake(name=GEMMA, wait=go), Fake(name=TWO), neurons_per_day=900)
        made.read(caller(), PAGE)
        try:
            other = caller(address="9.9.9.9")
            self.assertEqual(made.status(other)[1]["state"], "busy")
            code, events = ask(made, other)
            self.assertEqual((code, events[-1]["outcome"], events[-1]["left"]), (429, "busy", 3))
        finally:
            go.set()

    def test_using_more_than_was_set_aside_is_logged(self):
        big = {"inputTokens": 30000, "outputTokens": 600}
        made, store = service(Fake(name=GEMMA, usage=big), Fake(name=TWO, usage=big))
        with self.assertLogs(level="WARNING") as logged:
            ask(made)
        self.assertIn("more than was set aside", " ".join(logged.output))


@unittest.skipIf(live is None, "needs the packages in .venv")
class Money(unittest.TestCase):
    def test_a_day_that_cannot_be_marked_as_paused_still_answers_as_it_should(self):
        def broken(hold):
            raise RuntimeError("the counter is down")

        for who, expected in (("first", "paused"), ("second", "read")):
            out_of = Fake(QuotaExceeded("gone"), name="fake:two" if who == "second" else "fake:one")
            made, _ = service(**{who: out_of})
            made.limit.pause = broken
            with self.assertLogs(level="ERROR"):
                out = ask(made)[1][-1]
            self.assertEqual((who, out["outcome"]), (who, expected))

    def test_the_most_is_both_readers_and_one_retry_each(self):
        settings = {**live.settings({}), "input_tokens_most": 4000, "max_output_tokens": 2000, "retries": 1,
                    "neurons_per_million": {"m": {"input": 9091, "output": 27273}}}
        self.assertEqual(live.most_neurons(Fake(name="workers-ai:m"), Fake(name="workers-ai:m"), settings), 364)

    def test_readers_that_do_not_use_the_allowance_cost_nothing_of_it(self):
        self.assertEqual(live.most_neurons(Fake(name="claude-code:x"), Fake(name="openai-compatible:y"), live.settings({})), 0)

    def test_a_workers_model_with_no_price_is_never_guessed_at(self):
        with self.assertRaises(ValueError):
            live.most_neurons(Fake(name="workers-ai:@cf/no/price"), Fake(name="claude-code:x"), live.settings({}))

    def test_the_figure_is_corrected_to_what_was_used(self):
        made, store = service(Fake(name=GEMMA), Fake(name="workers-ai:@cf/other/two"))
        ask(made)
        self.assertEqual(used(store), 2 * 44)  # (3000 x 9091 + 600 x 27273) a million, rounded up, twice

    def test_a_timeout_keeps_the_high_figure(self):
        first, second = Fake(Timeout("slow"), said(), name=GEMMA), Fake(name=TWO)
        made, store = service(first, second)
        ask(made)
        self.assertEqual(used(store), made.most // 4 + 2 * 44, "the call that timed out at its highest, the two answered as used")

    def test_a_reply_that_does_not_say_what_it_used_keeps_the_high_figure(self):
        first, second = Fake(name=GEMMA, usage=None), Fake(name="workers-ai:@cf/other/two")
        made, store = service(first, second)
        ask(made)
        self.assertEqual(used(store), made.most // 4 + 44)

    def test_a_reading_that_fails_costs_its_calls_and_not_what_was_never_asked(self):
        first, second = Fake("not json", name=GEMMA), Fake(name=TWO)
        made, store = service(first, second)
        self.assertEqual(ask(made)[1][-1]["outcome"], "failed")
        self.assertEqual(used(store), 2 * (made.most // 4) + 44)


HAIKU = "anthropic:claude-haiku-5-5"


@unittest.skipIf(live is None, "needs the packages in .venv")
class APaidSecondReader(unittest.TestCase):
    """Claude Haiku 5.5 as the demo's second reader: paid in US dollars, none of Cloudflare's allowance."""

    def test_it_gets_a_longer_reply_limit_and_the_first_reader_keeps_its_own(self):
        first, second = Fake(name=GEMMA), Fake(name=HAIKU)
        made, _ = service(first, second)
        ask(made)
        base = live.settings({})
        self.assertEqual(first.asked[0]["max_output_tokens"], base["max_output_tokens"])
        self.assertEqual(second.asked[0]["max_output_tokens"], base["paid_max_output_tokens"])
        self.assertGreaterEqual(base["paid_max_output_tokens"], 8000)

    def test_only_the_free_reader_counts_against_the_allowance(self):
        made, store = service(Fake(name=GEMMA), Fake(name=HAIKU))
        one_call = -(-(4000 * 9091 + 2500 * 27273) // 1_000_000)
        self.assertEqual(made.most, 2 * one_call)
        ask(made)
        self.assertEqual(used(store), 44)

    def test_the_most_a_reading_could_cost_in_dollars(self):
        settings = {**live.settings({}), "paid_input_tokens_most": 8000, "paid_max_output_tokens": 8000, "retries": 1}
        self.assertAlmostEqual(live.most_usd(Fake(name=HAIKU), settings), 2 * (8000 * 0.1 + 8000 * 0.5) / 1_000_000)
        self.assertEqual(live.most_usd(Fake(name=GEMMA), settings), 0)

    def test_a_paid_model_with_no_price_is_never_guessed_at(self):
        with self.assertRaises(ValueError):
            live.most_usd(Fake(name="anthropic:claude-unpriced-9"), live.settings({}))

    def test_when_it_is_not_there_the_reading_goes_on_and_it_is_written_down(self):
        made, _ = service(Fake(name=GEMMA), Fake(ModelGone("401"), name=HAIKU))
        with self.assertLogs(level="WARNING") as logs:
            out = ask(made)[1][-1]
        self.assertEqual(out["outcome"], "read")
        self.assertIn("second reader", " ".join(logs.output))

    def test_a_sign_in_that_fails_loses_only_the_second_reader_and_says_why(self):
        def refused(url, headers, body, timeout):
            return (200, b"eyJ.a.b") if "metadata" in url else (401, b'{"error": {"type": "authentication_error"}}')

        adapters = importlib.import_module("doc_extract.adapters")
        sign_in = adapters.GoogleSignIn("fdrl_1", "org", send=refused)
        made, _ = service(Fake(name=GEMMA), adapters.Anthropic("claude-haiku-5-5", None, send=refused, sign_in=sign_in))
        with self.assertLogs(level="WARNING") as logs:
            out = ask(made)[1][-1]
        self.assertEqual(out["outcome"], "read")
        self.assertRegex(" ".join(logs.output), "could not sign in.*401 authentication_error")
        self.assertIn("second reader", " ".join(logs.output))


@unittest.skipIf(live is None, "needs the packages in .venv")
class Door(unittest.TestCase):
    def turned_away(self, code, outcome, who=None, request=PAGE):
        first = Fake()
        made, store = service(first)
        got, events = ask(made, who, request)
        self.assertEqual((got, events[-1]["outcome"]), (code, outcome))
        self.assertEqual(first.asked, [], "no model was asked")
        self.assertEqual(store.days, {}, "and nothing was taken")

    def test_a_call_from_another_page_is_refused(self):
        for origin in ("https://evil.example", None, "", OURS + ".evil.example", "http://doc-extract.hariharanmohan.com"):
            self.turned_away(403, "refused", caller(origin=origin))

    def test_a_call_that_fails_the_bot_check_is_refused(self):
        for token in (None, "", "bad"):
            self.turned_away(403, "bot", caller(token=token))

    def test_a_picture_sent_to_the_server_is_refused(self):
        for request in ({**PAGE, "picture": "data:image/png;base64,AAAA"}, b"\x89PNG", "data:image/png", None):
            self.turned_away(400, "refused", request=request)

    def test_three_and_then_the_visitor_is_told(self):
        made, _ = service()
        for _ in range(3):
            self.assertEqual(ask(made)[0], 200)
        code, events = ask(made)
        self.assertEqual((code, events[-1]["outcome"], events[-1]["left"]), (429, "used", 0))
        self.assertTrue(events[-1]["resets_at"].endswith("T00:00:00Z"))
        self.assertEqual(made.status(caller())[1]["state"], "used")

    def test_the_daily_check_needs_no_bot_check_and_reads_its_one_page_only(self):
        made, _ = service()
        check = caller(origin=None, token=None, check_key="the-check-key")
        for _ in range(4):  # no visitor's count
            code, events = ask(made, check, live.CHECK_PAGE)
            self.assertEqual((code, events[-1]["outcome"]), (200, "read"))
        self.assertEqual(ask(made, check, {**live.CHECK_PAGE, "page": "h-pay", "smudge": ""})[0], 403)
        self.assertEqual(ask(made, caller(origin=None, token=None, check_key="guess"), live.CHECK_PAGE)[0], 403)

    def test_the_daily_check_fits_when_two_readers_need_more_than_its_starting_part(self):
        made, _ = service(Fake(name=GEMMA), Fake(name=TWO))
        self.assertGreater(made.most, live.settings({})["check_neurons"])
        check = caller(origin=None, token=None, check_key="the-check-key")
        self.assertEqual(ask(made, check, live.CHECK_PAGE)[1][-1]["outcome"], "read")

    def test_live_reading_is_off_until_it_is_switched_on(self):
        self.assertFalse(live.settings({})["on"])
        self.assertTrue(live.settings({"LIVE_READING": "on"})["on"])
        first = Fake()
        made, store = service(first, on=False)
        code, events = ask(made)
        self.assertEqual((code, events[-1]["outcome"], first.asked, store.days), (503, "off", [], {}))
        self.assertEqual(made.status(caller())[1]["state"], "off")

    def test_the_two_readers_must_be_two(self):
        with self.assertRaises(ValueError):
            service(Fake(name="workers-ai:x"), Fake(name="openai-compatible:x"))

    def test_no_check_key_set_means_no_way_in_by_key(self):
        made, _ = service()
        made.check_key = ""
        self.assertEqual(ask(made, caller(origin=None, token=None, check_key=""), live.CHECK_PAGE)[0], 403)


@unittest.skipIf(live is None, "needs the packages in .venv")
class Turnstile(unittest.TestCase):
    def passes(self, reply=b'{"success": true}', status=200, token="t" * 40):
        sent = []

        def send(url, headers, body, timeout):
            sent.append((url, body))
            if isinstance(reply, Exception):
                raise reply
            return status, reply

        return live.turnstile("s3cret", send)(token, "1.2.3.4"), sent

    def test_the_token_is_checked_with_cloudflare(self):
        ok, ((url, body),) = self.passes()
        self.assertTrue(ok)
        self.assertEqual(url, "https://challenges.cloudflare.com/turnstile/v0/siteverify")
        self.assertEqual(json.loads(body), {"secret": "s3cret", "response": "t" * 40, "remoteip": "1.2.3.4"})

    def test_anything_but_a_plain_yes_is_a_no(self):
        for reply in (b'{"success": false}', b'{"success": "true"}', b"[]", b"<html>", Timeout("no reply")):
            self.assertFalse(self.passes(reply)[0], repr(reply))
        self.assertFalse(self.passes(status=500)[0])

    def test_no_token_or_an_overlong_one_is_not_sent_anywhere(self):
        for token in (None, "", "t" * 2049):
            ok, sent = self.passes(token=token)
            self.assertEqual((ok, sent), (False, []))


@unittest.skipIf(live is None, "needs the packages in .venv")
class Settings(unittest.TestCase):
    def test_the_figures_are_those_of_the_spec(self):
        found = live.settings({})
        self.assertEqual((found["visitor_per_day"], found["neurons_per_day"], found["check_neurons"]), (3, 1500, 240))
        self.assertEqual((found["block_per_day"], found["readings_per_day"]), (15, 75))
        # 60 seconds less about 15 for a cold start, and some left for the robot check, the counter and the picture
        self.assertLessEqual(found["retry_within_seconds"] + found["timeout_seconds"], 40, "inside the 60 seconds")
        self.assertGreaterEqual(found["timeout_seconds"], 30, "gemma-4 has taken 19 seconds")


if __name__ == "__main__":
    unittest.main()
