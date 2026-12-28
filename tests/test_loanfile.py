"""One loan file from its checked documents: the same fact compared across documents, and the spot checks.

assemble(name, documents, types, one_in=None) -> {"name", "documents"}, the shape the downloads take. documents are
what reader.document returns. A column of the form that another document disagrees with needs a check and says what
the other one has. Sure values are picked for spot checks, the same ones every time for a file of the same name.
"""
import copy
import importlib
import itertools
import json
import unittest

from samples import FORM, INVOICE, PAYSLIP, ROOT, STATEMENT, cell, changed, reading

from doc_extract import queue, reader
from doc_extract.checks import check_document
from doc_extract.doctype import load_type

LOANFILE = importlib.import_module("doc_extract.loanfile")
TYPES = {p.stem: load_type(p) for p in sorted((ROOT / "config" / "types").glob("*.toml"))}
WORDS = json.loads((ROOT / "config" / "words.json").read_text(encoding="utf-8"))


def checked(kind, read, name=None):
    return {"name": name or f"{kind}.pdf", "type": kind, **check_document(TYPES[kind], read, copy.deepcopy(read)), "questions": []}


def aside(name="scan.jpg"):
    return {"name": name, "type": None, "values": {}, "rows": [], "flags": [], "questions": [{"label": "Document type", "reasons": ["type_unknown"]}]}


def assemble(documents, one_in=0, name="Barrowquay Bakery"):
    return LOANFILE.assemble(name, documents, TYPES, one_in=one_in)


def form(file):
    return file["documents"][0]["values"]


def spots(file):
    return [(d["name"], column) for d in file["documents"] for column, cell in d["values"].items() if cell.get("spot")] + [
        (d["name"], n, column) for d in file["documents"] for n, row in enumerate(d["rows"]) for column, cell in row.items() if cell.get("spot")]


class AcrossTheFile(unittest.TestCase):
    def test_pay_that_the_payslip_disagrees_with_needs_a_check_and_shows_both(self):
        read = changed(FORM, owner_yearly_pay="38,400")
        file = assemble([checked("application_form", read), checked("payslip", PAYSLIP)])
        pay = form(file)["owner_yearly_pay"]
        self.assertEqual((pay["state"], pay["reasons"], pay["offer"]), ("Needs a check", ["file_differs"], "38,400"))
        self.assertEqual(pay["other"]["with"], "payslip")
        self.assertIn("34,200", pay["other"]["found"])

    def test_documents_that_agree_change_nothing(self):
        documents = [checked("application_form", FORM), checked("payslip", PAYSLIP), checked("bank_statement", STATEMENT)]
        file = assemble(copy.deepcopy(documents))
        self.assertEqual(file, {"name": "Barrowquay Bakery", "documents": documents})

    def test_a_value_already_in_doubt_keeps_its_reason_and_gains_this_one(self):
        read = changed(FORM, owner_yearly_pay="38,400")
        document = checked("application_form", read)
        document["values"]["owner_yearly_pay"].update(state="Needs a check", reasons=["second_differs"])
        file = assemble([document, checked("payslip", PAYSLIP)])
        self.assertEqual(form(file)["owner_yearly_pay"]["reasons"], ["second_differs", "file_differs"])

    def test_a_document_of_a_doubted_type_never_takes_the_place_of_a_sure_one(self):
        read = changed(FORM, owner_yearly_pay="99,000")
        doubted = {**checked("payslip", changed(PAYSLIP, gross_pay="8,250"), name="maybe.pdf"), "type_doubt": True}
        real = checked("payslip", PAYSLIP)
        for payslips in ([doubted, real], [real, doubted]):
            file = assemble([checked("application_form", read), *copy.deepcopy(payslips)])
            self.assertEqual(form(file)["owner_yearly_pay"]["reasons"], ["file_differs"])
            entry = next(e for e in queue.items(file, TYPES, WORDS) if e["key"] == ["values", "owner_yearly_pay"])
            self.assertEqual(file["documents"][entry["other"]["doc"]]["name"], "payslip.pdf")  # and it is the one shown
        alone = assemble([checked("application_form", changed(FORM, owner_yearly_pay="38,400")), copy.deepcopy(doubted)])
        self.assertEqual(form(alone)["owner_yearly_pay"]["state"], "Needs a check")  # still compared when it is all there is

    def test_a_doubted_value_another_document_disagrees_with_still_says_why_it_is_doubted(self):
        document = checked("application_form", changed(FORM, owner_yearly_pay="38,400"))
        document["values"]["owner_yearly_pay"].update(state="Needs a check", reasons=["type_doubt"], second=None)
        file = assemble([document, checked("payslip", PAYSLIP)])
        entry = next(e for e in queue.items(file, TYPES, WORDS) if e["key"] == ["values", "owner_yearly_pay"])
        self.assertIn(WORDS["reasons"]["type_doubt"], entry["why"])
        self.assertIn("payslip", entry["why"].lower())

    def test_what_was_passed_in_is_left_as_it_was(self):
        documents = [checked("application_form", changed(FORM, owner_yearly_pay="38,400")), checked("payslip", PAYSLIP)]
        before = copy.deepcopy(documents)
        assemble(documents, one_in=1)
        self.assertEqual(documents, before)

    def test_without_a_form_or_the_other_document_nothing_is_compared(self):
        for documents in ([checked("payslip", PAYSLIP), checked("bank_statement", STATEMENT)],
                          [checked("application_form", changed(FORM, owner_yearly_pay="38,400"))], [aside()]):
            file = assemble(copy.deepcopy(documents))
            self.assertEqual(file["documents"], documents)

    def test_a_document_set_aside_keeps_its_place(self):
        documents = [checked("application_form", FORM), aside(), checked("payslip", PAYSLIP)]
        self.assertEqual([d["name"] for d in assemble(documents)["documents"]], ["application_form.pdf", "scan.jpg", "payslip.pdf"])


