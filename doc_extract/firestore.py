"""The shared counter for live reading on Cloud Run: one small record a day in Google's Firestore, the store that
limits.Limits keeps its counts in (SPEC section 9). It speaks Firestore's REST API, so nothing more is installed, and
signs in as the machine's own service account.

A change is written only if the record has not moved since it was read. If another machine wrote first, it is read and
worked out again, so two machines can never both take the last of the budget. A call that fails for a moment is tried
again: each write leaves its own mark in the record, so one that landed without an answer is seen and not made twice.
"""
import json
import random
import secrets
import threading
import time
from copy import deepcopy

from . import limits
from .adapters import METADATA, send as send_over_https
from .model import Timeout

API = "https://firestore.googleapis.com/v1/"
MOVED = {"ABORTED", "ALREADY_EXISTS", "FAILED_PRECONDITION", "NOT_FOUND"}  # to a write: another got there first
PASSING = {"UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED", "HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504"}
TRIES = 5
SECONDS = 3  # for one call
WITHIN = 6  # no new try after this long: a reading has to end inside the page's own wait
FRESH = 5  # seconds a look is kept, so that a flood of asking is not a flood of reads
MARKS = 50  # of the latest writes kept in the record; far more than can land while one is being tried again


class StoreError(Exception):
    """Google said no, or nothing that can be used. It names Google's own status word, never what was sent."""


class FirestoreStore:
    def __init__(self, send=None, clock=time.monotonic, sleep=time.sleep):
        """send(url, headers, body, timeout), as in adapters. It asks which project this is and looks at the database,
        so that a machine with no way in fails at the start and not at the first visitor."""
        self.send, self.clock, self.sleep = send or send_over_https, clock, sleep
        project = self._metadata("project/project-id").decode("ascii", "replace").strip()
        self.database = f"projects/{project}/databases/(default)"
        self._held, self._until, self._seen = None, 0, None
        self._lock, self._looking = threading.Lock(), threading.Lock()  # one change, and one look, at a time
        self.read("start")  # no such record: all that matters is that the look is allowed

    def _metadata(self, path):
        status, raw = self.send(METADATA + path, {"metadata-flavor": "Google"}, None, SECONDS)
        if status != 200:
            raise StoreError(f"the metadata server said HTTP {status}")
        return raw

    def token(self):
        if self._held is None or self.clock() >= self._until:
            found = _read(self._metadata("instance/service-accounts/default/token"))
            try:
                self._held, self._until = found["access_token"], self.clock() + found["expires_in"] - 60
            except (KeyError, TypeError):
                raise StoreError("the metadata server gave no token") from None
        return self._held

    def _call(self, verb, asked):
        status, raw = self.send(f"{API}{self.database}/documents:{verb}",
                                {"authorization": f"Bearer {self.token()}", "content-type": "application/json"},
                                json.dumps(asked).encode(), SECONDS)
        said = _read(raw)
        if status == 200:
            return said
        first = said[0] if isinstance(said, list) and said else said
        try:
            word = str(first["error"]["status"])
        except (KeyError, TypeError):
            word = f"HTTP {status}"
        if word == "UNAUTHENTICATED":
            self._held = None  # fetched again at the next try
        raise StoreError(word)

    def _get(self, day):
        """(the record's name, the record, what must still be true when it is written back)."""
        name = f"{self.database}/documents/live_days/{day}"
        said = self._call("batchGet", {"documents": [name]})
        try:
            found = next(entry for entry in said if "found" in entry or "missing" in entry)
            if "missing" in found:
                return name, {}, {"exists": False}
            kept = found["found"]
            record = json.loads(kept["fields"]["record"]["stringValue"])
            unchanged = {"updateTime": kept["updateTime"]}
        except (StopIteration, KeyError, TypeError, ValueError):
            raise StoreError("the day's record could not be understood") from None
        if not isinstance(record, dict):
            raise StoreError("the day's record could not be understood")
        return name, record, unchanged

    def _another(self, attempt, until, error):
        """Whether to go again after this failure, having waited a little if so."""
        if attempt + 1 >= TRIES or self.clock() >= until:
            return False
        if not isinstance(error, Timeout) and str(error) not in PASSING | {"UNAUTHENTICATED"}:
            return False
        self.sleep(random.uniform(0, 0.05 * 2 ** attempt))
        return True

    def _keep(self, day, record):
        self._seen = (day, self.clock() + FRESH, {key: value for key, value in record.items() if key != "written"})

    def read(self, day):
        """The day's record, to look at: it may be a few seconds old when another machine has written since."""
        with self._looking:  # those who ask at the same moment share one look
            seen = self._seen
            if seen and seen[0] == day and self.clock() < seen[1]:
                return deepcopy(seen[2])
            until = self.clock() + WITHIN
            for attempt in range(TRIES):
                try:
                    record = self._get(day)[1]
                    break
                except (StoreError, Timeout) as error:
                    if not self._another(attempt, until, error):
                        raise
            self._keep(day, record)
            return deepcopy(self._seen[2])

    def update(self, day, change):
        """change(record) with the day's record; what it returns. Nothing is kept when it raises."""
        with self._lock:  # within one machine, one at a time: only another machine can get in between
            until, tried = self.clock() + WITHIN, {}  # mark of each write sent: what change() gave for it
            for attempt in range(TRIES):
                try:
                    name, record, unchanged = self._get(day)
                    marks = record.pop("written", [])
                    for mark in tried:
                        if mark in marks:  # it had landed
                            return tried[mark]
                    self._keep(day, record)
                    out = change(record)
                    mark = secrets.token_hex(8)
                    record["written"] = [*marks[1 - MARKS:], mark]
                    written = {"name": name, "fields": {"record": {"stringValue": json.dumps(record)}}}
                    tried[mark] = out
                    try:
                        self._call("commit", {"writes": [{"update": written, "currentDocument": unchanged}]})
                    except StoreError as error:
                        if str(error) not in MOVED:
                            raise
                        if attempt + 1 >= TRIES or self.clock() >= until:
                            raise limits.Stop("busy") from None
                        self.sleep(random.uniform(0, 0.05 * 2 ** attempt))
                        continue
                    self._keep(day, record)
                    return out
                except (StoreError, Timeout) as error:
                    if not self._another(attempt, until, error):
                        raise


def _read(raw):
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return None
