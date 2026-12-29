"""The published figures can be counted again from the saved readings, by anyone who has the code. One date rule was
changed after the published run, so that run is counted with the rule of its day (testset/date_rule.py)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testset"))
import date_rule  # noqa: E402
from doc_extract import dates  # noqa: E402

DAY, MONTH = dates.DAY_FIRST, dates.MONTH_FIRST


class TheTwoRules(unittest.TestCase):
    CASES = (  # clues, orders any date points to, the client's order: today's answer, the answer on the day of the run
        ((), (), None, None, None),
        ((), (), DAY, DAY, DAY),
        ((), (MONTH,), DAY, DAY, DAY),
        ((DAY,), (DAY,), None, DAY, DAY),
        ((DAY,), (DAY,), MONTH, DAY, DAY),
        ((DAY,), (), MONTH, DAY, DAY),  # two dates that only make sense one way round
        ((DAY,), (DAY, MONTH), None, None, DAY),  # the change: a date that only fits the other order stops one winning
        ((DAY,), (DAY, MONTH), MONTH, None, DAY),
        ((DAY, MONTH), (DAY, MONTH), DAY, None, None),
    )

    def test_they_differ_only_where_a_date_fits_the_other_order_alone(self):
        for clues, pointed, client, today, then in self.CASES:
            with self.subTest(clues=clues, pointed=pointed, client=client):
                self.assertEqual(dates.winning(set(clues), set(pointed), client), today)
                self.assertEqual(date_rule.of_the_run(set(clues), set(pointed), client), then)


class WhichRuleIsUsed(unittest.TestCase):
    def test_the_published_readings_are_counted_with_the_rule_of_their_day_and_it_is_put_back(self):
        today = dates.winning
        with date_rule.as_run({date_rule.RUN}):
            self.assertIs(dates.winning, date_rule.of_the_run)
        self.assertIs(dates.winning, today)
        with self.assertRaises(ZeroDivisionError):
            with date_rule.as_run({date_rule.RUN}):
                1 / 0
        self.assertIs(dates.winning, today)

    def test_other_readings_and_a_mix_are_counted_with_todays_rule(self):
        today = dates.winning
        for codes in ({"another"}, {date_rule.RUN, "another"}, set()):
            with date_rule.as_run(codes):
                self.assertIs(dates.winning, today)

    def test_the_mark_is_the_one_the_published_readings_carry(self):
        for name, marked in (("heldout", True), ("dev", True), ("heldout-demo", False)):
            saved = [json.loads(path.read_text(encoding="utf-8")) for path in
                     (ROOT / "testset" / "runs" / name).glob("[dh][0-9][0-9][0-9]-*.json")]
            self.assertTrue(saved)
            self.assertEqual({one["made_with"]["code"] == date_rule.RUN for one in saved}, {marked}, name)


@unittest.skipUnless(find_spec("pypdfium2") and find_spec("PIL"), "needs pypdfium2 and Pillow")
class CountedAgain(unittest.TestCase):
    """As a visitor would: each count in a copy of its own, so nothing here is written over, all at the same time."""
    RUNS = {"heldout": ("heldout",), "dev": ("dev",), "heldout-demo": ("heldout", "--demo")}
    TODAY = ("report.py", "heldout", "--todays-rule")

    @classmethod
    def setUpClass(cls):
        held = tempfile.TemporaryDirectory()
        cls.addClassCleanup(held.cleanup)
        cls.copies = Path(held.name)
        counts = [(script, *more) for script in ("report.py", "figures.py") for more in cls.RUNS.values()] + [cls.TODAY]
        with ThreadPoolExecutor(len(counts)) as pool:
            cls.done = dict(zip(counts, pool.map(cls.count, counts)))

    @classmethod
    def count(cls, command):
        copy = cls.copies / "_".join(command)
        for name in ("doc_extract", "config", "testset"):
            shutil.copytree(ROOT / name, copy / name, ignore=shutil.ignore_patterns("__pycache__"))
        return copy, subprocess.run([sys.executable, "-B", f"testset/{command[0]}", *command[1:]], cwd=copy,
                                    capture_output=True, text=True, timeout=600)

    def saved(self, command, name, file):
        copy, done = self.done[command]
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        return (copy / "testset" / "runs" / name / file).read_bytes(), (ROOT / "testset" / "runs" / name / file).read_bytes()

    def test_every_saved_run_gives_its_published_report(self):
        for name, more in self.RUNS.items():
            with self.subTest(name):
                got, published = map(json.loads, self.saved(("report.py", *more), name, "report.json"))
                del got["made_with_the_code_here"], published["made_with_the_code_here"]  # so on the day of the run only
                self.assertEqual(got, published)

    def test_every_saved_run_gives_its_published_figures(self):
        for name, more in self.RUNS.items():
            with self.subTest(name):
                self.assertEqual(*self.saved(("figures.py", *more), name, "figures.json"))

    def test_todays_rule_can_be_counted_too_and_writes_nothing(self):
        self.assertEqual(*self.saved(self.TODAY, "heldout", "report.json"))
        values = json.loads(self.done[self.TODAY][1].stdout)["values"]
        self.assertEqual((values["right"], values["total"]), (493, 495))


if __name__ == "__main__":
    unittest.main()
