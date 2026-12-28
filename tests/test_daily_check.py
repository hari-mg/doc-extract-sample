"""The daily check (SPEC sections 9, 11 and 12), over the real server code on this machine, the models stood in for.
Nothing goes further than 127.0.0.1.

What the code must offer:
  deploy/daily_check.py, standard library only: looks at the page and at GET /live, reads the one fixed page with the
      check key, and prints one line. Exit 0: fine, or not read only because another check is under way. Exit 1: what is
      wrong, a day that is paused included.
      main(env, argv) -> the exit code. Settings: CHECK_KEY, DEMO_URL; the flag --fail-on-purpose
  .github/workflows/daily-check.yml: runs it, by hand only until the deploy
"""
import contextlib
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
from unittest import mock

from samples import ROOT

try:
    import fastapi  # noqa: F401
    import PIL  # noqa: F401
    import uvicorn  # noqa: F401
except ImportError:  # python3 without the packages in .venv
    serve = None
else:
    from doc_extract import live, serve
    from doc_extract.model import ModelGone, QuotaExceeded, Timeout
    from test_edge import run as forwarder
    from test_live import GEMMA, TWO, Fake, said, service
    from test_serve import Served
    from fastapi.responses import HTMLResponse

SCRIPT = ROOT / "deploy" / "daily_check.py"
WORKFLOW = ROOT / ".github" / "workflows" / "daily-check.yml"
KEY = "the-check-key"  # the one test_live's service takes
FORWARDER_KEY = "made-up-forwarder-key"
# the page with the two lines the deploy fills left blank, whatever web/index.html holds
AS_WRITTEN = re.sub(r'(name="live-(?:server|bot-check)" content=")[^"]*"', r'\1"', (ROOT / "web" / "index.html").read_text(encoding="utf-8"))


HERE = "http://the-address-being-checked.invalid"  # each stand-in puts its own address in its place


def deployed(server=HERE, site_key="0xMadeUpSiteKey"):
    """web/index.html with the two lines the deploy fills."""
    return (AS_WRITTEN.replace('name="live-server" content=""', f'name="live-server" content="{server}"')
            .replace('name="live-bot-check" content=""', f'name="live-bot-check" content="{site_key}"'))


def check(address, key=KEY, *flags):
    """The script as the workflow runs it, with no installed package in reach: (exit code, what it printed)."""
    env = {"PATH": os.environ.get("PATH", ""), "DEMO_URL": address}
    if key is not None:
        env["CHECK_KEY"] = key
    out = subprocess.run([sys.executable, "-I", "-S", "-B", str(SCRIPT), *flags], capture_output=True, text=True,
                         timeout=60, env=env)
    return out.returncode, out.stdout + out.stderr


def module():
    spec = importlib.util.spec_from_file_location("daily_check", SCRIPT)
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


@contextlib.contextmanager
def running(made=None, first=None, second=None, forwarder_key="", **settings):
    """The real web layer on this machine, answering pages at its own address, with our page as deployed at /:
    (address, store, service)."""
    store = None
    if made is None:
        made, store = service(first or Fake(), second or Fake(name="fake:two"), **settings)
    api = serve.app(made, forwarder_key=forwarder_key)
    page = []
    api.get("/")(lambda: HTMLResponse(page[0]))
    with Served(api) as web:
        address = f"http://127.0.0.1:{web.port}"
        page.append(deployed(server=address))
        made.settings["origins"].append(address)
        yield address, store, made