class ADocumentThatCouldNotBeRead(unittest.TestCase):
    """What it could have disputed
    goes to a person."""

    COMPARED = ("business_name", "owner_yearly_pay", "monthly_loan_payments")

    def unreadable(self, name, problem="unreadable"):
        return reader.document(name, {"pages": []}, TYPES, {"problem": problem, "instructions": False})

    def whole(self):
        return [checked("application_form", FORM), checked("payslip", PAYSLIP), checked("bank_statement", STATEMENT),
                checked("invoice", INVOICE)]

    def test_whichever_document_it_is(self):
        self.assertEqual({form(assemble(self.whole()))[column]["state"] for column in self.COMPARED}, {"Sure"})
        # its values are not known, so any of them may have been the one to disagree
        for problem, n in itertools.product(("unreadable", "more_than_one"), (1, 2, 3)):
            documents = self.whole()
            documents[n] = self.unreadable(documents[n]["name"], problem)
            file = assemble(documents)
            for column in self.COMPARED:
                with self.subTest(problem, n=n, column=column):
                    self.assertEqual(form(file)[column]["state"], "Needs a check")
                    self.assertEqual(form(file)[column]["reasons"][-1], "file_not_read")
            asked = [one for one in queue.items(file, TYPES, WORDS) if WORDS["reasons"]["file_not_read"] in one["why"]]
            self.assertEqual(len(asked), 3, "a person is asked about each, and told why")

    def test_a_document_of_an_unknown_kind_does_not(self):
        documents = self.whole()
        documents[3] = self.unreadable("note.pdf", "type_unknown")
        self.assertEqual({form(assemble(documents))[column]["state"] for column in self.COMPARED}, {"Sure"})

    def test_nothing_else_is_touched(self):
        documents = self.whole()
        documents[1] = self.unreadable("payslip.pdf")
        file = assemble(documents)
        self.assertEqual({cell["state"] for column, cell in form(file).items() if column not in self.COMPARED}, {"Sure"})
        self.assertEqual(file["documents"][3], documents[3])

    def test_a_figure_already_in_doubt_keeps_only_its_own_reasons(self):
        documents = [checked("application_form", changed(FORM, owner_yearly_pay="38,400")), checked("payslip", PAYSLIP),
                     self.unreadable("statement.pdf")]
        cell = form(assemble(documents))["owner_yearly_pay"]
        self.assertEqual(cell["reasons"][-1], "file_differs")
        self.assertNotIn("file_not_read", cell["reasons"])


class ARowInQuestion(unittest.TestCase):
    """A loan payment one reading missed changes what the statement says the loans come to."""

    def statement(self, first_has, second_has):
        lines = [*STATEMENT["rows"], {"date": "2026-10-31", "description": "Van loan", "amount": "-1,100.00", "balance": "230.00"}]
        lines = reading({}, lines)["rows"]
        values = {**STATEMENT["values"], "closing_balance": cell("230.00")}
        one, two = ({"values": values, "rows": [lines[n] for n in has]} for has in (first_has, second_has))
        found = check_document(TYPES["bank_statement"], one, two)
        asked = [reader._row_question(TYPES["bank_statement"], question) for question in found.pop("questions")]
        return {"name": "statement.pdf", "type": "bank_statement", **found, "questions": asked}

    def paid(self, amount, first_has, second_has):
        read = changed(FORM, monthly_loan_payments=amount)
        return form(assemble([checked("application_form", read), self.statement(first_has, second_has)]))["monthly_loan_payments"]

    def test_the_form_is_asked_when_the_row_in_question_would_change_the_answer(self):
        got = self.paid("250", [0, 1, 2, 3, 4], [0, 1, 2, 3])
        self.assertEqual((got["state"], got["reasons"], got["other"]),
                         ("Needs a check", ["file_differs"], {"with": "bank_statement", "found": "1,350.00", "open": True}))

    def test_a_first_reading_that_missed_the_only_loan_row_does_not_stop_the_file(self):
        document = [checked("application_form", FORM), self.statement([0, 1, 3], [0, 1, 2, 3])]
        file = assemble(document)
        self.assertEqual(form(file)["monthly_loan_payments"]["state"], "Needs a check")
        asked = [e for e in queue.items(file, TYPES, WORDS) if e["key"] == ["values", "monthly_loan_payments"]]
        self.assertEqual([(e["kind"], e["why"]) for e in asked],
                         [("one", "The form says 250. The two readings of the bank statement do not have the same rows, and with one of them it comes to 0.")])


