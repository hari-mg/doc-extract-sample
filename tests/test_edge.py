"""The forwarder in front of the live server (SPEC sections 9 and 10): a visitor from a country Anthropic does not serve is answered there, and no model runs for them.

What the code must offer:
  edge/served.js: COUNTRIES (the codes of the countries Anthropic lists), served(cf) -> may this visitor have a reading
  edge/worker.js: the Cloudflare Worker for /live. Its settings: ORIGIN (the server's address), FORWARDER_KEY.
"""
import json
import re
import shutil
import subprocess
import unittest
import unicodedata

from samples import ROOT

try:
    import fastapi  # noqa: F401
    import PIL  # noqa: F401
except ImportError:  # python3 without the packages in .venv
    served = None
else:
    from doc_extract.live import CHECK_PAGE
    from test_live import OURS, PAGE
    from test_serve import served
from test_live_client import outcomes, states

SITE = "https://doc-extract.hariharanmohan.com"
ENV = {"ORIGIN": "https://server.example", "FORWARDER_KEY": "made-up-forwarder-key"}
# the list's own words where they differ from the name a browser gives the code
ALSO = {"Congo, Democratic Republic of (DRC)": "Congo - Kinshasa", "Congo (Brazzaville)": "Congo - Brazzaville",
        "Cabo Verde": "Cape Verde", "Czechia (Czech Republic)": "Czechia", "Myanmar": "Myanmar (Burma)",
        "Palestine": "Palestinian Territories", "Saint Vincent and the Grenadines": "St. Vincent & Grenadines", "Türkiye (Turkey)": "Türkiye",
        "Ukraine (except Crimea, Donetsk, Kherson, Luhansk, and Zaporizhzhia regions)": "Ukraine",
        "United States of America": "United States"}


def run(*cases, env=ENV, names=False):
    out = subprocess.run(["node", str(ROOT / "tests" / "edge_run.mjs")], capture_output=True, text=True, timeout=60,
                         input=json.dumps({"env": env, "cases": cases, "names": names}))
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


def plain(name):
    """One spelling of a name: the list and the browser differ in accents, apostrophes and "and"."""
    name = unicodedata.normalize("NFKD", name.replace("&", "and").replace("St.", "Saint").replace("’", "'"))
    return "".join(c for c in name.lower() if c.isalnum())


def at(country, region=None):
    return {"country": country, **({"regionCode": region} if region else {})}


@unittest.skipIf(shutil.which("node") is None, "needs Node")
class Countries(unittest.TestCase):
    def test_the_codes_are_the_countries_on_the_list_as_read(self):
        listed = (ROOT / "research" / "2026-12-27-supported-countries.txt").read_text(encoding="utf-8").split("\n")
        listed = [plain(ALSO.get(name, name)) for name in listed if name]
        coded = [plain(shown) for _, shown in run(names=True)]
        self.assertEqual(sorted(set(listed) - set(coded)), [], "on the list, with no code")
        self.assertEqual(sorted(set(coded) - set(listed)), [], "a code for a country that is not on the list")
        self.assertEqual(len(coded), len(listed))

    def test_the_territories_are_the_ones_recorded(self):
        record = (ROOT / "research" / "2026-12-27-supported-territories.txt").read_text(encoding="utf-8")
        recorded = [code for line in record.splitlines() if line and not line.startswith("#")
                    for code in line.split(":")[1].split()]
        self.assertEqual(sorted(run(names="territories")), sorted(recorded))

    def test_who_is_not_served_is_answered_here(self):
        nowhere = [at("CN"), at("HK"), at("MO"), at("RU"), at("IR"), at("CU"), at("KP"), at("SY"), at("BY"), at("VE"),
                   at("XX"), at("T1"), at(None), {}, None, at("sg "), at("toString"), at("__proto__")]
        got = run(*({"cf": cf} for cf in nowhere), *({"cf": cf, "method": "POST", "body": "{}"} for cf in nowhere))
        for cf, one in zip(nowhere, got):
            with self.subTest(asks=cf):
                self.assertEqual((one["status"], json.loads(one["text"]), one["sent"]), (200, {"state": "elsewhere"}, []))
        for cf, one in zip(nowhere, got[len(nowhere):]):
            with self.subTest(reads=cf):
                self.assertEqual((one["status"], json.loads(one["text"]), one["sent"]), (403, {"outcome": "elsewhere"}, []))
                self.assertEqual(one["headers"]["cache-control"], "no-store")

    def test_countries_and_territories_on_the_list_are_passed_on(self):
        codes = ["SG", "IN", "US", "GB", "TW", "PR", "GU", "RE", "BM", "AW", "GL", "IQ", "SD"]
        got = run(*({"cf": at(code)} for code in codes))
        self.assertEqual([len(one["sent"]) for one in got], [1] * len(codes), codes)

    def test_parts_of_ukraine_are_left_out_and_so_is_a_part_not_known(self):
        out = ["43", "40", "14", "09", "23", "65", None]
        got = run(*({"cf": at("UA", region)} for region in out), {"cf": at("UA", "30")}, {"cf": at("UA", "46")})
        self.assertEqual([len(one["sent"]) for one in got], [0] * len(out) + [1, 1])


