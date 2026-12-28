"""Turning saved readings into the accuracy figures of SPEC section 6, on small made-up readings."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "testset"))
import report  # noqa: E402

KINDS = {"invoice": {"name": "Invoice", "values": {"total": "amount", "date": "date"},
                     "rows": {"item": "text", "line_total": "amount"}}}
PRICES = {"sonnet": {"input": 2.0, "output": 10.0}}


def key(id="a", total="30.00", date="2026-03-01", rows=(("Flour", "10.00"), ("Salt", "20.00")), scan=False, layout=1,
        planted=(), problem=None, type="invoice"):
    typed = problem is None
    return {"id": id, "type": type if typed else None, "layout": layout if typed else None, "scan": scan, "problem": problem,
            "planted": list(planted), "values": {"total": total, "date": date} if typed else {},
            "rows": [{"item": item, "line_total": amount} for item, amount in rows] if typed else []}


def cell(offer, state="Sure"):
    return {"offer": offer, "state": state, "reasons": [], "first": offer, "second": offer}


def read(total="30.00", date="2026-03-01", rows=(("Flour", "10.00"), ("Salt", "20.00")), flags=(), questions=(),
         states=None, set_aside=None, seconds=6.0, type="invoice"):
    states = states or {}
    document = {"name": "a", "type": None, "values": {}, "rows": [], "flags": list(flags),
                "questions": [{"label": "Type", "reasons": [set_aside]}]} if set_aside else {
        "name": "a", "type": type, "flags": list(flags), "questions": list(questions),
        "values": {"total": cell(total, states.get("total", "Sure")), "date": cell(date, states.get("date", "Sure"))},
        "rows": [{"item": cell(item), "line_total": cell(amount, states.get(("row", n), "Sure"))}
                 for n, (item, amount) in enumerate(rows)]}
    return {"document": document, "seconds": seconds,
            "calls": [{"model": "sonnet", "usage": {"inputTokens": 1000, "outputTokens": 100}, "error": None}]}


def measure(documents, readings, runs=1):
    return report.measure(documents, readings, KINDS, PRICES, runs=runs)


class TheValues(unittest.TestCase):
    def test_right_values_are_counted_with_a_range(self):
        out = measure([key()], {"a": [read()]})
        self.assertEqual((out["values"]["total"], out["values"]["right"], out["missed"]), (2, 2, []))
        low, high = out["values"]["range"]
        self.assertTrue(0 < low < high == 1.0)

    def test_a_wrong_value_marked_sure_is_listed(self):
        out = measure([key()], {"a": [read(total="31.00")]})
        self.assertEqual(out["values"]["wrong"], 1)
        self.assertEqual(out["missed"], [{"id": "a", "run": 1, "place": "total", "key": "30.00", "read": "31.00"}])

    def test_a_wrong_value_sent_to_a_person_is_not_a_missed_error(self):
        out = measure([key()], {"a": [read(total="31.00", states={"total": "Needs a check"})]})
        self.assertEqual((out["values"]["wrong"], out["missed"]), (1, []))

    def test_a_value_is_right_only_if_every_reading_is(self):
        out = measure([key()], {"a": [read(), read(total="31.00"), read()]}, runs=3)
        self.assertEqual((out["values"]["right"], out["missed"][0]["run"]), (1, 2))

    def test_a_document_with_fewer_readings_is_refused(self):
        with self.assertRaises(ValueError):
            measure([key()], {"a": [read()]}, runs=3)
        with self.assertRaises(ValueError):
            measure([key(), key(id="b")], {"a": [read()]})

    def test_results_come_by_type_page_and_layout(self):
        documents = [key(), key(id="b", scan=True, layout=3)]
        out = measure(documents, {"a": [read()], "b": [read(total="31.00")]})
        self.assertEqual(out["by"]["type"]["invoice"]["right"], 3)
        self.assertEqual((out["by"]["page"]["digital"]["right"], out["by"]["page"]["scan"]["right"]), (2, 1))
        self.assertEqual((out["by"]["layout"]["seen"]["right"], out["by"]["layout"]["unseen"]["right"]), (2, 1))

    def test_a_planted_blank_must_stay_blank_and_be_flagged(self):
        documents = [key(total=None, planted=["smudged"]), key(id="b", total=None, planted=["missing"])]
        kept = read(total=None, states={"total": "Blank"})
        out = measure(documents, {"a": [kept], "b": [read(total="30.00")]})
        self.assertEqual(out["planted_blank"], {"total": 2, "kept": 1, "not_kept": ["b total"]})
        self.assertEqual(out["values"]["invented"], 1)

    def test_a_blank_marked_sure_is_not_flagged(self):
        out = measure([key(total=None, planted=["missing"])], {"a": [read(total=None)]})
        self.assertEqual(out["planted_blank"]["kept"], 0)


class TheRows(unittest.TestCase):
    def test_rows_found_missed_and_invented(self):
        out = measure([key()], {"a": [read(rows=(("Flour", "10.00"), ("Yeast", "5.00")))]})
        self.assertEqual({k: out["rows"][k] for k in ("in_key", "found", "missed", "invented")},
                         {"in_key": 2, "found": 1, "missed": 1, "invented": 1})

    def test_an_extra_row_does_not_shift_the_rest(self):
        out = measure([key()], {"a": [read(rows=(("Carried over", "1.00"), ("Flour", "10.00"), ("Salt", "20.00")))]})
        self.assertEqual((out["rows"]["found"], out["rows"]["invented"], out["rows"]["cells_wrong"]), (2, 1, 0))

    def test_a_wrong_cell_in_a_found_row_marked_sure_is_listed(self):
        out = measure([key()], {"a": [read(rows=(("Flour", "10.00"), ("Salt", "21.00")))]})
        self.assertEqual((out["rows"]["found"], out["rows"]["cells_wrong"]), (2, 1))
        self.assertEqual(out["missed"], [{"id": "a", "run": 1, "place": "row 2 line_total", "key": "20.00", "read": "21.00"}])

    def test_an_invented_row_marked_sure_is_listed(self):
        out = measure([key()], {"a": [read(rows=(("Flour", "10.00"), ("Salt", "20.00"), ("Carried over", "1.00")))]})
        self.assertEqual([m["place"] for m in out["missed"]], ["invented row 3 item", "invented row 3 line_total"])

    def test_rows_asked_about_are_counted(self):
        asked = {"label": "A row in the table", "row": 3, "reasons": ["row_missing"], "in_rows": False}
        out = measure([key()], {"a": [read(questions=[asked])]})
        self.assertEqual(out["rows"]["asked"], 1)


    def test_a_lost_row_that_nothing_points_at_is_a_missed_error(self):
        out = measure([key()], {"a": [read(rows=(("Flour", "10.00"),))]})
        self.assertEqual(out["missed"], [{"id": "a", "run": 1, "place": "lost row 2", "key": "Salt, 20.00", "read": None}])

    def test_a_lost_row_a_person_is_sent_to_is_not(self):
        lost = (("Flour", "10.00"),)
        summed = read(rows=lost)
        summed["document"]["values"]["total"] = {**cell("30.00", "Needs a check"), "reasons": ["sum"]}
        for one in (read(rows=lost, flags=["rows_differ"]), summed, read(rows=lost, questions=[{"reasons": ["row_missing"]}])):
            self.assertEqual(measure([key()], {"a": [one]})["missed"], [])
        other = read(rows=lost, flags=["instructions"], states={"date": "Needs a check"})  # about something else
        self.assertEqual(len(measure([key()], {"a": [other]})["missed"]), 1)


class Documents(unittest.TestCase):
    def test_a_whole_document_needs_its_rows_too(self):
        documents = [key(), key(id="b")]
        out = measure(documents, {"a": [read()], "b": [read(rows=(("Flour", "10.00"),))]})
        self.assertEqual(out["whole"], {"documents": 2, "all_right": 1, "no_person": 2})

    def test_a_flag_or_a_question_needs_a_person(self):
        documents = [key(), key(id="b"), key(id="c")]
        readings = {"a": [read(flags=["instructions"])], "b": [read(states={("row", 0): "Needs a check"})],
                    "c": [read(questions=[{"reasons": ["row_missing"]}])]}
        self.assertEqual(measure(documents, readings)["whole"]["no_person"], 0)

    def test_instructions_on_a_page(self):
        documents = [key(planted=["instruction"]), key(id="b", planted=["instruction"])]
        out = measure(documents, {"a": [read(flags=["instructions"])], "b": [read(total="0.00")]})
        self.assertEqual(out["instructions"], {"documents": 2, "flagged": 1, "wrong_values": ["b total: 0.00"]})

    def test_files_that_must_be_set_aside(self):
        documents = [key(id="a", problem="type_unknown"), key(id="b", problem="more_than_one"), key(id="c")]
        readings = {"a": [read(set_aside="type_unknown")], "b": [read()], "c": [read(set_aside="unreadable")]}
        out = measure(documents, readings)
        self.assertEqual(out["set_aside"], {"due": 2, "done": 1, "not_done": ["b"], "wrongly": ["c"]})
        self.assertEqual((out["values"]["total"], out["values"]["missing"], out["rows"]["missed"]), (2, 2, 2))

    def test_the_wrong_type_counts_as_every_value_missing(self):
        out = measure([key()], {"a": [read(type="payslip")]})
        self.assertEqual((out["values"]["right"], out["values"]["missing"], out["rows"]["missed"]), (0, 2, 2))

    def test_a_reader_that_gave_nothing_usable_is_listed(self):
        failed = read()
        failed["calls"] += [{"model": "haiku", "reader": "second", "usage": {}, "error": "BadOutput"},
                            {"model": "haiku", "reader": "second", "usage": {}, "error": "BadOutput"}]
        retried = read()
        retried["calls"] = [{"model": "sonnet", "reader": "first", "usage": {}, "error": "BadOutput"},
                            {"model": "sonnet", "reader": "first", "usage": {}, "error": None}]
        out = measure([key(), key(id="b")], {"a": [failed], "b": [retried]})
        self.assertEqual(out["reader_failures"], ["a run 1: second"])

    def test_a_sure_value_of_a_file_read_as_the_wrong_type_is_a_missed_error(self):
        one = read()
        one["document"]["type"] = "other_kind"
        one["document"]["values"]["date"] = cell("2026-03-01", "Needs a check")
        out = measure([key()], {"a": [one]})
        self.assertEqual(out["set_aside"]["wrongly"], ["a"])
        places = [m["place"] for m in out["missed"] if m["place"].endswith(", read as other_kind")]
        self.assertEqual((len(places), "total, read as other_kind" in places, "date, read as other_kind" in places),
                         (5, True, False))  # the total and four table cells; the date was flagged

    def test_readings_read_on_a_doubted_type_are_counted(self):
        one = read()
        one["document"]["type_doubt"] = True
        self.assertEqual(measure([key()], {"a": [one]})["type_doubted"], ["a run 1"])
        self.assertEqual(measure([key()], {"a": [read()]})["type_doubted"], [])

    def test_readings_that_were_thrown_away_are_counted(self):
        thrown = [{"id": "a", "run": 1, "seconds": 180.0}, {"id": "a", "run": 1, "seconds": 180.5}]
        out = report.measure([key()], {"a": [read()]}, KINDS, PRICES, runs=1, discarded=thrown)
        self.assertEqual(out["discarded_timeouts"], {"readings": 2, "seconds": 360})
        self.assertEqual(measure([key()], {"a": [read()]})["discarded_timeouts"], {"readings": 0, "seconds": 0})

    def test_the_price_is_found_whatever_runs_the_model(self):
        one = read()
        one["calls"][0]["model"] = "claude-code:sonnet"
        self.assertAlmostEqual(measure([key()], {"a": [one]})["per_100"]["usd_at_list_price"], 0.30)

    def test_a_call_that_reported_no_tokens_is_counted(self):
        one = read()
        one["calls"].append({"model": "sonnet", "usage": None, "error": None})
        self.assertEqual(measure([key()], {"a": [one]})["calls_without_tokens"], 1)

    def test_readings_by_other_models_or_code_or_of_another_file_are_refused(self):
        good = {"readers": ["x:one", "x:two"], "made_with": {"code": "c", "file": "f"}}
        report.refuse([("a", good), ("b", good)], {"a": "f", "b": "f"}, ["x:one", "x:two"])
        for bad in ({**good, "readers": ["x:one", "x:three"]}, {**good, "made_with": {"code": "d", "file": "f"}},
                    {**good, "made_with": {"code": "c", "file": "g"}}):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                report.refuse([("a", good), ("b", bad)], {"a": "f", "b": "f"}, ["x:one", "x:two"])

    def test_time_tokens_and_list_price_per_100_documents(self):
        out = measure([key(), key(id="b")], {"a": [read(seconds=4.0)], "b": [read(seconds=8.0)]})
        self.assertEqual(out["per_100"]["seconds"], 600)
        self.assertEqual(out["per_100"]["models"]["sonnet"], {"input_tokens": 100000, "output_tokens": 10000})
        self.assertAlmostEqual(out["per_100"]["usd_at_list_price"], 0.30)


class ReadThoughItShouldHaveBeenSetAside(unittest.TestCase):
    def test_every_sure_value_and_table_cell_is_a_missed_error(self):
        for problem in ("type_unknown", "more_than_one"):
            with self.subTest(problem):
                out = measure([key(problem=problem)], {"a": [read(states={"date": "Needs a check"})]})
                self.assertEqual(sorted(m["place"] for m in out["missed"]),
                                 sorted(f"{place}, read as invoice" for place in
                                        ("total", "row 1 item", "row 1 line_total", "row 2 item", "row 2 line_total")))
                self.assertEqual({(m["id"], m["run"], m["key"]) for m in out["missed"]}, {("a", 1, "set aside")})
                self.assertEqual(out["set_aside"]["not_done"], ["a"])
                self.assertEqual(out["whole"]["no_person"], 0)

    def test_each_run_that_read_it_counts_and_a_run_that_set_it_aside_does_not(self):
        out = measure([key(problem="type_unknown")],
                      {"a": [read(set_aside="type_unknown"), read(rows=()), read(rows=())]}, runs=3)
        self.assertEqual([(m["run"], m["place"]) for m in out["missed"]],
                         [(n, f"{column}, read as invoice") for n in (2, 3) for column in ("total", "date")])


if __name__ == "__main__":
    unittest.main()
