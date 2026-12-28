"""One live reading under Try a hard page, from the request to the answer (SPEC sections 7, 9 and 10): who may ask,
what it may cost, the two readers, what is flagged. It knows nothing of the web framework that calls it.

A call is let in from our own pages with a passed bot check, or with the daily check's key for its one fixed page. The
most a reading could cost is set aside before a model is asked, and the reading is finished and paid for even when the
visitor has gone.
"""
import hmac
import json
import logging
import math
import queue
import threading
import tomllib
from dataclasses import dataclass

from . import hard, limits, pages, reader
from .adapters import send as send_over_https
from .checks import SETTINGS
from .model import ModelGone, QuotaExceeded, Timeout

SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
LONGEST_TOKEN = 2048
CHECK_PAGE = {"page": "h-inv", "blur": 2, "smudge": "values.total"}  # the daily check reads this and nothing else
CODES = {"paused": 429, "used": 429, "busy": 429}


@dataclass(frozen=True)
class Caller:
    origin: str | None
    address: str
    token: str | None
    check_key: str | None


def settings(env):
    with open(SETTINGS, "rb") as handle:
        whole = tomllib.load(handle)
    out = whole["live"]
    out["usd_per_million"] = whole["report"]["usd_per_million"]  # one list of list prices, also the report's
    out["on"] = env.get("LIVE_READING") == "on"  # off unless switched on (SPEC section 9)
    if env.get("PAGE_ORIGINS"):
        out["origins"] = [one.strip() for one in env["PAGE_ORIGINS"].split(",") if one.strip()]
    return out


def _named(model):
    return model.id.split(":", 1)


def _neurons(model, used_in, used_out, settings):
    """Of the Cloudflare allowance. A reader that is not Workers AI uses none of it."""
    provider, name = _named(model)
    if provider != "workers-ai":
        return 0
    price = settings["neurons_per_million"].get(name)
    if not price:
        raise ValueError(f"no price for {name} in config/settings.toml")  # never guess a price
    return math.ceil((used_in * price["input"] + used_out * price["output"]) / 1_000_000)


def _paid(model):
    """Whether it is paid for in money. Workers AI is inside the free allowance, and this Mac's claude command is on
    the owner's plan."""
    return _named(model)[0] == "anthropic"


def most_usd(model, settings):
    """The most one reading could cost in US dollars with this reader, every retry at its largest."""
    if not _paid(model):
        return 0
    name = _named(model)[1]
    price = settings["usd_per_million"].get(name)
    if not price:
        raise ValueError(f"no price for {name} in config/settings.toml")  # never guess a price
    one = (settings["paid_input_tokens_most"] * price["input"] + settings["paid_max_output_tokens"] * price["output"]) / 1_000_000
    return (settings["retries"] + 1) * one


def most_neurons(first, second, settings):
    """Both readers and every retry, each at its largest."""
    return sum((settings["retries"] + 1) * _neurons(model, settings["input_tokens_most"], settings["max_output_tokens"], settings)
               for model in (first, second))


def _spent(calls, models, settings):
    """What the calls used. One that failed, or did not say what it used, counts at the most one call can cost; one
    that was never made counts nothing (SPEC section 9)."""
    total = 0
    for call in calls:
        model = models[call["reader"]]
        if _named(model)[0] != "workers-ai" or call["error"] in (ModelGone.__name__, QuotaExceeded.__name__):
            continue  # refused calls are not billed
        used = None if call["error"] else call["usage"]
        total += _neurons(model, used["inputTokens"] if used else settings["input_tokens_most"],
                          used["outputTokens"] if used else settings["max_output_tokens"], settings)
    return total


def turnstile(secret, send=send_over_https):
    """passes(token, address): Cloudflare's answer about one bot check. Anything but a plain yes is a no."""
    def passes(token, address):
        if not isinstance(token, str) or not 0 < len(token) <= LONGEST_TOKEN:
            return False
        body = json.dumps({"secret": secret, "response": token, "remoteip": address}).encode()
        try:
            status, raw = send(SITEVERIFY, {"content-type": "application/json"}, body, 10)
            found = json.loads(raw)
        except (Timeout, ValueError):
            return False
        return status == 200 and isinstance(found, dict) and found.get("success") is True

    return passes


