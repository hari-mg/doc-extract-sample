"""The webhook outlet (SPEC section 3, item 8): one file's results, posted to a client's own system, signed as the
Standard Webhooks spec says (github.com/standard-webhooks/standard-webhooks). Off unless an address is set.

What the code must offer, in doc_extract/webhook.py:
  sign(secret, message_id, stamp, body) -> "v1,..."
  hand_over(results, env, send=, sleep=, clock=) -> (state, status, tries), state "off", "delivered", "gone" or "failed"
  send(url, headers, body, timeout) -> the status, or None with no answer
  python -m doc_extract.webhook <results.json>
results = the bytes of the JSON download.
"""
import base64
import hashlib
import hmac
import importlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from samples import ROOT
from test_export import MADE, TYPES, bakery

webhook = importlib.import_module("doc_extract.webhook")
export = importlib.import_module("doc_extract.export")

SECRET = "whsec_" + base64.b64encode(b"a made-up secret for these tests").decode()
URL = "https://receiver.example/hook"
RESULTS = export.json(bakery(), TYPES, MADE)


def signed(headers, body, secret=SECRET):
    """What a receiver works out for itself."""
    content = f"{headers['webhook-id']}.{headers['webhook-timestamp']}.".encode() + body
    key = base64.b64decode(secret.removeprefix("whsec_"))
    return "v1," + base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()


class Receiver:
    """Stands for the network: gives the next answer of its list and keeps what was sent."""

    def __init__(self, *answers):
        self.answers, self.got, self.waits = list(answers) or [200], [], []

    def send(self, url, headers, body, timeout):
        self.got.append((url, headers, body, timeout))
        return self.answers.pop(0)

    def hand_over(self, results=RESULTS, **env):
        ticks = iter(range(1_800_000_000, 1_800_000_100, 7))
        return webhook.hand_over(results, {"WEBHOOK_URL": URL, "WEBHOOK_SECRET": SECRET, **env}, send=self.send,
                                 sleep=self.waits.append, clock=lambda: next(ticks))


class Signing(unittest.TestCase):
    def test_the_signature_matches_the_standards_own_test_value(self):
        # Published test value, not a key of ours: libraries/python/tests/test_webhooks.py in the standard's repository.
        self.assertEqual(webhook.sign("whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw", "msg_p5jXN8AQM9LWM0D4loKWxJek",
                                      1614265330, b'{"test": 2432232314}'),
                         "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE=")


