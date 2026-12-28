"""The day's counts in PostgreSQL, for a host other than Google (SPEC section 9). The tests that need a database run
against the one TEST_DATABASE_URL names, and empty its live_days table: give them a throwaway.

docker run --rm -d --name pg-test -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:54329:5432 postgres:17-alpine
TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres .venv/bin/python -B -m unittest discover -s tests -p "test_postgres.py"
"""
import importlib.util
import os
import threading
import time
import unittest

from samples import ROOT  # noqa: F401  (puts the repo on the path)

from doc_extract import limits, serve

URL = os.environ.get("TEST_DATABASE_URL", "")
DRIVER = importlib.util.find_spec("psycopg") is not None
DAY = "2026-12-27"


@unittest.skipUnless(DRIVER and URL, "needs psycopg and TEST_DATABASE_URL")
class TheStore(unittest.TestCase):
    def setUp(self):
        import psycopg

        from doc_extract import postgres
        self.postgres = postgres
        self.store = postgres.PostgresStore(URL)
        with psycopg.connect(URL) as database:
            database.execute("delete from live_days")

    def test_servers_starting_together_on_a_new_database_all_start(self):
        import psycopg

        for _ in range(3):
            with psycopg.connect(URL) as database:
                database.execute("drop table if exists live_days")
            start, failed = threading.Barrier(15), []

            def one():
                start.wait()
                try:
                    self.postgres.PostgresStore(URL)
                except Exception as error:
                    failed.append(type(error).__name__)

            threads = [threading.Thread(target=one) for _ in range(15)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(failed, [])

    def test_the_address_s_own_options_are_kept_and_a_wait_is_bounded(self):
        import psycopg

        url = URL + ("&" if "?" in URL else "?") + "options=-capplication_name%3Dkept"
        seen = []

        def look(record):
            with psycopg.connect(URL) as other:
                seen.extend(other.execute("select application_name from pg_stat_activity "
                                          "where state = 'idle in transaction'").fetchall())

        self.postgres.PostgresStore(url).update(DAY, look)
        self.assertIn(("kept",), seen)
        holder = psycopg.connect(URL)
        try:
            holder.execute("select record from live_days where day = %s for update", (DAY,))
            began = time.monotonic()
            with self.assertRaises(psycopg.errors.LockNotAvailable):
                self.store.update(DAY, lambda record: None)
            self.assertLess(time.monotonic() - began, 6)
        finally:
            holder.close()

    def test_a_day_nobody_wrote_is_empty(self):
        self.assertEqual(self.store.read(DAY), {})

    def test_a_change_is_kept_and_its_answer_returned(self):
        def change(record):
            record["used"] = 5
            return "answer"

        self.assertEqual(self.store.update(DAY, change), "answer")
        self.assertEqual(self.postgres.PostgresStore(URL).read(DAY), {"used": 5})

    def test_a_change_that_raises_keeps_nothing(self):
        self.store.update(DAY, lambda record: record.update(used=1))

        def refuse(record):
            record["used"] = 99
            raise limits.Stop("paused")

        with self.assertRaises(limits.Stop):
            self.store.update(DAY, refuse)
        self.assertEqual(self.store.read(DAY), {"used": 1})

    def test_changes_made_at_the_same_moment_are_all_kept(self):
        """Twenty at once, each slow between its look and its write, on the day's first writing and after it."""
        def count(record):
            found = record.get("count", 0)
            time.sleep(0.02)
            record["count"] = found + 1

        for turn in (1, 2):
            start = threading.Barrier(20)

            def one():
                store = self.postgres.PostgresStore(URL)
                start.wait()
                store.update(DAY, count)

            threads = [threading.Thread(target=one) for _ in range(20)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(self.store.read(DAY), {"count": 20 * turn})

    def test_two_machines_cannot_both_take_the_last_of_the_budget(self):
        settings = {"visitor_per_day": 3, "readings_per_day": 75, "neurons_per_day": 100, "check_neurons": 0,
                    "release_after_seconds": 120}
        start, got = threading.Barrier(2), []

        def one(address):
            machine = limits.Limits(self.postgres.PostgresStore(URL), settings, "made-up")
            start.wait()
            try:
                machine.take(address, 60)
                got.append("taken")
            except limits.Stop as stop:
                got.append(stop.why)

        threads = [threading.Thread(target=one, args=(address,)) for address in ("first", "second")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(got), ["busy", "taken"])


@unittest.skipUnless(DRIVER, "needs psycopg")
class TheServerAsksForIt(unittest.TestCase):
    ENV = {"LIVE_READING": "on", "BOT_CHECK": "local", "PAGE_ORIGINS": "http://127.0.0.1:8001",
           "VISITOR_SECRET": "made-up", "LIVE_FIRST_PROVIDER": "openai-compatible", "LIVE_FIRST_MODEL": "one",
           "LIVE_SECOND_PROVIDER": "openai-compatible", "LIVE_SECOND_MODEL": "two",
           "OPENAI_BASE_URL": "http://127.0.0.1:9/v1"}

    def test_a_database_that_cannot_be_reached_stops_the_start_and_no_password_is_told(self):
        for url in ("postgresql://someone:made-up-password@127.0.0.1:1/none", "made-up-password is not an address"):
            with self.subTest(url[:10]):
                with self.assertRaises(ValueError) as failed:
                    serve.build({**self.ENV, "LIVE_DATABASE_URL": url})
                self.assertIn("LIVE_DATABASE_URL", str(failed.exception))
                self.assertNotIn("made-up-password", str(failed.exception))
                self.assertIsNone(failed.exception.__cause__)
                self.assertTrue(failed.exception.__suppress_context__)

    @unittest.skipUnless(URL, "needs TEST_DATABASE_URL")
    def test_the_server_counts_there(self):
        from doc_extract import postgres
        self.assertIsInstance(serve.build({**self.ENV, "LIVE_DATABASE_URL": URL}).limit.store, postgres.PostgresStore)


if __name__ == "__main__":
    unittest.main()
