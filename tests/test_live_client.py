"""The page's side of live reading: what it sends, and what it makes of every answer, or of none (SPEC sections 7, 9).

What the code must offer, in web/live.js (no looks: the screens are drawn from what these return):
  status(base, {fetch, ms, online}) -> {state: ready | used | paused | busy | off | offline | unreachable, left, resets_at}
  read(base, asked, {token, done, fetch, ms, online})
      -> {outcome: read | used | paused | busy | off | failed | bot | refused | offline | unreachable | dropped, ...}
  done("first") and done("second") as each reader finishes. "dropped": the answer was lost on the way, so whether the
  try was counted is not known.
"""
import json
import os
import shutil
import subprocess
import unittest

from samples import ROOT

try:
    import fastapi  # noqa: F401
    import PIL  # noqa: F401
except ImportError:  # python3 without the packages in .venv
    web = None
else:
    from test_live import OURS, PAGE, Fake
    from test_serve import served as web

RESETS = "2026-12-27T00:00:00Z"


def run(*cases, env=None):
    out = subprocess.run(["node", str(ROOT / "tests" / "live_run.mjs")], input=json.dumps({"cases": cases}),
                         capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


def lines(*events):
    return "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)


def outcomes(*cases):
    return [one["out"]["outcome"] for one in run(*({"call": "read", **case} for case in cases))]


def states(*cases):
    return [one["out"]["state"] for one in run(*({"call": "status", **case} for case in cases))]


@unittest.skipIf(shutil.which("node") is None, "needs Node")
class Status(unittest.TestCase):
    def test_it_asks_and_passes_on_what_it_is_told(self):
        said = {"state": "used", "left": 0, "resets_at": RESETS}
        (got,) = run({"call": "status", "text": json.dumps(said)})
        self.assertEqual(got["out"], said)
        self.assertEqual([(s["method"], s["url"]) for s in got["sent"]], [("GET", "https://reader.example/live")])

    def test_it_waits_out_a_server_that_is_still_waking(self):
        (got,) = run({"call": "patience"})
        self.assertGreaterEqual(got["out"]["ask"], 90000)  # a start can take up to a minute, the screen says

    def test_each_state_the_server_has(self):
        names = ["ready", "used", "paused", "busy", "off", "elsewhere"]
        self.assertEqual(states(*({"text": json.dumps({"state": name})} for name in names)), names)

    def test_no_usable_answer(self):
        self.assertEqual(states({"fail": "connect"}, {"fail": "silent", "ms": 200}, {"status": 500, "text": '{"outcome":"failed"}'},
                                {"status": 403, "text": '{"outcome":"refused"}'}, {"text": "<html>"}, {"text": '{"state":"new"}'},
                                {"text": "null"}, {"status": 503, "text": '{"state":"ready"}'}), ["unreachable"] * 8)
        self.assertEqual(states({"fail": "connect", "online": False}), ["offline"])
        self.assertEqual(states({"status": 429, "text": "Rate exceeded."}), ["busy"])  # Google's own, every place taken


@unittest.skipIf(shutil.which("node") is None, "needs Node")
class Reading(unittest.TestCase):
    def test_a_country_that_is_not_served_is_an_answer_of_its_own(self):
        self.assertEqual(outcomes({"status": 403, "text": lines({"outcome": "elsewhere"})}), ["elsewhere"])

    def test_a_browser_that_cannot_loop_over_a_reply_still_reads_it(self):
        last = {"outcome": "read", "counted": True, "left": 2, "resets_at": RESETS, "result": {"total": 1}}
        (got,) = run({"call": "read", "text": lines({"done": "first"}, {"done": "second"}, last), "bytes": 7},
                     env={"OLD_BROWSER": "1"})
        self.assertEqual((got["out"], got["done"]), (last, ["first", "second"]))

    def test_what_is_sent(self):
        asked = {"page": "h-inv", "blur": 2, "smudge": "values.total"}
        (got,) = run({"call": "read", "asked": asked, "token": "t0k", "text": lines({"outcome": "bot"})})
        (sent,) = got["sent"]
        self.assertEqual((sent["method"], sent["url"], json.loads(sent["body"])), ("POST", "https://reader.example/live", asked))
        self.assertEqual({k.lower(): v for k, v in sent["headers"].items()},
                         {"content-type": "application/json", "x-bot-token": "t0k"})

    def test_the_readers_are_told_as_they_finish_and_the_outcome_comes_whole(self):
        last = {"outcome": "read", "counted": True, "left": 2, "resets_at": RESETS, "result": {"total": 1, "note": "£ – ✓"}}
        text = lines({"done": "second"}, {"done": "first"}, last)
        for size in (1, 3, 7, 1000):  # however the bytes arrive
            (got,) = run({"call": "read", "text": text, "bytes": size})
            self.assertEqual((got["done"], got["out"]), (["second", "first"], last), size)

    def test_each_outcome_the_server_has(self):
        codes = {"used": 429, "paused": 429, "busy": 429, "off": 503, "failed": 200, "bot": 403, "refused": 403}
        self.assertEqual(outcomes(*({"status": code, "text": lines({"outcome": name})} for name, code in codes.items())),
                         list(codes))

    def test_an_answer_lost_on_the_way(self):
        half = lines({"done": "first"})
        self.assertEqual(outcomes({"text": half}, {"text": ""}, {"text": half, "fail": "midway"},
                                  {"text": half, "fail": "hang", "ms": 200}, {"fail": "silent", "ms": 200},
                                  {"text": half + '{"outcome":"re'}, {"text": "not json\n"}, {"text": lines({"outcome": "new"})},
                                  {"text": lines({"outcome": "read"})}, {"text": "null\n"}), ["dropped"] * 10)

    def test_a_server_that_was_never_reached(self):
        self.assertEqual(outcomes({"fail": "connect"}, {"status": 404, "text": "<html>"}, {"status": 503, "text": "Service Unavailable"}),
                         ["unreachable"] * 3)
        self.assertEqual(outcomes({"fail": "connect", "online": False}), ["offline"])
        self.assertEqual(outcomes({"status": 429, "text": "Rate exceeded."}), ["busy"])


@unittest.skipIf(shutil.which("node") is None or web is None, "needs Node and the packages in .venv")
class WithTheServer(unittest.TestCase):
    def test_the_two_speak_the_same(self):
        server, *_ = web()
        with server:
            base = {"base": f"http://127.0.0.1:{server.port}", "origin": OURS}
            before, reading, after, wrong = run({"call": "status", **base}, {"call": "read", "asked": PAGE, **base},
                                                {"call": "status", **base}, {"call": "read", "asked": PAGE, "token": "x", **base})
        self.assertEqual((before["out"]["state"], before["out"]["left"], after["out"]["left"]), ("ready", 3, 2))
        self.assertEqual(sorted(reading["done"]), ["first", "second"])
        self.assertEqual((reading["out"]["outcome"], reading["out"]["left"]), ("read", 2))
        self.assertIn("flagged", reading["out"]["result"])
        self.assertEqual(wrong["out"]["outcome"], "bot")


if __name__ == "__main__":
    unittest.main()
