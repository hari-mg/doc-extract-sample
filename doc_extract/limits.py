"""The limits of live reading (SPEC section 9). Before a reading, the most it could cost is set aside and the visitor's
count taken, in one step; afterwards the figure is corrected to what was used. So a timeout, or two readings at once on
the last of the budget, can never spend more than the budget.

The counts of one day are one small record, kept by a store whose update is all or nothing: memory for tests, a file on
this machine, Firestore in the demo (firestore.py). The visitor is a keyed hash that changes daily; the address
itself is never kept.
"""
import contextlib
import hashlib
import hmac
import ipaddress
import json
import secrets
import sqlite3
import threading
from copy import deepcopy
from datetime import datetime, timedelta, timezone


class Stop(Exception):
    """why is "used" (the visitor's own readings), "paused" (the day's limit for everyone) or "busy" (only the readings
    under way are in the way)."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


class Gone(Exception):
    """The hold was released as a crash's leftover, so nothing may be spent on it."""


class MemoryStore:
    def __init__(self):
        self.days, self._lock = {}, threading.Lock()

    def read(self, day):
        """A copy of the day's record, to look at."""
        with self._lock:
            return deepcopy(self.days.get(day, {}))

    def update(self, day, change):
        """change(record) with the day's record; what it returns. Nothing is kept when it raises."""
        with self._lock:
            record = deepcopy(self.days.get(day, {}))
            out = change(record)
            self.days[day] = record
            return out


class SqliteStore:
    def __init__(self, path):
        self.path = str(path)
        with self._open() as database:
            database.execute("create table if not exists days (day text primary key, record text not null)")

    @contextlib.contextmanager
    def _open(self):
        database = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            yield database
        finally:
            database.close()

    def read(self, day):
        with self._open() as database:
            found = database.execute("select record from days where day = ?", (day,)).fetchone()
            return json.loads(found[0]) if found else {}

    def update(self, day, change):
        with self._open() as database:
            database.execute("begin immediate")  # one writer at a time, from the read to the write
            try:
                found = database.execute("select record from days where day = ?", (day,)).fetchone()
                record = json.loads(found[0]) if found else {}
                out = change(record)
                database.execute("insert or replace into days values (?, ?)", (day, json.dumps(record)))
            except BaseException:
                database.execute("rollback")
                raise
            database.execute("commit")
            return out


def _line(address):
    """What one visitor's line is known by. A device with IPv6 changes addresses inside its /64 by itself, so that
    block is one visitor; anything else is the address itself. A home may hold up to 256 such blocks (/56)."""
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return address
    if found.version == 4:
        return address
    if found.ipv4_mapped:
        return str(found.ipv4_mapped)
    return str(ipaddress.ip_network((int(found) >> 64 << 64, 64)).network_address)


def _wider(address):
    """The /48 an IPv6 address sits in, else None. A business is given one (RIPE-690): 65,536 of the /64 blocks
    counted as visitors, so without a count of its own one holder could use the whole day."""
    line = _line(address)
    try:
        if ipaddress.ip_address(line).version == 4:
            return None
    except ValueError:
        return None
    return str(ipaddress.ip_network(f"{line}/48", strict=False))


def _now():
    return datetime.now(timezone.utc)


