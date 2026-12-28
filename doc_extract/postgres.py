"""The shared counter for live reading in PostgreSQL, for a host other than Google: the same small record a day that
limits.Limits keeps in memory, in a file or in Firestore. It needs psycopg (requirements-postgres.txt), which nothing
else here does.

A change locks the day's row from the read to the write, so two machines can never both take the last of the budget.
"""
import contextlib
import json

SECONDS = 3  # to connect and for one statement; a wait for the row is a second shorter, so that it is told apart
# Set in each transaction, not as connection options, so that the options in the address are left as they are.
WAITS = f"set local statement_timeout = '{SECONDS}s'; set local lock_timeout = '{SECONDS - 1}s'"
TABLE = "create table if not exists live_days (day text primary key, record text not null)"
MAKING = 710_271_227  # one number for every machine: PostgreSQL fails two that make the same table at once


class PostgresStore:
    def __init__(self, url):
        """Makes the table if it is not there, so that a machine with no way in fails at the start."""
        import psycopg

        self._connect = lambda: psycopg.connect(url, connect_timeout=SECONDS)
        with self._open() as database:
            database.execute("select pg_advisory_xact_lock(%s)", (MAKING,))
            database.execute(TABLE)

    @contextlib.contextmanager
    def _open(self):
        """One transaction: kept at the end, dropped if anything raises."""
        with self._connect() as database:
            database.execute(WAITS)
            yield database

    def read(self, day):
        """The day's record, to look at."""
        with self._open() as database:
            found = database.execute("select record from live_days where day = %s", (day,)).fetchone()
            return json.loads(found[0]) if found else {}

    def update(self, day, change):
        """change(record) with the day's record; what it returns. Nothing is kept when it raises."""
        with self._open() as database:
            database.execute("insert into live_days values (%s, '{}') on conflict do nothing", (day,))
            found = database.execute("select record from live_days where day = %s for update", (day,)).fetchone()
            record = json.loads(found[0])
            out = change(record)
            database.execute("update live_days set record = %s where day = %s", (json.dumps(record), day))
        return out
