"""The web layer of live reading (SPEC sections 7, 9 and 10), over a real server on this machine, the models stood in for.

What the code must offer, in doc_extract/serve.py:
  app(service, forwarder_key="") -> the web app: GET /live (what a visitor can be told) and POST /live (a reading). With a
      key, only the forwarder that sends it is answered, and it names the visitor's address
  build(env, store=None) -> the service, or ValueError naming what is missing or unsafe
  create(env) -> the app for that environment
  main(env) -> serves it, writing no access log
"""
import base64
import http.client
import json
import socket
import threading
import time
import unittest
from unittest import mock

from fake_firestore import Google

try:
    import fastapi  # noqa: F401
    import PIL  # noqa: F401
    import uvicorn
except ImportError:  # python3 without the packages in .venv
    serve = None
else:
    from doc_extract import limits, live, serve
    from doc_extract.live import CHECK_PAGE
    from test_live import OURS, PAGE, Fake, service

OTHER = "https://somewhere.example"
ON = {"LIVE_READING": "on", "VISITOR_SECRET": "s", "BOT_CHECK": "local",
      "LIVE_FIRST_PROVIDER": "claude-code", "LIVE_FIRST_MODEL": "claude-sonnet-5-6",
      "LIVE_SECOND_PROVIDER": "claude-code", "LIVE_SECOND_MODEL": "claude-haiku-5-5"}
CLOUD = {**ON, "K_SERVICE": "doc-extract", "BOT_CHECK": "", "TURNSTILE_SECRET": "0x4AAA-real",
         "LIVE_FIRST_PROVIDER": "workers-ai", "LIVE_FIRST_MODEL": "@cf/google/gemma-4-26b-a4b-it",
         "LIVE_SECOND_PROVIDER": "workers-ai", "LIVE_SECOND_MODEL": "@cf/other/two",
         "CLOUDFLARE_ACCOUNT_ID": "acc", "CLOUDFLARE_API_TOKEN": "tok", "FORWARDER_KEY": "made-up-forwarder-key"}
PNG = b"\x89PNG\r\n\x1a\n" + bytes(200)


def priced():
    """A price for a second Workers AI model, which the demo has not chosen yet."""
    real = live.settings

    def settings(env):
        out = real(env)
        out["neurons_per_million"] = {**out["neurons_per_million"], "@cf/other/two": {"input": 1, "output": 1}}
        return out

    return mock.patch.object(serve.live, "settings", settings)


class Served:
    def __init__(self, api):
        config = uvicorn.Config(api, host="127.0.0.1", port=0, log_level="critical", access_log=False, proxy_headers=False)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run)

    def __enter__(self):
        self.thread.start()
        end = time.monotonic() + 10
        while not self.server.started:
            if time.monotonic() > end:
                raise RuntimeError("the server did not start")
            time.sleep(0.01)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        return self

    def __exit__(self, *error):
        self.server.should_exit = True
        self.thread.join(10)

    def open(self, method, path="/live", body=None, headers=()):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        connection.request(method, path, body=body, headers=dict(headers))
        return connection, connection.getresponse()

    def call(self, method, path="/live", body=None, headers=()):
        connection, reply = self.open(method, path, body, headers)
        raw, got = reply.read(), {k.lower(): v for k, v in reply.getheaders()}
        connection.close()
        return reply.status, got, raw

    def part(self, sent, declared, drip=0, wait=20):
        """A POST whose body is declared but only partly sent, a byte at a time when drip. The status, or None."""
        head = (f"POST /live HTTP/1.1\r\nhost: x\r\norigin: {OURS}\r\ncontent-type: application/json\r\n"
                f"content-length: {declared}\r\n\r\n").encode()
        with socket.create_connection(("127.0.0.1", self.port), timeout=wait if not drip else drip) as line:
            line.sendall(head + sent)
            end = time.monotonic() + wait
            while time.monotonic() < end:
                try:
                    got = line.recv(100)
                    return int(got.split()[1]) if got else None
                except TimeoutError:
                    if not drip:
                        return None
                    line.sendall(b" ")
        return None

    def closes(self, content_type, sent, declared, wait=4):
        """A refused request that goes on sending, a byte at a time: (the status, whether the server hung up)."""
        head = (f"POST /live HTTP/1.1\r\nhost: x\r\norigin: {OURS}\r\ncontent-type: {content_type}\r\n"
                f"content-length: {declared}\r\n\r\n").encode()
        answer = b""
        with socket.create_connection(("127.0.0.1", self.port), timeout=0.2) as line:
            line.sendall(head + sent)
            end = time.monotonic() + wait
            while time.monotonic() < end:
                try:
                    got = line.recv(4000)
                    if not got:
                        return int(answer.split()[1]), True
                    answer += got
                except TimeoutError:
                    try:
                        line.sendall(b" ")
                    except OSError:
                        return int(answer.split()[1]), True
                except OSError:
                    return int(answer.split()[1]), True
        return int(answer.split()[1]) if answer else None, False

    def read(self, request=PAGE, **headers):
        heads = {"origin": OURS, "content-type": "application/json", "x-bot-token": "good",
                 **{k.replace("_", "-"): v for k, v in headers.items()}}
        body = request if isinstance(request, bytes) else json.dumps(request).encode()
        status, got, raw = self.call("POST", body=body, headers={k: v for k, v in heads.items() if v})
        return status, got, [json.loads(line) for line in raw.splitlines()]