class Limits:
    def __init__(self, store, settings, secret, clock=_now):
        if not secret:
            raise ValueError("the secret that hides visitors' addresses is not set")
        self.store, self.settings, self.secret, self.clock = store, settings, secret.encode(), clock

    def _visitor(self, day, address):
        """By address alone: a browser's name is whatever the caller sends, so it would hand out new counts."""
        return hmac.new(self.secret, f"{day}\n{_line(address)}".encode(), hashlib.sha256).hexdigest()

    def _block(self, day, address):
        """The hidden name of the address's wider block, or None."""
        wider = _wider(address)
        return hmac.new(self.secret, f"{day}\n{wider}".encode(), hashlib.sha256).hexdigest() if wider else None

    def _day(self):
        now = self.clock()
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return now, now.date().isoformat(), midnight.strftime("%Y-%m-%dT%H:%M:%SZ")

    def keep_for_check(self, neurons):
        """The check's part is at least one full reading's set-aside, or it could never run (SPEC section 9)."""
        self.settings = {**self.settings, "check_neurons": max(self.settings["check_neurons"], neurons)}

    def status(self, address, most=0):
        """What a visitor can be told. It writes nothing: it is asked with no bot check, and writes are counted."""
        now, day, resets = self._day()
        record = self.store.read(day)
        self._release(record, now)  # on the copy only
        visitors = record.get("visitors", {})
        left = max(0, self.settings["visitor_per_day"] - visitors.get(self._visitor(day, address), 0))
        block = self._block(day, address)
        full = block is not None and visitors.get(block, 0) >= self.settings["block_per_day"]
        over = self._over(record, now, "demo", most, self.settings["neurons_per_day"] - self.settings["check_neurons"])
        if record.get("paused") or record.get("readings", 0) >= self.settings["readings_per_day"] or over == "paused":
            state = "paused"
        else:
            state = "used" if not left else "paused" if full else over or "ready"
        return {"state": state, "left": left, "resets_at": resets}

    def take(self, address, most, check=False):
        """A hold on `most` of the day's budget, or Stop. check: the daily check, which has its own part of the budget
        and no visitor's count."""
        now, day, _ = self._day()
        who = None if check else self._visitor(day, address)
        block = None if check else self._block(day, address)

        def change(record):
            self._release(record, now)
            holds, used = record.setdefault("holds", {}), record.setdefault("used", {"demo": 0, "check": 0})
            visitors = record.setdefault("visitors", {})
            part = "check" if check else "demo"
            kept = self.settings["check_neurons"]
            room = kept if check else self.settings["neurons_per_day"] - kept
            if record.get("paused"):
                raise Stop("paused")
            if who and visitors.get(who, 0) >= self.settings["visitor_per_day"]:
                raise Stop("used")
            if block and visitors.get(block, 0) >= self.settings["block_per_day"]:
                raise Stop("paused")
            if who and record.get("readings", 0) >= self.settings["readings_per_day"]:
                raise Stop("paused")
            over = self._over(record, now, part, most, room)
            if over:
                raise Stop(over)
            used[part] += most
            if who:
                visitors[who] = visitors.get(who, 0) + 1
                record["readings"] = record.get("readings", 0) + 1
            if block:
                visitors[block] = visitors.get(block, 0) + 1
            number = secrets.token_hex(8)
            holds[number] = {"most": most, "part": part, "who": who, "block": block, "at": now.timestamp(), "sent": False}
            return day, number

        return self.store.update(day, change)

    def sent(self, hold):
        """A call is on its way: from now the amount is owed and is never released."""
        day, number = hold

        def change(record):
            if number not in record.get("holds", {}):
                raise Gone()
            record["holds"][number]["sent"] = True

        self.store.update(day, change)

    def settle(self, hold, spent, give_back=False):
        """spent: what the reading used, or None when that is not known, and the high figure then stays. give_back: the
        reading failed on our side, so it should not count against the visitor. Returns whether it was given back: one
        that was sent is given back only a few times a day, and always stays in the day's count of readings."""
        day, number = hold

        def change(record):
            held = record.get("holds", {}).pop(number, None)
            if held is None:
                return True  # already released, and given back with it
            if spent is not None:
                record["used"][held["part"]] += spent - held["most"]
            if not give_back:
                return False
            who = held["who"]
            if not held["sent"]:
                self._give_back(record, who, held.get("block"))
            elif who:
                returned = record.setdefault("returned", {})
                if returned.get(who, 0) >= self.settings["visitor_per_day"]:
                    return False
                returned[who] = returned.get(who, 0) + 1
                record["visitors"][who] -= 1
                if held.get("block"):
                    record["visitors"][held["block"]] -= 1
            return True

        return self.store.update(day, change)

    def pause(self, hold):
        """The provider says the allowance is gone: nothing more on the day the reading was taken."""
        self.store.update(hold[0], lambda record: record.update(paused=True))

    def _over(self, record, now, part, most, room):
        """None when `most` fits in the part's room; "busy" when it would but for readings still under way; else
        "paused". A hold older than the release time is not a reading under way: none lasts that long."""
        used = record.get("used", {}).get(part, 0)
        if used + most <= room:
            return None
        under_way = sum(held["most"] for held in record.get("holds", {}).values()
                        if held["part"] == part and now.timestamp() - held["at"] <= self.settings["release_after_seconds"])
        return "busy" if used - under_way + most <= room else "paused"

    @staticmethod
    def _give_back(record, who, block=None):
        if block:
            record["visitors"][block] -= 1
        if who:
            record["visitors"][who] -= 1
            record["readings"] -= 1

    def _release(self, record, now):
        """What a crash left behind, where no call was ever sent."""
        holds = record.get("holds", {})
        for number, held in list(holds.items()):
            if not held["sent"] and now.timestamp() - held["at"] > self.settings["release_after_seconds"]:
                del holds[number]
                record["used"][held["part"]] -= held["most"]
                self._give_back(record, held["who"], held.get("block"))
