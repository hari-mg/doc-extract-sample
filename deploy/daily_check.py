"""The daily check (SPEC sections 9, 11 and 12): does the public address show our page, and is the one fixed page still
read live? It prints one line, and exits 1 when something is wrong, so that GitHub emails the owner. Standard library
only.

  CHECK_KEY   the server's CHECK_KEY (an Actions secret). Sent with the reading only, and never printed
  DEMO_URL    the address to check. No default: the key goes wherever this says

A day that is paused fails: it can mean the Claude credit ran out, and running it again must not turn green. Only
another check under way passes without a reading. What the readers make of each value is not checked here; the accuracy
report measures that.
The check key skips the bot check, so a wrong robot-check secret or site key would not be seen here.
--fail-on-purpose fails at once, to show that the email arrives.
"""
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

CHECK_PAGE = {"page": "h-inv", "blur": 2, "smudge": "values.total"}  # as in live.py: the key reads no other
LOOK_SECONDS = 60  # the server may be starting from nothing
READ_SECONDS = 120  # the server gives a reading 60
MOST = 1_000_000  # bytes of an answer
THIS_MACHINE = ("127.0.0.1", "localhost", "::1")
OUR_PAGE = "<title>Document extraction that flags its doubts</title>"  # web/index.html, and no other page
FILLED_AT_DEPLOY = ("live-server", "live-bot-check")  # left empty, live reading shows as off
WRONG = {"failed": "the reading failed", "off": "live reading is off",
         "paused": "the fixed page was not read, as the day is paused: the Claude credit may have run out, the day's "
                   "allowance may be used up, or the check already ran today",
         "refused": "the server refused the check (is CHECK_KEY the server's own?)",
         "elsewhere": "the forwarder takes this check to be in a country that is not served"}


class Broken(Exception):
    """What is wrong, in one line."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *asked):  # following one could take the check key to another address
        return None


OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay).open


def address(env):
    given = env.get("DEMO_URL", "").strip()
    if not given:
        raise Broken("DEMO_URL is not set")
    try:
        parts = urllib.parse.urlsplit(given)
        parts.port  # raises on a port that is not a number
        ours = parts.scheme == "https" or parts.scheme == "http" and parts.hostname in THIS_MACHINE
        plain = parts.path in ("", "/") and not (parts.query or parts.fragment or "@" in parts.netloc)
    except ValueError:
        ours = plain = False
    if not (ours and plain and parts.hostname):
        raise Broken("DEMO_URL must be https://name with no path (http only for this machine)")
    return f"{parts.scheme}://{parts.netloc.lower()}"


def ask(url, seconds, headers, body=None):
    """(HTTP status, the answer)."""
    # our own name: a shared address's firewall may turn away the library's
    request = urllib.request.Request(url, data=body, headers={"user-agent": "doc-extract-daily-check", **headers})
    try:
        try:
            reply = OPEN(request, timeout=seconds)
        except urllib.error.HTTPError as error:
            reply = error  # a refusal is an answer too
        with reply:
            return reply.status, reply.read(MOST)
    except (OSError, http.client.HTTPException) as error:
        raise Broken(f"the address could not be reached ({type(getattr(error, 'reason', error)).__name__})") from None


def said_in(raw):
    """The last line of an answer as a dict; empty when it is not one."""
    try:
        said = json.loads(raw.strip().split(b"\n")[-1])
    except (ValueError, RecursionError):
        said = None
    return said if isinstance(said, dict) else {}


def our_page(base):
    status, raw = ask(base + "/", LOOK_SECONDS, {})
    if status != 200:
        raise Broken(f"the page did not answer (HTTP {status})")
    text = raw.decode("utf-8", "replace")
    if OUR_PAGE not in text:
        raise Broken("what answers at the address is not our page")
    filled = {}
    for name in FILLED_AT_DEPLOY:
        found = re.search(f'<meta name="{name}" content="([^"]*)">', text)
        filled[name] = found.group(1) if found else ""
        if not filled[name].strip():
            raise Broken(f"the page's {name} line is not filled in, so visitors see live reading as off")
    if filled["live-server"] != base:  # the page calls this address for live reading
        raise Broken("the page's live-server line points somewhere else, so visitors cannot read live")


def look(base):
    """"paused" or "busy" here may only be the visitors' share of the day: the check's own reading decides."""
    status, raw = ask(base + "/live", LOOK_SECONDS, {"origin": base})
    state = said_in(raw).get("state")
    if status == 200 and state in ("ready", "used", "busy", "paused"):
        return
    if status == 200 and state in ("off", "elsewhere"):
        raise Broken(WRONG[state])
    raise Broken(f"the status could not be told (HTTP {status})")


def read(base, key):
    """What to say when all is well, or Broken."""
    status, raw = ask(base + "/live", READ_SECONDS, {"content-type": "application/json", "x-check-key": key},
                      json.dumps(CHECK_PAGE).encode())
    said = said_in(raw)
    outcome, result = said.get("outcome"), said.get("result")
    if outcome == "busy" and status == 429:
        return "the status answers; the fixed page was not read, as another check is under way"
    if outcome == "read" and status == 200 and isinstance(result, dict):
        if result.get("problem") in ("type_unknown", "more_than_one"):
            raise Broken(f"the readers could not name the fixed page ({result['problem']})")
        if "total" in result:
            if result.get("second_failed"):
                raise Broken("the second reader did not answer (slow, or its sign-in or credit)")
            return "the fixed page was read by both readers"
    if isinstance(outcome, str) and outcome in WRONG:
        raise Broken(f"{WRONG[outcome]} (HTTP {status})")
    raise Broken(f"the reading gave no outcome we know (HTTP {status})")


def main(env=os.environ, argv=None):
    try:
        if "--fail-on-purpose" in (sys.argv[1:] if argv is None else argv):
            raise Broken("failed on purpose, to show that the email arrives")
        base, key = address(env), env.get("CHECK_KEY", "").strip()
        if not key:
            raise Broken("CHECK_KEY is not set")
        if not (key.isascii() and key.isprintable()):  # the library's own complaint would show the key
            raise Broken("CHECK_KEY holds a character that cannot be sent")
        our_page(base)
        look(base)
        print(f"Daily check OK: {read(base, key)}.")
        return 0
    except Broken as wrong:
        print(f"Daily check FAILED: {wrong}.", file=sys.stderr)
    except Exception as error:  # the kind only: a message could hold what was sent
        print(f"Daily check FAILED: the check itself broke ({type(error).__name__}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