class SpotChecks(unittest.TestCase):
    def test_a_row_in_question_takes_no_spot_check_on_a_row_or_on_the_total_over_the_rows(self):
        document = checked("invoice", INVOICE)  # its question could show a figure that a spot check keeps back
        document["questions"] = [{"label": "A row in the table", "row": 2, "reasons": ["row_twice"], "at": 1, "in_rows": False,
                                  "cells": {column: "1" for column in TYPES["invoice"]["rows"]}}]
        picked = [name for _, name in spots(assemble([document], one_in=1))]
        self.assertEqual(sorted(picked), sorted(set(document["values"]) - {"subtotal"}))

    def test_the_same_file_is_always_picked_alike_and_another_file_differently(self):
        documents = [checked("bank_statement", STATEMENT)]
        one, again = (spots(assemble(copy.deepcopy(documents), one_in=3)) for _ in range(2))
        self.assertEqual(one, again)
        self.assertTrue(one)
        others = [spots(assemble(copy.deepcopy(documents), one_in=3, name=f"File {n}")) for n in range(6)]
        self.assertTrue(any(found != one for found in others))

    def test_two_documents_of_one_shape_in_a_file_are_not_picked_alike(self):
        picked = [assemble([checked("bank_statement", STATEMENT, "a.pdf"), checked("bank_statement", STATEMENT, "b.pdf")], one_in=3, name=f"File {n}")
                  for n in range(6)]
        halves = [[{key[1:] for key in spots(file) if key[0] == name} for file in picked] for name in ("a.pdf", "b.pdf")]
        self.assertNotEqual(*halves)

    def test_only_sure_values_are_ever_picked(self):
        read = changed(FORM, owner_yearly_pay="38,400")
        file = assemble([checked("application_form", read), checked("payslip", PAYSLIP)], one_in=1)
        for document in file["documents"]:
            for column, cell in document["values"].items():
                quoted = (document["name"], column) == ("payslip.pdf", "gross_pay")  # the form's reason shows it
                self.assertEqual(bool(cell.get("spot")), cell["state"] == "Sure" and not quoted, (column, cell))

    def test_a_figure_another_documents_reason_quotes_is_not_a_spot_check(self):
        file = assemble([checked("application_form", changed(FORM, owner_yearly_pay="38,400")), checked("payslip", PAYSLIP)], one_in=1)
        self.assertNotIn(("payslip.pdf", "gross_pay"), spots(file))
        self.assertIn(("payslip.pdf", "net_pay"), spots(file))

    def test_a_figure_a_sum_in_a_reason_quotes_is_not_a_spot_check(self):
        read = checked("payslip", PAYSLIP)
        read["values"]["net_pay"].update(state="Needs a check", reasons=["sum"])
        picked = spots(assemble([read], one_in=1))
        self.assertNotIn(("payslip.pdf", "gross_pay"), picked)
        self.assertNotIn(("payslip.pdf", "total_deductions"), picked)
        self.assertIn(("payslip.pdf", "employer"), picked)

    def test_the_balances_a_blank_amount_quotes_are_not_spot_checks(self):
        read = checked("bank_statement", STATEMENT)
        read["rows"][1]["amount"].update(state="Blank", reasons=[], first=None, second=None)
        picked = spots(assemble([read], one_in=1))
        self.assertNotIn(("bank_statement.pdf", 0, "balance"), picked)
        self.assertNotIn(("bank_statement.pdf", 1, "balance"), picked)

    def test_none_are_picked_when_the_setting_is_off(self):
        self.assertEqual(spots(assemble([checked("payslip", PAYSLIP)], one_in=0)), [])

    def test_the_setting_is_used_when_no_number_is_given(self):
        file = LOANFILE.assemble("Barrowquay Bakery", [checked("bank_statement", STATEMENT)], TYPES)
        self.assertLess(len(spots(file)), 6)  # about 1 in 20 of 23 values


if __name__ == "__main__":
    unittest.main()