class Service:
    def __init__(self, settings, limit, passes, first, second, check_key=""):
        short = lambda model: _named(model)[-1].rsplit("/", 1)[-1].lower()
        if short(first) == short(second):
            raise ValueError("the second reader must be a different model from the first")
        self.settings, self.limit, self.passes, self.check_key = settings, limit, passes, check_key
        self.models = {"first": first, "second": second}
        self.most = most_neurons(first, second, settings)
        limit.keep_for_check(self.most)

    def status(self, caller):
        if caller.origin not in self.settings["origins"]:
            return 403, {"outcome": "refused"}
        found = self.limit.status(caller.address, self.most)
        return 200, {**found, "state": found["state"] if self.settings["on"] else "off"}

    def _no(self, code, outcome, caller=None):
        more = {}
        if caller:
            found = self.limit.status(caller.address, self.most)
            more = {"left": found["left"], "resets_at": found["resets_at"]}
        return code, iter([{"outcome": outcome, **more}])

    def read(self, caller, request):
        """(HTTP status, events). The events are {"done": "first"}, {"done": "second"} as the readers finish, then one
        with "outcome": read, used, paused, busy, off, failed, bot or refused. After a reading, "counted" says whether it used
        up one of the visitor's readings."""
        by_key = caller.check_key is not None
        if by_key:
            if not self.check_key or not hmac.compare_digest(caller.check_key.encode(), self.check_key.encode()):
                return self._no(403, "refused")
        elif caller.origin not in self.settings["origins"]:
            return self._no(403, "refused")
        try:
            asked = hard.choice(request)
        except hard.Refused:
            return self._no(400, "refused")
        if by_key and asked != hard.choice(CHECK_PAGE):
            return self._no(403, "refused")
        if not self.settings["on"]:
            return self._no(503, "off")
        if not by_key and not self.passes(caller.token, caller.address):
            return self._no(403, "bot")
        try:
            hold = self.limit.take(None if by_key else caller.address, self.most, check=by_key)
        except limits.Stop as stop:
            return self._no(CODES[stop.why], stop.why, caller)

        told = queue.Queue()
        threading.Thread(target=self._reading, args=(caller, by_key, asked, hold, told), name="reading").start()

        def events():
            while True:
                event = told.get()
                yield event
                if "outcome" in event:
                    return

        return 200, events()

    def _pause(self, hold):
        """A counter that cannot be written must not lose the reading or the answer."""
        try:
            self.limit.pause(hold)
        except Exception:
            logging.exception("live reading: the day could not be marked as paused")

    def _reading(self, caller, by_key, asked, hold, told):
        """In its own thread, so that it is settled whether or not anyone is still listening."""
        sent, spent, give_back, outcome = False, 0, True, {"outcome": "failed"}
        try:
            picture = hard.picture(asked)
            prepared = pages.prepare(picture)
            self.limit.sent(hold)
            sent = True
            limits_for_reader = {"second_reading": "all", "max_output_tokens": self.settings["max_output_tokens"],
                                 "retries": self.settings["retries"],
                                 "retry_within_seconds": self.settings["retry_within_seconds"]}
            limits_for_reader.update({f"{name}_max_output_tokens": self.settings["paid_max_output_tokens"]
                                      for name, model in self.models.items() if _paid(model)})
            try:
                found = reader.read_document(prepared, hard.types(), self.models["first"], self.models["second"],
                                             limits_for_reader, told=lambda name: told.put({"done": name}))
            except (ModelGone, QuotaExceeded) as error:
                spent = _spent(error.calls, self.models, self.settings)
                if isinstance(error, QuotaExceeded):
                    self._pause(hold)
                outcome = {"outcome": "paused" if isinstance(error, QuotaExceeded) else "off"}
                logging.warning("live reading stopped: %s", type(error).__name__)
            else:
                spent = _spent(found["calls"], self.models, self.settings)
                if found["second_failed"] == ModelGone.__name__:  # a wrong or missing key would otherwise go unseen
                    logging.warning("live reading went on without the second reader: %s", ModelGone.__name__)
                if any(call["error"] == QuotaExceeded.__name__ for call in found["calls"]):  # the second reader's
                    self._pause(hold)
                    logging.warning("live reading stopped: %s", QuotaExceeded.__name__)
                if spent > self.most:
                    logging.warning("live reading used more than was set aside: %s Neurons of %s", spent, self.most)
                if found["problem"] != "unreadable":
                    outcome = {"outcome": "read", "result": hard.answer(asked["page"], picture, found, prepared,
                                                                     [model.id for model in self.models.values()])}
                    give_back = False
        except Exception:  # a fault of ours: not counted against the visitor
            logging.exception("live reading failed")
            spent, give_back, outcome = None if sent else 0, True, {"outcome": "failed"}
        finally:
            try:
                given_back = self.limit.settle(hold, spent, give_back=give_back)
                if not by_key:
                    found = self.limit.status(caller.address, self.most)
                    outcome.update(counted=not given_back, left=found["left"], resets_at=found["resets_at"])
            except Exception:
                logging.exception("live reading could not be settled")
            told.put(outcome)