class Small(http.server.BaseHTTPRequestHandler):
    """A stand-in for whatever might answer at the address. answer(handler) -> (status, headers, body)."""

    def do_GET(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        self.server.got.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        status, headers, out = self.server.answer(self.server.got[-1])
        out = out.replace(HERE.encode(), f"http://127.0.0.1:{self.server.server_address[1]}".encode())
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_POST = do_GET

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def answering(answer):
    """(address, the requests it got) for a server that says whatever answer(request) returns."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Small)
    server.answer, server.got = answer, []
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", server.got
    finally:
        server.shutdown()
        server.server_close()
        thread.join(10)


def said_to(get=None, post=None, page=None):
    """An answer for `answering`: (status, body) for the look, for the reading and for the page at /."""
    ready = (200, {"state": "ready", "left": 3, "resets_at": "2026-12-28T00:00:00Z"})

    def answer(request):
        if request[1] == "/":
            status, text = page or (200, deployed())
            return status, {"content-type": "text/html; charset=utf-8"}, text.encode()
        status, body = (get or ready) if request[0] == "GET" else post
        raw = body if isinstance(body, bytes) else (json.dumps(body) + "\n").encode()
        return status, {"content-type": "application/json"}, raw

    return answer


class Case(unittest.TestCase):
    def one_line(self, got, code, *words):
        """One line, the expected exit, the words in it, and never the key."""
        status, out = got
        self.assertEqual((status, len(out.strip().splitlines())), (code, 1), out)
        for word in words:
            self.assertIn(word, out)
        self.assertNotIn(KEY, out)
        return out


@unittest.skipIf(serve is None, "needs the packages in .venv")
class Healthy(Case):
    def test_it_looks_and_reads_the_fixed_page_on_its_own_part_of_the_day(self):
        first, second = Fake(), Fake(name="fake:two")
        first.id, second.id = GEMMA, TWO  # counted, so that the two parts can be told apart
        with running(first=first, second=second) as (address, store, _):
            self.one_line(check(address), 0, "OK", "read")
        self.assertEqual((len(first.asked), len(second.asked)), (1, 1))
        (day,) = store.days.values()
        self.assertEqual((day["used"]["demo"], day["visitors"], day.get("readings", 0)), (0, {}, 0))
        self.assertGreater(day["used"]["check"], 0)

    def test_a_key_with_a_line_break_after_it_is_still_the_key(self):
        with running() as (address, *_):
            self.one_line(check(address + "/", KEY + "\n"), 0, "OK")

    def test_the_visitors_part_used_up_does_not_stop_the_check(self):
        with running(readings_per_day=0) as (address, *_):
            self.one_line(check(address), 0, "OK", "read")

    @unittest.skipIf(shutil.which("node") is None, "needs Node")
    def test_it_gets_through_the_real_forwarder(self):
        with running(forwarder_key=FORWARDER_KEY) as (address, _, made):
            with in_front(address) as (public, _):
                made.settings["origins"].append(public)
                self.one_line(check(public), 0, "OK", "read")
                self.one_line(check(address), 1, "403")  # past the forwarder the server answers nobody


@contextlib.contextmanager
def in_front(server, country="SG", env=None):
    """edge/worker.js in front of the server, as it will be at the public address."""
    env = {"ORIGIN": server, "FORWARDER_KEY": FORWARDER_KEY} if env is None else env

    def answer(request):
        method, path, headers, body = request
        if path == "/":  # a file of the site: Cloudflare serves it without the forwarder
            return 200, {"content-type": "text/html; charset=utf-8"}, deployed().encode()
        (out,) = forwarder({"method": method, "path": path, "headers": headers, "real": True, "cf": {"country": country},
                            **({"body": body.decode()} if method == "POST" else {})}, env=env)
        kept = {k: v for k, v in out["headers"].items() if k == "content-type"}
        return out["status"], kept, out["text"].encode()

    with answering(answer) as found:
        yield found


@unittest.skipIf(serve is None, "needs the packages in .venv")
class APausedDayFails(Case):
    """It can mean the Claude credit ran out, so it must not pass."""

    def paused(self, address):
        self.one_line(check(address), 1, "FAILED", "not read", "paused", "credit", "allowance", "already ran today")

    def test_the_provider_says_the_allowance_is_gone_and_later_the_day_is_paused(self):
        with mock.patch.object(live, "logging"), running(first=Fake(QuotaExceeded("used up"))) as (address, *_):
            self.paused(address)
            self.paused(address)

    def test_running_it_again_after_the_credit_ran_out_does_not_turn_it_green(self):
        second = Fake(QuotaExceeded("no credit"), name="fake:two")
        with mock.patch.object(live, "logging"), running(second=second) as (address, *_):
            self.one_line(check(address), 1, "FAILED", "second reader")
            self.paused(address)

    def test_the_check_s_own_part_is_used_up(self):
        first = Fake()
        first.id = GEMMA
        with running(first=first) as (address, store, made):
            hold = made.limit.take(None, made.settings["check_neurons"], check=True)
            made.limit.sent(hold)
            made.limit.settle(hold, None)
            self.paused(address)
        self.assertEqual(first.asked, [])

    def test_another_check_under_way_is_not_breakage(self):
        busy = said_to(post=(429, {"outcome": "busy", "left": 3, "resets_at": "x"}))
        with answering(busy) as (address, _):
            self.one_line(check(address), 0, "OK", "not read", "under way")


@unittest.skipIf(serve is None, "needs the packages in .venv")
class ThePage(Case):
    def looked_at(self, page, *words):
        with answering(said_to(page=page, post=(200, {"outcome": "failed"}))) as (address, got):
            self.one_line(check(address), 1, "FAILED", *words)
        self.assertEqual([(method, path) for method, path, *_ in got], [("GET", "/")])

    def test_it_does_not_answer_200(self):
        for status in (404, 500):
            with self.subTest(status):
                self.looked_at((status, deployed()), "the page", str(status))

    def test_it_is_not_our_page(self):
        gone = (ROOT / "web" / "404.html").read_text(encoding="utf-8")
        for name, text in (("our own not-found page", gone), ("somebody else's", "<title>Parked</title>"), ("empty", "")):
            with self.subTest(name):
                self.looked_at((200, text), "not our page")

    def test_a_line_the_deploy_fills_is_empty(self):
        self.looked_at((200, AS_WRITTEN), "live-server")  # as the page is before a deploy
        self.looked_at((200, deployed(server="")), "live-server")
        self.looked_at((200, deployed(server="  ")), "live-server")
        self.looked_at((200, deployed(site_key="")), "live-bot-check")

    def test_the_line_for_the_server_points_somewhere_else(self):
        # the page calls that address for live reading, so a wrong one stops every visitor
        for elsewhere in ("https://old.example.invalid", HERE + "/", HERE + "/live"):
            with self.subTest(elsewhere):
                self.looked_at((200, deployed(server=elsewhere)), "live-server")


@unittest.skipIf(serve is None, "needs the packages in .venv")
class Breakage(Case):
    def read_with(self, first=None, second=None):
        with mock.patch.object(live, "logging"), running(first=first, second=second) as (address, *_):
            return check(address)

    def test_the_first_reader_does_not_answer(self):
        self.one_line(self.read_with(first=Fake(Timeout("slow"))), 1, "FAILED", "the reading failed")

    def test_a_reader_is_not_there(self):
        self.one_line(self.read_with(first=Fake(ModelGone("wrong key"))), 1, "FAILED", "live reading is off")

    def test_the_second_reader_does_not_answer(self):
        for error in (Timeout("slow"), ModelGone("wrong key"), QuotaExceeded("no credit")):
            with self.subTest(type(error).__name__):
                self.one_line(self.read_with(second=Fake(error, name="fake:two")), 1, "FAILED", "second reader")

    def test_the_readers_cannot_name_our_own_page(self):
        other = json.dumps({"type": "other", "instructions": None, "values": {}, "rows": []})
        self.one_line(self.read_with(Fake(other), Fake(other, name="fake:two")), 1, "FAILED", "type_unknown")

    def test_a_value_the_readers_get_wrong_is_not_breakage(self):
        wrong = said(total="1.00")
        self.one_line(self.read_with(Fake(wrong), Fake(wrong, name="fake:two")), 0, "OK", "read")

    def test_a_wrong_key(self):
        first = Fake()
        with running(first=first) as (address, *_):
            status, out = check(address, "a-guessed-key")
        self.one_line((status, out), 1, "FAILED", "CHECK_KEY")
        self.assertNotIn("a-guessed-key", out)
        self.assertEqual(first.asked, [])

    def test_live_reading_switched_off(self):
        with running(made=serve.Off(live.settings({}))) as (address, *_):
            self.one_line(check(address), 1, "FAILED", "live reading is off")

    @unittest.skipIf(shutil.which("node") is None, "needs Node")
    def test_the_forwarder_has_no_server(self):
        with in_front("", env={}) as (public, got):
            self.one_line(check(public), 1, "FAILED", "live reading is off")
        self.assertEqual([one[:2] for one in got], [("GET", "/"), ("GET", "/live")])

    @unittest.skipIf(shutil.which("node") is None, "needs Node")
    def test_the_server_behind_the_forwarder_does_not_answer(self):
        with answering(said_to()) as (closed, _):
            pass  # its port is free again: nobody listens
        with in_front(closed) as (public, _):
            self.one_line(check(public), 1, "FAILED", "502")

    @unittest.skipIf(shutil.which("node") is None, "needs Node")
    def test_the_check_is_taken_to_be_in_a_country_that_is_not_served(self):
        with running(forwarder_key=FORWARDER_KEY) as (address, *_):
            with in_front(address, country="CN") as (public, _):
                self.one_line(check(public), 1, "FAILED", "country")

    def test_the_status_cannot_be_told(self):
        made, _ = service()
        made.status = mock.Mock(side_effect=RuntimeError("the store is down"))
        with self.assertLogs(level="ERROR"), running(made=made) as (address, *_):
            self.one_line(check(address), 1, "FAILED", "500")

    def test_nobody_listens(self):
        with answering(said_to()) as (closed, _):
            pass
        self.one_line(check(closed), 1, "FAILED", "could not be reached")

    def test_answers_that_are_not_ours(self):
        read = lambda result: (200, {"outcome": "read", "result": result})
        for name, answer in (("a page instead of the status", said_to(get=(200, b"<html>hello</html>"))),
                             ("a status of no kind we know", said_to(get=(200, {"state": "sleeping"}))),
                             ("the look is not found", said_to(get=(404, b"Not found"))),
                             ("cut off after one reader", said_to(post=(200, {"done": "first"}))),
                             ("nothing at all", said_to(post=(200, b""))),
                             ("a gateway's own page", said_to(post=(502, b"<html>\nbad gateway\n</html>"))),
                             ("read, with no result", said_to(post=(200, {"outcome": "read"}))),
                             ("read, with an empty result", said_to(post=read({}))),
                             ("an outcome that repeats the key", said_to(post=(200, {"outcome": KEY}))),
                             ("paused, as a fault", said_to(post=(500, {"outcome": "paused"})))):
            with self.subTest(name), answering(answer) as (address, _):
                self.one_line(check(address), 1, "FAILED")

    def test_an_answer_that_never_comes(self):
        hold = threading.Event()
        daily = module()

        def answer(request):
            hold.wait(10)
            return said_to()(request)

        out = io.StringIO()
        with answering(answer) as (address, _), mock.patch.object(daily, "LOOK_SECONDS", 0.3):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                status = daily.main({"DEMO_URL": address, "CHECK_KEY": KEY}, [])
            hold.set()
        self.one_line((status, out.getvalue()), 1, "FAILED", "could not be reached")


@unittest.skipIf(serve is None, "needs the packages in .venv")
class TheKeyAndTheAddress(Case):
    def test_the_key_goes_only_with_the_reading(self):
        with answering(said_to(post=(200, {"outcome": "failed"}))) as (address, got):
            check(address)
        self.assertEqual([(method, path, headers.get("x-check-key")) for method, path, headers, _ in got],
                         [("GET", "/", None), ("GET", "/live", None), ("POST", "/live", KEY)])
        self.assertEqual(got[1][2]["origin"], address)
        self.assertEqual(json.loads(got[2][3]), live.CHECK_PAGE)

    def test_a_redirect_is_not_followed_and_the_key_does_not_travel(self):
        with answering(said_to(post=(200, {"outcome": "failed"}))) as (elsewhere, got_there):
            for method, path, status in (("GET", "/", 301), ("GET", "/live", 302), ("POST", "/live", 302),
                                         ("POST", "/live", 307)):
                def answer(request, method=method, path=path, status=status):
                    if request[:2] == (method, path):
                        return status, {"location": elsewhere + "/live"}, b""
                    return said_to()(request)

                with self.subTest(method=method, path=path, status=status), answering(answer) as (address, _):
                    self.one_line(check(address), 1, "FAILED", str(status))
        self.assertEqual(got_there, [])

    def test_no_key_and_nothing_is_asked(self):
        with answering(said_to()) as (address, got):
            for key in (None, "", "  \n"):
                self.one_line(check(address, key), 1, "FAILED", "CHECK_KEY is not set")
        self.assertEqual(got, [])

    def test_a_key_that_cannot_be_sent_is_not_shown(self):
        with answering(said_to()) as (address, got):
            for bad in ("made-up-one\nmade-up-two", "made-up-one\tmade-up-two", "made-up-on\u00e9"):
                status, out = check(address, bad)
                self.one_line((status, out), 1, "FAILED", "CHECK_KEY")
                self.assertNotIn("made-up", out)
        self.assertEqual(got, [])

    def test_only_https_or_this_machine(self):
        for bad in ("http://example.invalid", "ftp://example.invalid", "example.invalid", "https://example.invalid/live",
                    "https://name@example.invalid", "https://", "https://example.invalid:port"):
            with self.subTest(bad):
                self.one_line(check(bad), 1, "FAILED", "DEMO_URL")

    def test_with_no_address_it_asks_nothing(self):
        """A default of our own address would send someone else's key to our server."""
        for given in ({}, {"DEMO_URL": ""}, {"DEMO_URL": " \n"}):
            with self.subTest(given):
                out = io.StringIO()
                with contextlib.redirect_stderr(out):
                    status = module().main({**given, "CHECK_KEY": KEY}, [])
                self.one_line((status, out.getvalue()), 1, "FAILED", "DEMO_URL is not set")

    def test_the_page_is_the_one_the_server_lets_the_key_read(self):
        self.assertEqual(module().CHECK_PAGE, live.CHECK_PAGE)

    def test_failing_on_purpose_asks_nothing_and_needs_nothing(self):
        with answering(said_to()) as (address, got):
            self.one_line(check(address, None, "--fail-on-purpose"), 1, "FAILED", "on purpose")
        self.assertEqual(got, [])


@unittest.skipIf((ROOT / "PUBLIC-COPY.txt").exists(), "the workflow is not in the public copy")
class TheWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.live = "\n".join(line for line in self.text.splitlines() if not line.lstrip().startswith("#"))

    def test_by_hand_only_until_the_deploy(self):
        self.assertIn("workflow_dispatch:", self.live)
        for trigger in ("schedule:", "cron:", "push:", "pull_request"):
            self.assertNotIn(trigger, self.live)

    def test_the_daily_time_is_written_down_at_an_odd_minute(self):
        (minute, hour), = re.findall(r"^\s*#\s*- cron: '(\d+) (\d+) \* \* \*'$", self.text, re.M)
        self.assertEqual((int(minute) % 2, int(hour)), (1, 0))  # soon after the day's allowance starts again
        self.assertRegex(self.text, r"(?m)^  # schedule:$")  # uncommenting the two lines puts it under `on`

    def test_it_runs_the_script_with_the_key_from_the_secrets(self):
        self.assertIn("python3 -B deploy/daily_check.py", self.live)
        self.assertIn("CHECK_KEY: ${{ secrets.CHECK_KEY }}", self.live)
        public = live.settings({})["origins"][0]  # our own workflow names our address; the script names none
        self.assertIn("DEMO_URL: ${{ vars.DEMO_URL || '" + public + "' }}", self.live)
        self.assertEqual(self.live.count("CHECK_KEY"), 2)  # that one line: never in a command, where a log shows it
        self.assertIn("--fail-on-purpose", self.live)
        self.assertIn("actions/checkout@v7", self.live)  # as the sibling samples
        self.assertRegex(self.live, r"timeout-minutes: \d+")
        self.assertRegex(self.live, r"permissions:\n  contents: read\n")


if __name__ == "__main__":
    unittest.main()