def served(first=None, second=None, forwarder_key="", **settings):
    first, second = first or Fake(), second or Fake(name="fake:two")
    made, store = service(first, second, **settings)
    return Served(serve.app(made, forwarder_key=forwarder_key)), store, first, second


def left(web, **headers):
    status, _, raw = web.call("GET", headers={"origin": OURS, "user-agent": "b", **headers})
    return json.loads(raw)["left"]


@unittest.skipIf(serve is None, "needs the packages in .venv")
class Status(unittest.TestCase):
    def test_our_page_is_told_and_may_read_the_answer(self):
        web, *_ = served()
        with web:
            status, headers, raw = web.call("GET", headers={"origin": OURS})
        said = json.loads(raw)
        self.assertEqual((status, said["state"], said["left"]), (200, "ready", 3))
        self.assertEqual(headers["access-control-allow-origin"], OURS)
        self.assertEqual(headers["cache-control"], "no-store")

    def test_another_site_is_not(self):
        web, *_ = served()
        with web:
            status, headers, _ = web.call("GET", headers={"origin": OTHER})
        self.assertEqual(status, 403)
        self.assertNotIn("access-control-allow-origin", headers)

    def test_the_browser_asks_first_and_only_ours_is_let_through(self):
        web, *_ = served()
        asking = {"access-control-request-method": "POST", "access-control-request-headers": "content-type,x-bot-token"}
        with web:
            ours = web.call("OPTIONS", headers={"origin": OURS, **asking})
            other = web.call("OPTIONS", headers={"origin": OTHER, **asking})
        self.assertEqual(ours[0], 200)
        self.assertEqual(ours[1]["access-control-allow-origin"], OURS)
        self.assertIn("x-bot-token", ours[1]["access-control-allow-headers"].lower())
        self.assertNotIn("access-control-allow-origin", other[1])

    def test_no_pages_that_describe_the_server(self):
        web, *_ = served()
        with web:
            codes = [web.call("GET", path)[0] for path in ("/", "/docs", "/redoc", "/openapi.json")]
        self.assertEqual(codes, [404, 404, 404, 404])


