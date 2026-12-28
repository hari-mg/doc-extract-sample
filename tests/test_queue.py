"""The review queue of one loan file: what each entry asks, what it shows and what Accept saves."""
import importlib
import json
import unittest

from samples import ROOT

WORDS = json.loads((ROOT / "config" / "words.json").read_text(encoding="utf-8"))


def cell(first, state="Sure", second=..., reasons=(), **more):
    second = first if second is ... else second
    return {"state": state, "reasons": list(reasons), "first": first, "second": second, "offer": first, **more}


def document(kind, values, rows=(), name=None, questions=()):
    return {"name": name or f"{kind}.pdf", "type": kind, "values": values, "rows": list(rows), "flags": [],
            "questions": list(questions)}


def doubt(first, second, **more):
    return cell(first, "Needs a check", second, ["second_differs"], **more)


class Queue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.q = importlib.import_module("doc_extract.queue")
        load = importlib.import_module("doc_extract.doctype").load_type
        cls.types = {p.stem: load(p) for p in (ROOT / "config" / "types").glob("*.toml")}

    def items(self, *documents):
        return self.q.items({"name": "A file", "documents": list(documents)}, self.types, WORDS)

    def one(self, *documents):
        found = self.items(*documents)
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_doubts_come_first_and_then_the_spot_checks_each_in_document_order(self):
        found = self.items(
            document("payslip", {"employer": cell("A", spot=True), "net_pay": doubt("10", "11")}),
            document("invoice", {"total": doubt("5", "6"), "tax": cell("1", spot=True)}))
        self.assertEqual([(e["kind"] == "random", e["doc"], e["key"][-1]) for e in found],
                         [(False, 0, "net_pay"), (False, 1, "total"), (True, 0, "employer"), (True, 1, "tax")])

    def test_a_yes_or_no_value_keeps_a_readers_own_capitals(self):
        found = self.one(document("application_form", {"signed": doubt("yes", "O. Tennick")}))
        self.assertEqual((found["a"], found["b"]), ("Yes", "O. Tennick"))

    def test_a_sure_value_that_is_not_a_spot_check_is_not_asked(self):
        self.assertEqual(self.items(document("payslip", {"employer": cell("A")})), [])

    def test_two_readings_are_shown_as_a_person_writes_them_and_accept_saves_the_value_as_kept(self):
        got = self.one(document("payslip", {"net_pay": doubt("2387.60", "2337.60", )}))
        self.assertEqual((got["kind"], got["a"], got["b"], got["accept"], got["shows"], got["label"]),
                         ("two", "2,387.60", "2,337.60", "2387.60", "2,387.60", "Net pay"))
        got = self.one(document("invoice", {"due_date": doubt("2026-11-13", "2026-11-18")}))
        self.assertEqual((got["a"], got["b"], got["accept"]), ("13 Nov 2026", "18 Nov 2026", "2026-11-13"))

    def test_accept_saves_the_reading_the_checks_offer(self):
        got = self.one(document("payslip", {"net_pay": {**doubt("2387.60", "2337.60"), "offer": "2337.60"}}))
        self.assertEqual((got["accept"], got["shows"]), ("2337.60", "2,337.60"))

    def test_when_one_reader_could_not_make_it_out_the_entry_says_which(self):
        got = self.one(document("payslip", {"net_pay": doubt("2337.60", None)}))
        self.assertEqual((got["a"], got["b"], got["accept"]), ("2,337.60", None, "2337.60"))
        self.assertIn(WORDS["only_first"], got["why"])
        got = self.one(document("payslip", {"net_pay": doubt(None, "2337.60", offer=None)}))
        self.assertEqual((got["a"], got["b"], got["accept"], got["shows"]), (None, "2,337.60", None, None))
        self.assertIn(WORDS["only_second"], got["why"])

    def test_the_reason_gives_what_the_sum_comes_to(self):
        got = self.one(document("payslip", {"gross_pay": cell("2850.00"), "total_deductions": cell("512.40"),
                                            "net_pay": doubt("2387.60", "2337.60")}))
        self.assertEqual(got["why"], "The two readings differ. Gross pay less total deductions is 2,337.60.")

    def test_a_blank_amount_on_a_statement_gives_the_balances_either_side(self):
        row = lambda amount, balance: {"date": cell("2026-10-28"), "description": cell("Electricity"),
                                       "amount": amount, "balance": cell(balance)}
        got = self.one(document("bank_statement", {"opening_balance": cell("100.00")}, rows=[
            row(cell("-20.00"), "80.00"), row(cell(None, "Blank", offer=None), "67.25")]))
        self.assertEqual((got["kind"], got["label"], got["a"], got["accept"]), ("blank", "Amount, 28 Oct", None, None))
        self.assertEqual(got["why"], f"{WORDS['reasons']['blank']} The balance is 80.00 before this row and 67.25 after it.")

    def test_a_row_of_an_invoice_is_named_by_its_line(self):
        got = self.one(document("invoice", {}, rows=[{"unit_price": doubt("1.00", "7.00")}]))
        self.assertEqual(got["label"], "Unit price, line 1")

    def test_a_rows_own_date_is_not_named_by_the_date_it_asks_about(self):
        row = {"date": cell("2026-10-14", spot=True), "amount": cell("-410.00", spot=True)}
        found = self.items(document("bank_statement", {}, rows=[row]))
        self.assertEqual([entry["label"] for entry in found], ["Date, line 1", "Amount, 14 Oct"])

    def test_two_documents_that_disagree_show_both_and_point_at_the_other(self):
        form = document("application_form", {"owner_yearly_pay": cell(
            "38400", "Needs a check", reasons=["file_differs"], other={"with": "payslip", "found": "34,200.00"})})
        payslip = document("payslip", {"gross_pay": cell("2850.00")})
        got = self.one(form, payslip)
        self.assertEqual((got["kind"], got["a"], got["b"], got["accept"]), ("cross", "38,400", "34,200", "38400"))
        self.assertEqual(got["other"], {"doc": 1, "key": ["values", "gross_pay"], "name": "Payslip"})
        self.assertEqual(got["why"], "The form says 38,400. The payslip shows 2,850.00 a month, which is 34,200 a year.")

    def test_a_value_only_one_reader_read_is_never_shown_as_two_that_agree(self):
        for reason in ("type_doubt", "unconfirmed", "sum"):
            with self.subTest(reason=reason):
                got = self.one(document("payslip", {"employer": cell("A", "Needs a check", None, [reason])}))
                self.assertEqual((got["kind"], got["a"], got["b"]), ("one", "A", None))
                self.assertTrue(got["why"].startswith(WORDS["reasons"][reason]))

    def test_a_blank_that_one_reader_left_says_only_that_nothing_was_found(self):
        got = self.one(document("payslip", {"employer": cell(None, "Blank", None, ["blank_one"])}))
        self.assertEqual((got["kind"], got["why"]), ("blank", WORDS["reasons"]["blank_one"]))
        self.assertNotIn("Neither", WORDS["reasons"]["blank_one"])
        got = self.one(document("payslip", {"employer": cell(None, "Blank", None)}))
        self.assertEqual(got["why"], WORDS["reasons"]["blank"])

    def test_a_long_text_that_differs_is_read_word_by_word(self):
        got = self.one(document("invoice", {}, rows=[{"item": doubt("Oak board 2.4 m x 27 mm", "Oak board 2.4 m x 21 mm")}]))
        self.assertEqual(got["kind"], "long")

    def test_a_doubt_where_the_readings_agree_shows_one_value_with_its_reason(self):
        got = self.one(document("payslip", {"pay_date": cell("2026-10-30", "Needs a check", reasons=["words_differ"])}))
        self.assertEqual((got["kind"], got["a"], got["b"]), ("one", "30 Oct 2026", "30 Oct 2026"))
        self.assertEqual(got["why"], WORDS["reasons"]["words_differ"])

    def test_a_spot_check_gives_nothing_away_but_the_place(self):
        got = self.one(document("payslip", {"net_pay": cell("2337.60", spot=True)}))
        self.assertEqual((got["kind"], got["a"], got["b"], got["why"]), ("random", "2,337.60", None, WORDS["spot"]))

    def test_a_spot_check_of_a_yes_or_no_value_asks_for_yes_or_no(self):
        got = self.one(document("application_form", {"signed": cell("yes", spot=True)}))
        self.assertEqual(got["why"], WORDS["spot_judged"])
        self.assertIn("Is it signed?", got["why"])

    def test_a_document_of_no_known_type_asks_what_it_is(self):
        got = self.one({"name": "scan.jpg", "type": None, "values": {}, "rows": [], "flags": [],
                        "questions": [{"label": "Document type", "reasons": ["type_unknown"]}]})
        self.assertEqual((got["kind"], got["key"], got["label"], got["why"]), ("type", None, "Document type", WORDS["type_why"]))

    def test_a_file_that_could_not_be_read_is_set_aside_with_its_reason(self):
        got = self.one({"name": "two.pdf", "type": None, "values": {}, "rows": [], "flags": [],
                        "questions": [{"label": "Document type", "reasons": ["more_than_one"]}]})
        self.assertEqual((got["kind"], got["why"]), ("aside", WORDS["reasons"]["more_than_one"]))


    def missing_row(self, **more):
        """An invoice whose second line one reading did not find, as the checks and the reading step leave it."""
        held = lambda first: cell(first, "Needs a check", reasons=["row_open"])
        lines = [{"item": cell("Flour"), "quantity": cell("8"), "unit_price": cell("24.50"), "line_total": held("196.00")}]
        asked = {"label": "A row in the table", "row": 2, "first": "Rye, 4, 23.50, 94.00", "second": None, "reasons": ["row_missing"],
                 "reading": "first", "twice": False, "at": 1, "in_rows": False,
                 "cells": {"item": "Rye", "quantity": "4", "unit_price": "23.50", "line_total": "94.00"}}
        values = {"subtotal": held("290.00"), "tax": cell("29.00"), "total": cell("319.00"), **more}
        return document("invoice", values, rows=lines, questions=[asked])

    def test_a_row_in_question_is_asked_before_the_other_doubts_of_its_table(self):
        found = self.items(self.missing_row(invoice_number=doubt("LM-1", "LM-7")))
        self.assertEqual([(e["kind"], e["key"]) for e in found], [("row", ["ask", 0]), ("two", ["values", "invoice_number"])])
        row = found[0]
        self.assertEqual((row["label"], row["twice"], row["in_rows"], row["at"], row["reading"]), ("A row in the table", False, False, 1, "first"))
        self.assertEqual(row["cells"], [["Item", "Rye"], ["Quantity", "4"], ["Unit price", "23.50"], ["Line total", "94.00"]])
        self.assertEqual(row["why"], "Only one reading found this row. Without this row the lines come to 196.00. "
                                     "The page's subtotal is 290.00. With it, they match. "
                                     "The rest of the table is checked again once you answer.")

    def test_the_figures_that_may_join_the_queue_after_the_answer_come_with_the_row(self):
        row = self.items(self.missing_row())[0]
        self.assertEqual([(e["key"], e["a"], e["b"], e["kind"]) for e in row["follow"]],
                         [(["rows", 0, "line_total"], "196.00", "196.00", "one"), (["values", "subtotal"], "290.00", "290.00", "one"),
                          (["ask", 0, "item"], "Rye", "Rye", "one"), (["ask", 0, "quantity"], "4", "4", "one"),
                          (["ask", 0, "unit_price"], "23.50", "23.50", "one"), (["ask", 0, "line_total"], "94.00", "94.00", "one")])
        self.assertEqual(row["follow"][-1]["label"], "Line total, added row")

    def test_two_rows_missing_side_by_side_are_two_questions_with_names_of_their_own(self):
        loan = self.missing_row()
        loan["questions"] *= 2  # both go in at the same place
        self.assertEqual([e["key"] for e in self.items(loan) if e["kind"] == "row"], [["ask", 0], ["ask", 1]])

    def test_a_disagreement_with_no_row_to_point_at_shows_one_value(self):
        stated = cell("250", "Needs a check", reasons=["file_differs"], other={"with": "bank_statement", "found": "0.00"})
        found = self.items(document("application_form", {"monthly_loan_payments": stated}),
                           document("bank_statement", {"closing_balance": cell("1.00")}))
        self.assertEqual([(e["kind"], e["why"]) for e in found], [("one", "The form says 250. The bank statement comes to 0.")])

    def test_a_statement_row_says_what_the_balances_do(self):
        row = {"date": cell("2026-10-02"), "description": cell("Takings"), "amount": cell("500.00"), "balance": cell("1500.00")}
        after = {"date": cell("2026-10-16"), "description": cell("Rent"), "amount": cell("-250.00", "Needs a check", reasons=["row_open"]),
                 "balance": cell("1130.00", "Needs a check", reasons=["row_open"])}
        asked = {"label": "A row in the table", "row": 2, "first": "x", "second": None, "reasons": ["row_missing"], "reading": "first",
                 "twice": False, "at": 1, "in_rows": False,
                 "cells": {"date": "2026-10-09", "description": "Flour", "amount": "-120.00", "balance": "1380.00"}}
        found = self.items(document("bank_statement", {"opening_balance": cell("1000.00"), "closing_balance": cell("1130.00")},
                                    rows=[row, after], questions=[asked]))
        self.assertIn("With this row the balances follow from each other. Without it they do not.", found[0]["why"])
        self.assertEqual(found[0]["cells"][0], ["Date", "9 Oct 2026"])


if __name__ == "__main__":
    unittest.main()