class HandOver(unittest.TestCase):
    def test_off_unless_an_address_is_set(self):
        receiver = Receiver()
        for env in ({}, {"WEBHOOK_URL": "  "}, {"WEBHOOK_SECRET": SECRET}):
            with self.subTest(env=sorted(env)):
                self.assertEqual(webhook.hand_over(RESULTS, env, send=receiver.send), ("off", None, 0))
        self.assertEqual(receiver.got, [])

    def test_what_is_sent_is_the_download_with_a_kind_and_a_time(self):
        receiver = Receiver()
        self.assertEqual(receiver.hand_over(), ("delivered", 200, 1))
        [(url, headers, body, timeout)] = receiver.got
        self.assertEqual(url, URL)
        self.assertEqual(json.loads(body), {"type": "loan_file.results", "timestamp": MADE, "data": json.loads(RESULTS)})
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(headers["webhook-timestamp"], "1800000000")
        self.assertEqual(headers["webhook-signature"], signed(headers, body))
        self.assertRegex(headers["webhook-id"], r"^msg_[0-9a-f]{32}$")
        self.assertTrue(15 <= timeout <= 30)

    def test_the_same_results_carry_the_same_id(self):
        """So that a receiver can drop a file it already has."""
        receiver = Receiver(200, 200, 200)
        receiver.hand_over()
        receiver.hand_over()
        receiver.hand_over(export.json(bakery(), TYPES, "2026-12-24T10:00:00Z"))
        first, again, later = [headers["webhook-id"] for _, headers, _, _ in receiver.got]
        self.assertEqual(first, again)
        self.assertNotEqual(first, later)

    def test_tried_again_after_a_failure_with_a_fresh_stamp_and_signature(self):
        receiver = Receiver(500, None, 204)
        self.assertEqual(receiver.hand_over(), ("delivered", 204, 3))
        self.assertEqual(receiver.waits, [5, 30])
        headers = [h for _, h, _, _ in receiver.got]
        self.assertEqual(len({h["webhook-id"] for h in headers}), 1)
        self.assertEqual(len({h["webhook-timestamp"] for h in headers}), 3)
        for (_, h, body, _) in receiver.got:
            self.assertEqual(h["webhook-signature"], signed(h, body))

    def test_gives_up_after_the_last_try(self):
        self.assertEqual(Receiver(503, 429, 400).hand_over(), ("failed", 400, 3))
        silent = Receiver(None, None, None)
        self.assertEqual(silent.hand_over(), ("failed", None, 3))

    def test_a_receiver_that_says_gone_is_not_tried_again(self):
        receiver = Receiver(410, 200)
        self.assertEqual(receiver.hand_over(), ("gone", 410, 1))
        self.assertEqual(receiver.waits, [])

    def test_a_secret_that_cannot_sign_is_refused_without_showing_it(self):
        short, long = base64.b64encode(b"x" * 23).decode(), base64.b64encode(b"x" * 65).decode()
        mistyped = SECRET[:12] + "!" + SECRET[12:]  # the right length once the stray character is dropped
        for secret in ("", "hunter2hunter2", "whsec_not base64!", "whsec_" + short, "whsec_" + long, mistyped):
            with self.subTest(length=len(secret)):
                receiver = Receiver()
                with self.assertRaises(ValueError) as raised:
                    receiver.hand_over(WEBHOOK_SECRET=secret)
                self.assertIn("WEBHOOK_SECRET", str(raised.exception))
                if secret:
                    self.assertNotIn(secret.removeprefix("whsec_"), str(raised.exception))
                self.assertEqual(receiver.got, [])

    def test_only_a_secure_address_or_this_machine(self):
        """Results hold pay and bank values. The address may hold a token, so no message repeats it."""
        for url in ("http://receiver.example/t0ken", "ftp://receiver.example/t0ken", "receiver.example/t0ken",
                    "https://me:t0ken@receiver.example/", "https://t0ken@receiver.example/", "https:///t0ken", "http://localhost.receiver.example/t0ken",
                    "https://receiver.example:t0ken/", "https://receiver.example/t0 ken"):
            with self.subTest(url=url):
                receiver = Receiver()
                with self.assertRaises(ValueError) as raised:
                    receiver.hand_over(WEBHOOK_URL=url)
                self.assertNotIn("t0", str(raised.exception))
                self.assertEqual(receiver.got, [])
        for url in ("http://127.0.0.1:8000/hook", "http://localhost/hook", "http://[::1]:9/hook", "https://a.example/x?k=1"):
            with self.subTest(url=url):
                self.assertEqual(Receiver().hand_over(WEBHOOK_URL=url)[0], "delivered")

    def test_only_a_results_file_is_sent(self):
        for results in (b"", b"not json", b"[1]", b'{"file": "x"}', b'{"file":"x","made":1,"documents":[]}'):
            with self.subTest(results=results):
                receiver = Receiver()
                with self.assertRaises(ValueError):
                    receiver.hand_over(results)
                self.assertEqual(receiver.got, [])


class Sending(unittest.TestCase):
    def test_an_address_the_library_cannot_use_is_not_repeated(self):
        try:
            state = webhook.hand_over(RESULTS, {"WEBHOOK_URL": "https://t0ken..example/hook", "WEBHOOK_SECRET": SECRET},
                                      sleep=lambda s: None)
        except ValueError as error:
            self.assertNotIn("t0ken", str(error))
        else:
            self.assertEqual(state[0], "failed")