@unittest.skipIf(serve is None, "needs the packages in .venv")
class Reading(unittest.TestCase):
    def test_the_events_come_as_lines(self):
        web, *_ = served()
        with web:
            status, headers, events = web.read()
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"].split(";")[0], "application/x-ndjson")
        self.assertEqual(headers["x-content-type-options"], "nosniff")
        self.assertEqual(headers["access-control-allow-origin"], OURS)
        self.assertEqual(headers["cache-control"], "no-store")
        self.assertEqual(sorted(e["done"] for e in events[:-1]), ["first", "second"])
        self.assertEqual((events[-1]["outcome"], events[-1]["left"]), ("read", 2))

    def test_the_first_reader_is_told_before_the_second_has_finished(self):
        """By order, not by seconds: preparing the page takes over 10 s in an emulated container."""
        gate = threading.Event()

        class Held(Fake):
            over = False

            def chat(self, **ask):
                gate.wait(20)  # ends by itself, so that a server holding the first line back fails and does not hang
                self.over = True
                return super().chat(**ask)

        second = Held(name="fake:two")
        web, *_ = served(second=second)
        with web:
            connection, reply = web.open("POST", body=json.dumps(PAGE).encode(), headers={
                "origin": OURS, "content-type": "application/json", "x-bot-token": "good"})
            first = json.loads(reply.readline())
            second_was_over = second.over
            gate.set()
            rest = [json.loads(line) for line in reply.read().splitlines()]
            connection.close()
        self.assertEqual(first, {"done": "first"})
        self.assertFalse(second_was_over, "the first line came only after the second reader had answered")
        self.assertEqual(rest[-1]["outcome"], "read")

    def test_a_visitor_who_leaves_is_still_counted_and_settled(self):
        gate = threading.Event()
        web, store, *_ = served(second=Fake(name="fake:two", wait=gate))
        with web:
            connection, reply = web.open("POST", body=json.dumps(PAGE).encode(), headers={
                "origin": OURS, "content-type": "application/json", "x-bot-token": "good", "user-agent": "b"})
            reply.readline()
            reply.close()
            connection.close()
            gate.set()
            end = time.monotonic() + 10
            while time.monotonic() < end and any(day["holds"] for day in store.days.values()):
                time.sleep(0.05)
            now_left = left(web)
        (day,) = store.days.values()
        self.assertEqual((day["holds"], now_left), ({}, 2))

    def test_the_status_of_a_refusal_is_the_reply_s(self):
        web, _, first, _ = served()
        with web:
            no_token = web.read(x_bot_token="wrong")
            no_origin = web.read(origin="")
        self.assertEqual((no_token[0], no_token[2][-1]["outcome"]), (403, "bot"))
        self.assertEqual((no_origin[0], no_origin[2][-1]["outcome"]), (403, "refused"))
        self.assertEqual(first.asked, [])

    def test_the_daily_check_needs_its_key_and_no_origin(self):
        web, *_ = served()
        with web:
            good = web.read(CHECK_PAGE, origin="", x_bot_token="", x_check_key="the-check-key")
            bad = web.read(CHECK_PAGE, origin="", x_bot_token="", x_check_key="guess")
        self.assertEqual((good[0], good[2][-1]["outcome"]), (200, "read"))
        self.assertEqual((bad[0], bad[2][-1]["outcome"]), (403, "refused"))

    def test_a_fault_of_ours_is_told_to_the_page(self):
        made, _ = service()
        made.read = mock.Mock(side_effect=RuntimeError("the store is down"))
        made.status = mock.Mock(side_effect=RuntimeError("the store is down"))
        with self.assertLogs(level="ERROR"), Served(serve.app(made)) as web:
            read = web.read()
            status, headers, raw = web.call("GET", headers={"origin": OURS})
        self.assertEqual((read[0], read[2]), (500, [{"outcome": "failed"}]))
        self.assertEqual((status, json.loads(raw)), (500, {"outcome": "failed"}))
        self.assertEqual((read[1]["access-control-allow-origin"], headers["access-control-allow-origin"]), (OURS, OURS))


