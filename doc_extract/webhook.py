"""The webhook outlet (SPEC section 3, item 8): one file's results, posted to a client's own system.

The message and its signature follow the Standard Webhooks spec (github.com/standard-webhooks/standard-webhooks),
so a receiver can check it with that project's libraries. Off unless WEBHOOK_URL is set; the signing secret comes
from WEBHOOK_SECRET. Both stay in the environment, because an address can hold a token. Nothing here names either
of them in an error's words.

    python -m doc_extract.webhook results.json     # the JSON download of one file
"""
import base64
import binascii
import hashlib
import hmac
import http.client
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request

from . import adapters

TYPE = "loan_file.results"
_HERE = ("localhost", "127.0.0.1", "::1")  # plain http is allowed only to this machine


def _settings():
    with open(adapters.SETTINGS, "rb") as file:
        return tomllib.load(file)["webhook"]


def _key(secret):
    try:
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True) if secret.startswith("whsec_") else b""
    except (binascii.Error, ValueError):
        key = b""
    if not 24 <= len(key) <= 64:
        raise ValueError("WEBHOOK_SECRET must be whsec_ followed by 24 to 64 random bytes in base64")
    return key


def sign(secret, message_id, stamp, body):
    content = f"{message_id}.{stamp}.".encode() + body
    return "v1," + base64.b64encode(hmac.new(_key(secret), content, hashlib.sha256).digest()).decode()


def _address(url):
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port  # refuses a port that is not a number
        fine = (all("!" <= character <= "~" for character in url) and parts.hostname and parts.username is None
                and parts.password is None and (parts.scheme == "https" or parts.scheme == "http" and parts.hostname in _HERE))
    except ValueError:  # the library's own words would quote the address
        fine = False
    if not fine:
        raise ValueError("WEBHOOK_URL must be an https address with no user name in it (http only for this machine)")
    return url


def _message(results):
    try:
        data = json.loads(results)
        made, _ = data["made"], (data["file"], data["documents"])
        if not isinstance(made, str):
            raise TypeError
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("this is not the JSON download of a file") from None
    return json.dumps({"type": TYPE, "timestamp": made, "data": data}, ensure_ascii=False,
                      separators=(",", ":")).encode()


class _Stay(urllib.request.HTTPRedirectHandler):
    """No redirect is followed, or even read: it would carry the results to wherever it points."""

    def http_error_302(self, *args):
        return None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def post(url, headers, body, timeout):
    """The status of one POST, or None with no answer. The reply's body is not read: the status alone decides."""
    handlers = [_Stay()]
    if urllib.parse.urlsplit(url).scheme == "http":  # this machine only: a proxy would carry it away unprotected
        handlers.append(urllib.request.ProxyHandler({}))
    try:
        request = urllib.request.Request(url, data=body, headers={"user-agent": "doc-extract", **headers}, method="POST")
        try:
            with urllib.request.build_opener(*handlers).open(request, timeout=timeout) as reply:
                return reply.status
        except urllib.error.HTTPError as error:
            error.close()
            return error.code
    except (OSError, http.client.HTTPException):
        return None
    except ValueError:  # the library's own words would quote the address
        raise ValueError("WEBHOOK_URL could not be used: check the address") from None


def hand_over(results, env=None, send=post, sleep=time.sleep, clock=time.time):
    """(state, status, tries). state: "off", "delivered", "gone" (the receiver asks for no more) or "failed"."""
    env = os.environ if env is None else env
    url = env.get("WEBHOOK_URL", "").strip()
    if not url:
        return "off", None, 0
    url, secret = _address(url), env.get("WEBHOOK_SECRET", "").strip()
    _key(secret)
    body, settings = _message(results), _settings()
    message_id = "msg_" + hashlib.sha256(body).hexdigest()[:32]  # the same results, the same id
    waits = [0, *settings["waits_seconds"]]
    for tries, wait in enumerate(waits, 1):
        if wait:
            sleep(wait)
        stamp = int(clock())
        headers = {"content-type": "application/json", "webhook-id": message_id, "webhook-timestamp": str(stamp),
                   "webhook-signature": sign(secret, message_id, stamp, body)}
        status = send(url, headers, body, settings["timeout_seconds"])
        if status is not None and 200 <= status < 300:
            return "delivered", status, tries
        if status == 410:
            return "gone", status, tries
    return "failed", status, len(waits)


def main(args):
    if len(args) != 1:
        print("use: python -m doc_extract.webhook <results.json>", file=sys.stderr)
        return 2
    try:
        with open(args[0], "rb") as file:
            state, status, tries = hand_over(file.read())
    except OSError:
        print(f"cannot read {args[0]}", file=sys.stderr)
        return 2
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    if state == "off":
        print("off: set WEBHOOK_URL and WEBHOOK_SECRET to send")
        return 2
    print(f"{state}: {'no answer' if status is None else f'answer {status}'} after {tries} {'try' if tries == 1 else 'tries'}")
    return 0 if state == "delivered" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
