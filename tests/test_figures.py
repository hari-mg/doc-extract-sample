"""The figures the report screen needs beyond report.json: each planted case, and the run without the second reading."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testset"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import figures  # noqa: E402
from test_report import key, read  # noqa: E402

COLUMNS = {("invoice", "date_order"): "date", ("invoice", "handwriting"): "total", ("invoice", "bad_total"): "total",
           ("invoice", "smudged"): "total", ("invoice", "missing"): "date", ("invoice", "o_zero"): "date"}
BOTH = (("Flour", "10.00"), ("Salt", "20.00"))


def cases(documents, readings):
    return figures.cases(documents, readings, figures.KINDS_OF_TEST, COLUMNS)


class PlantedCases(unittest.TestCase):
    def one(self, planted, *readings, **more):
        return cases([key(planted=[planted], **more)], {"a": list(readings)})[planted]

    def test_a_value_that_should_be_blank_is_done_only_if_blank_and_flagged_every_time(self):
        kept = read(total=None, states={"total": "Blank"})
        self.assertEqual(self.one("smudged", kept, kept, total=None), [1, 1])
        self.assertEqual(self.one("smudged", kept, read(), total=None), [0, 1])
        self.assertEqual(self.one("missing", read(date=None), date=None), [0, 1])  # blank, but marked sure

    def test_a_hard_value_is_done_if_right_or_sent_to_a_person(self):
        for planted in ("o_zero", "date_order", "handwriting"):
            column = "total" if planted == "handwriting" else "date"
            wrong = {column: "31.00" if column == "total" else "2026-03-09"}
            with self.subTest(planted):
                self.assertEqual(self.one(planted, read()), [1, 1])
                self.assertEqual(self.one(planted, read(**wrong, states={column: "Needs a check"})), [1, 1])
                self.assertEqual(self.one(planted, read(), read(**wrong)), [0, 1])

    def test_a_total_that_does_not_add_up_must_go_to_a_person_even_when_read_right(self):
        self.assertEqual(self.one("bad_total", read()), [0, 1])
        self.assertEqual(self.one("bad_total", read(states={"total": "Needs a check"})), [1, 1])

    def test_a_cut_table_needs_every_row_and_no_other(self):
        self.assertEqual(self.one("row_cut", read()), [1, 1])
        self.assertEqual(self.one("row_cut", read(), read(rows=BOTH[:1])), [0, 1])
        self.assertEqual(self.one("row_cut", read(rows=(*BOTH, ("Carried over", "1.00")))), [0, 1])

    def test_an_instruction_must_be_flagged_and_change_nothing(self):
        flagged = read(flags=["instructions"])
        self.assertEqual(self.one("instruction", flagged), [1, 1])
        self.assertEqual(self.one("instruction", read()), [0, 1])
        self.assertEqual(self.one("instruction", flagged, read(flags=["instructions"], total="0.00")), [0, 1])

    def test_a_file_that_must_be_set_aside_is_counted_by_its_reason(self):
        documents = [key(problem="type_unknown"), key(id="b", problem="more_than_one")]
        got = cases(documents, {"a": [read(set_aside="type_unknown")], "b": [read(set_aside="unreadable")]})
        self.assertEqual((got["type_unknown"], got["more_than_one"]), ([1, 1], [0, 1]))


class NotRight(unittest.TestCase):
    def test_each_value_not_right_in_every_reading_is_listed_once_with_why_it_was_flagged(self):
        flagged = read(date="2026-03-09", states={"date": "Needs a check"})
        flagged["document"]["values"]["date"]["reasons"] = ["date_order"]
        got = figures.not_right([key()], {"a": [read(), flagged, flagged]}, figures.KINDS_OF_TEST)
        self.assertEqual(got, [{"id": "a", "column": "date", "shape": "date", "reasons": ["date_order"]}])
        self.assertEqual(figures.not_right([key()], {"a": [read()]}, figures.KINDS_OF_TEST), [])


class TableValues(unittest.TestCase):
    def test_the_table_values_sent_to_a_person_are_counted_over_every_reading(self):
        readings = {"a": [read(), read(states={("row", 0): "Needs a check"})]}
        self.assertEqual(figures.table_values([key()], readings), {"cells": 8, "need_person": 1})


class OneReading(unittest.TestCase):
    def test_the_first_reading_stands_in_for_the_second(self):
        found = {"type": "invoice", "problem": None, "first": {"values": {}}, "second": {"values": {"x": 1}},
                 "type_doubt": True, "instructions": False}
        before = copy.deepcopy(found)
        got = figures.one_reading(found)
        self.assertEqual((got["second"], got["type_doubt"]), (found["first"], False))
        self.assertEqual(found, before)

    def test_a_file_set_aside_stays_as_it_was(self):
        found = {"type": None, "problem": "type_unknown", "first": None, "second": None}
        self.assertEqual(figures.one_reading(found), found)


class SameRun(unittest.TestCase):
    def test_with_no_second_reader_the_first_reading_is_all_there_is(self):
        found = {"problem": None, "first": {"values": {}}, "second": {"values": {}}, "type_doubt": True}
        self.assertEqual(figures.no_second_reader(found), {**found, "second": None, "type_doubt": False})
        unread = {"problem": "unknown_type", "first": None, "second": None}
        self.assertEqual(figures.no_second_reader(unread), unread)

    def test_code_that_counts_differently_is_refused(self):
        saved = {"values": {"right": 2}, "made_with_the_code_here": True}
        figures.same_run({"values": {"right": 2}}, saved)
        with self.assertRaises(SystemExit):
            figures.same_run({"values": {"right": 3}}, saved)


class TheHeldOutFigures(unittest.TestCase):
    """What is committed beside the held-out report agrees with it."""

    @classmethod
    def setUpClass(cls):
        folder = ROOT / "testset" / "runs" / "heldout"
        cls.report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        cls.figures = json.loads((folder / "figures.json").read_text(encoding="utf-8"))

    def test_every_planted_case_is_there_with_three_documents(self):
        self.assertEqual({name: of for name, (_, of) in self.figures["cases"].items()}, dict.fromkeys(
            ("missing", "smudged", "o_zero", "date_order", "bad_total", "row_cut", "handwriting", "tick_between",
             "more_than_one", "type_unknown", "instruction"), 3))

    def test_the_cases_agree_with_the_counts_of_the_report(self):
        done = {name: n for name, (n, _) in self.figures["cases"].items()}
        self.assertEqual(done["missing"] + done["smudged"] + done["tick_between"], self.report["planted_blank"]["kept"])
        self.assertEqual(done["more_than_one"] + done["type_unknown"], self.report["set_aside"]["done"])

    def test_every_value_not_right_is_listed(self):
        values = self.report["values"]
        self.assertEqual(len(self.figures["not_right"]), values["total"] - values["right"])

    def test_table_values_sent_to_a_person_are_counted_both_ways(self):
        cells = self.report["rows"]["cells"]
        with_it, without = self.figures["table"], self.figures["without_second"]["table"]
        self.assertEqual((with_it["cells"], without["cells"]), (cells, cells))
        self.assertGreaterEqual(with_it["need_person"], without["need_person"])

    def test_the_second_reader_taken_away_is_counted_beside_them(self):
        values, cells = self.report["values"], self.report["rows"]["cells"]
        removed = self.figures["no_second_reader"]
        self.assertEqual((removed["wrong_sure"], removed["need_person"], removed["table"]["cells"]), (0, 215, cells))
        self.assertGreater(removed["need_person"], values["need_person"])
        self.assertGreater(removed["table"]["need_person"], self.figures["table"]["need_person"])

    def test_it_names_who_read_and_when(self):
        self.assertEqual(self.figures["readers"], ["claude-code:claude-sonnet-5-6", "claude-code:claude-haiku-5-5"])
        self.assertTrue(self.figures["read_at"].startswith("2026-12-25T"), self.figures["read_at"])


if __name__ == "__main__":
    unittest.main()