@unittest.skipIf(serve is None, "needs the packages in .venv")
class NothingElseIsTakenIn(unittest.TestCase):
    """SPEC section 10: the server never accepts a picture."""

    def refused(self, *tries):
        web, store, first, second = served()
        with web:
            got = [web.read(body, **headers) for body, headers in tries]
        self.assertEqual((first.asked, second.asked, store.days), ([], [], {}))
        for _, _, events in got:
            self.assertEqual(events, [{"outcome": "refused"}])
        return [status for status, _, _ in got]

    def test_a_picture_sent_straight_to_the_server(self):
        form = b'--x\r\ncontent-disposition: form-data; name="file"; filename="a.png"\r\n\r\n' + PNG + b"\r\n--x--\r\n"
        self.assertEqual(self.refused((PNG, {"content_type": "image/png"}),
                                      (form, {"content_type": "multipart/form-data; boundary=x"}),
                                      (json.dumps(PAGE).encode(), {"content_type": "text/plain"}),
                                      (json.dumps(PAGE).encode(), {"content_type": ""})), [415, 415, 415, 415])

    def test_a_picture_inside_the_request(self):
        small = {**PAGE, "picture": base64.b64encode(PNG[:100]).decode()}
        large = {**PAGE, "picture": base64.b64encode(PNG * 20).decode()}
        self.assertEqual(self.refused((small, {}), (large, {})), [400, 413])

    def test_it_stops_reading_as_soon_as_there_is_too_much(self):
        web, *_ = served()
        with web:
            self.assertEqual(web.part(b"x" * 2000, declared=10_000_000, wait=3), 413)

    def test_a_body_that_does_not_arrive_is_given_up(self):
        web, store, first, _ = served()
        with mock.patch.object(serve, "BODY_SECONDS", 0.5), web:
            stalled = web.part(b"{", declared=100, wait=5)
            dripped = web.part(b"{", declared=100, drip=0.2, wait=5)
        self.assertEqual((stalled, dripped, first.asked, store.days), (408, 408, [], {}))

    def test_after_a_refusal_before_the_whole_body_the_server_hangs_up(self):
        web, *_ = served()
        with mock.patch.object(serve, "BODY_SECONDS", 0.5), web:
            got = [web.closes("image/png", b"x", declared=100_000), web.closes("application/json", b"x" * 2000, declared=100_000),
                   web.closes("application/json", b"{", declared=100_000)]
        self.assertEqual(got, [(415, True), (413, True), (408, True)])

    def test_leaving_in_the_middle_of_a_request_is_not_a_fault(self):
        web, store, *_ = served()
        with web, self.assertNoLogs("uvicorn.error", level="ERROR"):
            head = (f"POST /live HTTP/1.1\r\nhost: x\r\norigin: {OURS}\r\ncontent-type: application/json\r\n"
                    "content-length: 100\r\n\r\n{").encode()
            with socket.create_connection(("127.0.0.1", web.port), timeout=5) as line:
                line.sendall(head)
                time.sleep(0.2)
            time.sleep(0.5)
        self.assertEqual(store.days, {})

    def test_a_slow_bot_check_does_not_hold_up_others(self):
        gate = threading.Event()
        made, _ = service(passes=lambda token, address: gate.wait(10))
        with Served(serve.app(made)) as web:
            reading = threading.Thread(target=web.read)
            reading.start()
            time.sleep(0.3)
            started = time.monotonic()
            status = web.call("GET", headers={"origin": OURS})[0]
            waited = time.monotonic() - started
            gate.set()
            reading.join(30)
        self.assertEqual(status, 200)
        self.assertLess(waited, 5)

    def test_what_is_not_a_request(self):
        self.assertEqual(self.refused((b"{", {}), (b"[" * 900, {}), (b"[1]", {}), (b'"h-inv"', {}), (b"\xff\xfe\x00", {}), (b"", {})),
                         [400] * 6)