@unittest.skipIf(shutil.which("node") is None, "needs Node")
class PassedOn(unittest.TestCase):
    def test_a_reading_goes_to_the_server_with_the_key_and_the_visitor_s_address(self):
        headers = {"content-type": "application/json", "user-agent": "b", "origin": SITE, "x-bot-token": "tok",
                   "x-check-key": "ck", "cf-connecting-ip": "203.0.113.7", "cookie": "a=1", "authorization": "x",
                   "x-forwarder-key": "guess", "x-visitor-address": "9.9.9.9", "x-forwarded-for": "8.8.8.8"}
        (got,) = run({"method": "POST", "headers": headers, "body": '{"page":"h-inv"}', "reply": "a line", "status": 429})
        (sent,) = got["sent"]
        self.assertEqual((sent["url"], sent["method"], sent["body"], sent["redirect"]),
                         ("https://server.example/live", "POST", '{"page":"h-inv"}', "manual"))
        self.assertEqual(sent["headers"], {"content-type": "application/json", "user-agent": "b", "origin": SITE,
                                           "x-bot-token": "tok", "x-check-key": "ck",
                                           "x-forwarder-key": ENV["FORWARDER_KEY"], "x-visitor-address": "203.0.113.7"})
        self.assertEqual((got["status"], got["text"]), (429, "a line"))

    def test_only_a_look_is_given_the_site_s_own_name_when_the_browser_leaves_it_out(self):
        look, reading, other = run({}, {"method": "POST", "body": "{}"}, {"headers": {"origin": "https://somewhere.example"}})
        self.assertEqual(look["sent"][0]["headers"]["origin"], SITE)
        self.assertNotIn("origin", reading["sent"][0]["headers"])
        self.assertEqual(other["sent"][0]["headers"]["origin"], "https://somewhere.example")

    def test_nothing_else_reaches_the_server(self):
        got = run({"path": "/"}, {"path": "/live/x"}, {"path": "/docs"}, {"method": "PUT", "body": "x"},
                  {"method": "OPTIONS"}, {"method": "DELETE"})
        self.assertEqual([one["status"] for one in got], [404, 404, 404, 405, 405, 405])
        self.assertEqual([one["sent"] for one in got], [[]] * 6)

    def test_with_no_server_named_live_reading_is_off(self):
        for env in ({}, {"ORIGIN": "https://server.example"}, {"FORWARDER_KEY": "k"}, {**ENV, "ORIGIN": ""}):
            look, reading, abroad = run({}, {"method": "POST", "body": "{}"}, {"cf": at("CN")}, env=env)
            with self.subTest(env=sorted(env)):
                self.assertEqual((look["status"], json.loads(look["text"])), (200, {"state": "off"}))
                self.assertEqual((reading["status"], json.loads(reading["text"])), (503, {"outcome": "off"}))
                self.assertEqual(json.loads(abroad["text"]), {"state": "elsewhere"})
                self.assertEqual((look["sent"], reading["sent"]), ([], []))

    def test_the_page_takes_a_server_that_cannot_be_reached_as_one(self):
        """Not as the server's own word that a reading failed, which would say the try may have been counted."""
        look, reading = run({"down": True}, {"method": "POST", "body": "{}", "down": True})
        self.assertEqual((look["status"], reading["status"]), (502, 502))
        self.assertEqual(states({"status": 502, "text": look["text"]}), ["unreachable"])
        self.assertEqual(outcomes({"status": 502, "text": reading["text"]}), ["unreachable"])

    def test_google_s_too_many_reaches_the_page_as_busy(self):
        look, reading = run({"status": 429, "reply": "Rate exceeded."},
                            {"method": "POST", "body": "{}", "status": 429, "reply": "Rate exceeded."})
        self.assertEqual(states({"status": look["status"], "text": look["text"]}), ["busy"])
        self.assertEqual(outcomes({"status": reading["status"], "text": reading["text"]}), ["busy"])

    def test_the_server_s_answer_is_handed_on_as_it_is_still_arriving(self):
        look, reading = run({}, {"method": "POST", "body": "{}"})
        self.assertEqual((look["same"], reading["same"]), (True, True))