class StandIn(BaseHTTPRequestHandler):
    """A client's system, on this machine."""

    def do_POST(self):
        body = self.rfile.read(int(self.headers["content-length"]))
        self.server.got.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        self.send_response({"/moved": 302, "/badly-moved": 302, "/gone": 410}.get(self.path, 200))
        if self.path in ("/moved", "/badly-moved"):
            self.send_header("location", "/elsewhere" if self.path == "/moved" else "http://[bad")
        if self.path == "/broken-reply":  # accepted, then a reply body nobody can read
            self.send_header("transfer-encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"zz\r\n")
            return
        self.send_header("content-length", "0")
        self.end_headers()

    do_GET = do_POST

    def log_message(self, *args):
        pass


class OverTheWire(unittest.TestCase):
    def listen(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
        server.got = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, f"http://127.0.0.1:{server.server_port}"

    def setUp(self):
        self.server, self.at = self.listen()

    def over(self, path):
        return webhook.hand_over(RESULTS, {"WEBHOOK_URL": self.at + path, "WEBHOOK_SECRET": SECRET}, sleep=lambda s: None)

    def command(self, *args, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("WEBHOOK_") and "proxy" not in k.lower()}
        ran = subprocess.run([sys.executable, "-B", "-m", "doc_extract.webhook", *args], cwd=ROOT,
                             env={**clean, **env}, capture_output=True, text=True, timeout=60)
        self.assertNotIn(SECRET.removeprefix("whsec_"), ran.stdout + ran.stderr)
        self.assertNotIn("Traceback", ran.stderr)
        return ran.returncode, (ran.stdout + ran.stderr).strip()

    def test_the_command_sends_a_downloaded_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.json"
            path.write_bytes(RESULTS)
            code, said = self.command(str(path), WEBHOOK_URL=f"{self.at}/hook", WEBHOOK_SECRET=SECRET)
            self.assertEqual((code, said), (0, "delivered: answer 200 after 1 try"))
            [(_, headers, body)] = self.server.got
            self.assertEqual(headers["webhook-signature"], signed(headers, body))
            self.assertEqual(json.loads(body)["data"], json.loads(RESULTS))

            self.assertEqual(self.command(str(path)), (2, "off: set WEBHOOK_URL and WEBHOOK_SECRET to send"))
            code, said = self.command(str(path), WEBHOOK_URL=f"{self.at}/hook")
            self.assertEqual(code, 2)
            self.assertIn("WEBHOOK_SECRET", said)
            code, said = self.command(str(Path(folder) / "none.json"), WEBHOOK_URL=f"{self.at}/hook", WEBHOOK_SECRET=SECRET)
            self.assertEqual(code, 2)
            self.assertEqual(self.command(WEBHOOK_URL=f"{self.at}/hook")[0], 2)
            self.assertEqual(len(self.server.got), 1)
            said = self.command(str(path), WEBHOOK_URL=f"{self.at}/gone", WEBHOOK_SECRET=SECRET)
            self.assertEqual(said, (1, "gone: answer 410 after 1 try"))  # a script must see that it did not arrive

    def test_results_for_this_machine_do_not_go_through_a_proxy(self):
        """Plain http is allowed because it stays here. A proxy would carry it away unprotected."""
        proxy, at = self.listen()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.json"
            path.write_bytes(RESULTS)
            code, _ = self.command(str(path), WEBHOOK_URL=f"{self.at}/hook", WEBHOOK_SECRET=SECRET,
                                   http_proxy=at, HTTP_PROXY=at)
        self.assertEqual((code, len(proxy.got), len(self.server.got)), (0, 0, 1))

    def test_an_accepted_delivery_stays_accepted_whatever_the_reply_holds(self):
        self.assertEqual(self.over("/broken-reply"), ("delivered", 200, 1))

    def test_a_redirect_is_not_followed(self):
        """It would carry the results to wherever it points."""
        for path in ("/moved", "/badly-moved"):
            with self.subTest(path=path):
                self.assertEqual(self.over(path), ("failed", 302, 3))
        self.assertEqual({path for path, _, _ in self.server.got}, {"/moved", "/badly-moved"})


if __name__ == "__main__":
    unittest.main()