@unittest.skipIf(serve is None, "needs the packages in .venv")
class TheVisitorsAddress(unittest.TestCase):
    def test_with_no_forwarder_an_address_a_visitor_writes_is_not_believed(self):
        web, *_ = served()
        with web:
            for one in ("9.9.9.1", "9.9.9.2"):
                web.read(user_agent="b", x_visitor_address=one, x_forwarded_for=one)
            now_left = left(web, **{"x-visitor-address": "9.9.9.3"})
        self.assertEqual(now_left, 1)

    def test_behind_the_forwarder_the_address_it_names_is_the_visitor(self):
        web, *_ = served(forwarder_key="k-made-up")
        with web:
            for one in ("9.9.9.1", "9.9.9.2"):
                web.read(user_agent="b", x_forwarder_key="k-made-up", x_visitor_address=one)
            got = [left(web, **{"x-forwarder-key": "k-made-up", "x-visitor-address": one, "x-forwarded-for": "7.7.7.7"})
                   for one in ("9.9.9.1", "9.9.9.2", "9.9.9.3")]
        self.assertEqual(got, [2, 2, 3])

    def test_another_browser_name_from_the_same_address_is_the_same_visitor(self):
        """The browser's name is whatever the caller sends, so counting by it gives three more for each new one."""
        web, *_ = served()
        with web:
            for name in ("one", "two", "three"):
                web.read(user_agent=name)
            now_left = left(web, **{"user-agent": "four"})
            code, _, answer = web.read(user_agent="five")
        self.assertEqual((now_left, code, answer[0]["outcome"]), (0, 429, "used"))

    def test_behind_the_forwarder_nobody_else_is_answered(self):
        web, store, first, second = served(forwarder_key="k-made-up")
        with web:
            none = web.read()
            wrong = web.read(x_forwarder_key="k-made-u")
            check = web.read(CHECK_PAGE, origin="", x_bot_token="", x_check_key="the-check-key")
            looks = [web.call("GET", headers={"origin": OURS, **more})[0] for more in ({}, {"x-forwarder-key": "guess"})]
            picture = web.call("POST", body=PNG, headers={"origin": OURS, "content-type": "image/png"})[0]
        for status, _, events in (none, wrong, check):
            self.assertEqual((status, events), (403, [{"outcome": "refused"}]))
        self.assertEqual((looks, picture, first.asked, second.asked, store.days), ([403, 403], 403, [], [], {}))

    def test_behind_the_forwarder_the_daily_check_still_gets_in(self):
        web, *_ = served(forwarder_key="k-made-up")
        with web:
            status, _, events = web.read(CHECK_PAGE, origin="", x_bot_token="", x_check_key="the-check-key",
                                         x_forwarder_key="k-made-up")
        self.assertEqual((status, events[-1]["outcome"]), (200, "read"))