class Settings(unittest.TestCase):
    def test_the_worker_runs_for_live_and_nothing_else_and_has_one_address(self):
        text = (ROOT / "wrangler.jsonc").read_text(encoding="utf-8")
        said = json.loads(re.sub(r"(?m)^\s*//.*$|(?<=[,{\[])\s*//.*$", "", text))
        self.assertEqual(said["assets"], {"directory": "web", "run_worker_first": ["/live"],
                                          "not_found_handling": "404-page"})  # else a missing file runs the Worker
        self.assertEqual((said["workers_dev"], said["preview_urls"], said["observability"]["enabled"]), (False, False, False))
        self.assertEqual([one["pattern"] for one in said["routes"]], ["doc-extract.hariharanmohan.com"])
        missing = (ROOT / "web" / "404.html").read_text(encoding="utf-8")  # the page that setting serves
        addresses = re.findall(r'(?:href|src)="([^"]+)"', missing)
        self.assertEqual([a for a in addresses if not a.startswith("/")], [], "an address one folder down would miss")

    @unittest.skipIf((ROOT / "PUBLIC-COPY.txt").exists(), "the public copy leaves them blank")
    def test_the_lines_the_deploy_fills_are_filled(self):
        said = json.loads(re.sub(r"(?m)^\s*//.*$|(?<=[,{\[])\s*//.*$", "", (ROOT / "wrangler.jsonc").read_text(encoding="utf-8")))
        page = dict(re.findall(r'<meta name="(live-[a-z-]+)" content="([^"]*)">', (ROOT / "web" / "index.html").read_text(encoding="utf-8")))
        self.assertEqual(page["live-server"], "https://" + said["routes"][0]["pattern"])  # the server's PAGE_ORIGINS too
        self.assertRegex(page["live-bot-check"], r"^0x4[A-Za-z0-9_-]{20,}$")  # a real sitekey, not a test one (1x, 2x, 3x)
        self.assertRegex(said["vars"]["ORIGIN"], r"^https://[a-z0-9-]+(\.[a-z0-9-]+)*\.run\.app$")


@unittest.skipIf(served is None or shutil.which("node") is None, "needs Node and the packages in .venv")
class WithTheRealServer(unittest.TestCase):
    """The two ends agree: the headers' names, the site's name on a look, the lines of a reading."""

    def test_a_look_and_a_reading_go_through(self):
        web, store, first, _ = served(forwarder_key=ENV["FORWARDER_KEY"])
        with web:
            env = {**ENV, "ORIGIN": f"http://127.0.0.1:{web.port}"}
            heads = {"origin": OURS, "content-type": "application/json", "x-bot-token": "good",
                     "cf-connecting-ip": "203.0.113.7", "user-agent": "b"}
            look, reading, again = run({"real": True, "headers": {"cf-connecting-ip": "203.0.113.7", "user-agent": "b"}},
                                       {"real": True, "method": "POST", "headers": heads, "body": json.dumps(PAGE)},
                                       {"real": True, "headers": {"cf-connecting-ip": "203.0.113.7", "user-agent": "b"}}, env=env)
        self.assertEqual((look["status"], json.loads(look["text"])["left"]), (200, 3))
        events = [json.loads(line) for line in reading["text"].splitlines()]
        self.assertEqual((reading["status"], events[-1]["outcome"], events[-1]["left"]), (200, "read", 2))
        self.assertEqual(json.loads(again["text"])["left"], 2)

    def test_the_daily_check_goes_through(self):
        web, *_ = served(forwarder_key=ENV["FORWARDER_KEY"])
        with web:
            heads = {"content-type": "application/json", "x-check-key": "the-check-key"}
            (reading,) = run({"real": True, "method": "POST", "headers": heads, "body": json.dumps(CHECK_PAGE),
                              "cf": at("US")}, env={**ENV, "ORIGIN": f"http://127.0.0.1:{web.port}"})
        self.assertEqual((reading["status"], json.loads(reading["text"].splitlines()[-1])["outcome"]), (200, "read"))


if __name__ == "__main__":
    unittest.main()