@unittest.skipIf(serve is None, "needs the packages in .venv")
class Building(unittest.TestCase):
    def test_off_needs_nothing_and_says_so(self):
        for env in ({}, {"K_SERVICE": "doc-extract"}, {**ON, "LIVE_READING": "yes"}):
            with self.subTest(env=sorted(env)), Served(serve.create(env)) as web:
                status, headers, raw = web.call("GET", headers={"origin": OURS})
                read = web.read()
                other = web.call("GET", headers={"origin": OTHER})
                elsewhere = web.read(origin=OTHER)
                self.assertEqual((elsewhere[0], elsewhere[2]), (403, [{"outcome": "refused"}]))
                self.assertEqual((status, json.loads(raw)["state"], headers["access-control-allow-origin"]), (200, "off", OURS))
                self.assertEqual((read[0], read[2]), (503, [{"outcome": "off"}]))
                self.assertEqual(other[0], 403)

    def test_on_names_what_is_missing(self):
        for name in ("VISITOR_SECRET", "BOT_CHECK", "LIVE_FIRST_PROVIDER", "LIVE_SECOND_PROVIDER", "LIVE_FIRST_MODEL"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "TURNSTILE_SECRET" if name == "BOT_CHECK" else name):
                serve.build({**ON, name: ""})

    def test_the_two_readers_and_their_time(self):
        made = serve.build(ON)
        self.assertEqual([made.models[k].id for k in ("first", "second")],
                         ["claude-code:claude-sonnet-5-6", "claude-code:claude-haiku-5-5"])
        self.assertEqual([made.models[k].timeout for k in ("first", "second")], [30, 30])
        with self.assertRaisesRegex(ValueError, "different"):
            serve.build({**ON, "LIVE_SECOND_MODEL": "claude-sonnet-5-6"})

    def test_the_counts_are_kept_in_memory_or_a_file(self):
        self.assertIsInstance(serve.build(ON).limit.store, limits.MemoryStore)
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsInstance(serve.build({**ON, "LIVE_DB": f"{folder}/live.db"}).limit.store, limits.SqliteStore)

    def test_the_stand_in_bot_check_takes_one_word(self):
        passes = serve.build(ON).passes
        self.assertEqual([passes(token, "1.2.3.4") for token in ("local", "good", "", None)], [True, False, False, False])

    def test_on_cloud_run_the_counter_is_the_shared_one(self):
        for env in (CLOUD, {**CLOUD, "LIVE_DB": "/tmp/live.db"}):
            with priced(), mock.patch.object(serve.firestore, "send_over_https", Google()):
                self.assertIsInstance(serve.build(env).limit.store, serve.firestore.FirestoreStore)

    @unittest.skipIf(serve is None, "needs the packages in .venv")
    def test_cloud_run_does_not_start_without_the_shared_counter(self):
        for failure in ("silent", (404, "")):
            google = Google()
            google.fail["metadata"] = failure
            with priced(), mock.patch.object(serve.firestore, "send_over_https", google):
                with self.assertRaisesRegex(ValueError, "shared counter"):
                    serve.build(CLOUD)

    @unittest.skipIf(serve is None, "needs the packages in .venv")
    def test_cloud_run_takes_no_stand_in_for_the_bot_check(self):
        store = limits.MemoryStore()  # standing in for the shared one
        with priced():
            serve.build(CLOUD, store=store)
        passing = "1x0000000000000000000000000000000AA"  # Cloudflare's published test keys pass or fail every check
        for more in ({"BOT_CHECK": "local"}, {"TURNSTILE_SECRET": passing},
                     {"TURNSTILE_SECRET": "2x0000000000000000000000000000000AA"},
                     {"TURNSTILE_SECRET": "3x0000000000000000000000000000000AA"}):
            with self.subTest(more), priced(), self.assertRaisesRegex(ValueError, "Cloud Run"):
                serve.build({**CLOUD, **more}, store=store)

    def test_on_cloud_run_both_readers_are_ones_whose_cost_is_counted(self):
        others = ({"LIVE_FIRST_PROVIDER": "openai-compatible", "OPENAI_BASE_URL": "https://api.cloudflare.com/x"},
                  {"LIVE_FIRST_PROVIDER": "anthropic", "LIVE_FIRST_MODEL": "claude-haiku-5-5", "ANTHROPIC_API_KEY": "k"},
                  {"LIVE_SECOND_PROVIDER": "claude-code", "LIVE_SECOND_MODEL": "claude-haiku-5-5"})
        for more in others:
            with self.subTest(more), priced(), self.assertRaisesRegex(ValueError, "workers-ai"):
                serve.build({**CLOUD, **more}, store=limits.MemoryStore())

    def test_cloud_run_takes_a_priced_paid_model_as_the_second_reader(self):
        env = {**CLOUD, "LIVE_SECOND_PROVIDER": "anthropic", "LIVE_SECOND_MODEL": "claude-haiku-5-5", "ANTHROPIC_API_KEY": "k"}
        made = serve.build(env, store=limits.MemoryStore())
        self.assertEqual(made.models["second"].id, "anthropic:claude-haiku-5-5")
        with self.assertRaisesRegex(ValueError, "no price"):
            serve.build({**env, "LIVE_SECOND_MODEL": "claude-unpriced-9"}, store=limits.MemoryStore())

    def test_cloud_run_takes_claude_signed_in_with_no_key(self):
        env = {**CLOUD, "LIVE_SECOND_PROVIDER": "anthropic", "LIVE_SECOND_MODEL": "claude-haiku-5-5",
               "ANTHROPIC_FEDERATION_RULE_ID": "fdrl_1", "ANTHROPIC_ORGANIZATION_ID": "org"}
        made = serve.build(env, store=limits.MemoryStore())
        self.assertEqual((made.models["second"].id, made.models["second"].secret), ("anthropic:claude-haiku-5-5", None))

    def test_cloud_run_will_not_start_if_a_full_day_of_the_paid_reader_could_cost_too_much(self):
        env = {**CLOUD, "LIVE_SECOND_PROVIDER": "anthropic", "LIVE_SECOND_MODEL": "claude-haiku-5-5", "ANTHROPIC_API_KEY": "k"}
        real = serve.live.settings
        with mock.patch.object(serve.live, "settings", lambda given: {**real(given), "readings_per_day": 1000}):
            with self.assertRaisesRegex(ValueError, "a day"):
                serve.build(env, store=limits.MemoryStore())

    def test_the_secrets_are_the_ones_given_without_stray_spaces(self):
        store, real = limits.MemoryStore(), mock.Mock()
        env = {**CLOUD, "TURNSTILE_SECRET": " 0x4AAA-real\n", "VISITOR_SECRET": " s\n", "CHECK_KEY": "k\n"}
        with priced(), mock.patch.object(serve.live, "turnstile", return_value=real) as turnstile:
            made = serve.build(env, store=store)
        turnstile.assert_called_once_with("0x4AAA-real")
        self.assertIs(made.passes, real)
        self.assertEqual((made.limit.secret, made.check_key), (b"s", "k"))
        with priced(), self.assertRaisesRegex(ValueError, "Cloud Run"):
            serve.build({**CLOUD, "TURNSTILE_SECRET": " 1x0000000000000000000000000000000AA"}, store=store)
        for name in ("VISITOR_SECRET", "TURNSTILE_SECRET"):
            with self.subTest(name), priced(), self.assertRaisesRegex(ValueError, name):
                serve.build({**CLOUD, name: " \n"}, store=store)

    def test_only_an_origin_as_a_browser_sends_it_is_taken(self):
        for bad in ("*", "https://doc-extract.hariharanmohan.com/", "doc-extract.hariharanmohan.com", "https://*.example",
                    "https://A.example", "https://a.example:443", "http://a.example:80", ",", "https://a.example,*"):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, "PAGE_ORIGINS"):
                serve.build({"PAGE_ORIGINS": bad})
        good = serve.build({"PAGE_ORIGINS": "http://localhost:8000, https://a.example"})
        self.assertEqual(good.settings["origins"], ["http://localhost:8000", "https://a.example"])

    def test_the_app_is_given_the_forwarder_s_key(self):
        for env, key in (({}, ""), ({"FORWARDER_KEY": " k-made-up\n"}, "k-made-up")):
            with mock.patch.object(serve, "app") as app:
                serve.create(env)
            self.assertEqual(app.call_args.kwargs, {"forwarder_key": key})

    def test_cloud_run_answers_nobody_but_the_forwarder(self):
        for more in ({"FORWARDER_KEY": ""}, {"FORWARDER_KEY": " \n"}):
            with priced(), self.assertRaisesRegex(ValueError, "FORWARDER_KEY"):
                serve.build({**CLOUD, **more}, store=limits.MemoryStore())

    def test_it_listens_and_writes_no_address_down(self):
        for env, host, port in (({}, "127.0.0.1", 8000), ({"K_SERVICE": "x", "PORT": "8080"}, "0.0.0.0", 8080),
                                ({"HOST": "0.0.0.0", "PORT": "8080"}, "0.0.0.0", 8080),  # our container, anywhere
                                ({"HOST": " "}, "127.0.0.1", 8000)):
            with mock.patch.object(serve.uvicorn, "run") as run:
                serve.main(env)
            how = run.call_args.kwargs
            self.assertEqual((how["host"], how["port"]), (host, port))
            self.assertEqual((how["access_log"], how["proxy_headers"], how["server_header"]), (False, False, False))

    def test_the_framework_s_monitoring_is_switched_off(self):
        with mock.patch.dict("os.environ", {"FASTAPI_OTEL_AUTO_CONFIGURE": "true"}):
            api = serve.create({})
        self.assertEqual({k: api._telemetry[k] for k in ("tracing", "metrics", "logs", "operation_spans", "auto_configure")},
                         dict.fromkeys(("tracing", "metrics", "logs", "operation_spans", "auto_configure"), False))


if __name__ == "__main__":
    unittest.main()
