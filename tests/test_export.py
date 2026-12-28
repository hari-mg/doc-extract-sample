"""SPEC section 3 item 8 (Hand over), section 5 (hidden spot checks) and section 10 (planted formulas).

What the code must offer, in doc_extract/export.py, and the same in web/export.js (which also takes the words):
  excel(file, types, made) -> bytes of an .xlsx file
  csv(file, types, made)   -> bytes of a .zip with one .csv a table
  json(file, types, made)  -> bytes of a .json file

file  = {"name", "documents": [document]}
document = {"name", "type": key of types or None, "values": {column: cell}, "rows": [{column: cell}], "flags": [code],
            "questions": [{"label", "row", "first", "second", "reasons", "answer": {"says", "value", "by", "at"}}]}
cell  = what check_document gives ({"state", "reasons", "first", "second"}), and maybe
        "spot": true, "other": {"with": type, "found": text}, "answer": {"action", "value", "by", "at"}
A question's row is its number in "rows". A row only one reading found (row_missing) is not in "rows" while the question is open,
so the files give it no number then.
made  = when the file is made, "2026-12-23T10:00:00Z"
"""
import base64
import copy
import csv
import importlib
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

from samples import FORM, INVOICE, PAYSLIP, ROOT, STATEMENT, cell, changed, purchase_order_file

MADE = "2026-12-23T10:00:00Z"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
WORDS = json.loads((ROOT / "config" / "words.json").read_text())
CHECKS = importlib.import_module("doc_extract.checks")
TYPES = {name: CHECKS.load_type(ROOT / "config" / "types" / f"{name}.toml")
         for name in ("application_form", "bank_statement", "payslip", "invoice")}


def document(name, kind, first, second=None):
    out = CHECKS.check_document(TYPES[kind], first, first if second is None else second)
    return {"name": name, "type": kind, **out}


def answer(action, value=None):
    return {"action": action, "value": value, "by": "You", "at": "2026-12-23T09:30:00Z"}


def bakery():
    """The example loan file: an invoice number in doubt, a blank amount, two spot checks."""
    file = {"name": "Barrowquay Bakery", "documents": [
        document("application-form.pdf", "application_form", FORM),
        document("statement-october.pdf", "bank_statement", changed(STATEMENT, row=1, amount=cell(None, None))),
        document("payslip-october.jpg", "payslip", PAYSLIP),
        document("invoice-october.pdf", "invoice", INVOICE, changed(INVOICE, invoice_number="LM-2O417"))]}
    file["documents"][3]["values"]["due_date"]["spot"] = True
    file["documents"][0]["values"]["term_months"]["spot"] = True
    return file


def book(raw):
    """{sheet: [[(kind, value) or None]]} and {sheet: {(row, column): note}}, read back from an .xlsx."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    sheets, notes, tinted = {}, {}, {}
    for n, sheet in enumerate(ElementTree.fromstring(z.read("xl/workbook.xml")).iterfind(".//m:sheet", NS), 1):
        root, grid = ElementTree.fromstring(z.read(f"xl/worksheets/sheet{n}.xml")), []
        for row in root.iterfind(".//m:row", NS):
            while len(grid) < int(row.get("r")):
                grid.append([])
            for c in row.iterfind("m:c", NS):
                at = place(c.get("r"))[1]
                if not len(c):  # an empty cell with only a colour
                    tinted.setdefault(sheet.get("name"), set()).add((int(row.get("r")) - 1, at))
                    continue
                grid[-1] += [None] * (at + 1 - len(grid[-1]))
                kind = "text" if c.get("t") == "inlineStr" else "number"
                value = "".join(t.text or "" for t in c.iterfind(".//m:t", NS)) if kind == "text" else c.find("m:v", NS).text
                grid[-1][at] = (kind, value, int(c.get("s", 0)))
        sheets[sheet.get("name")] = grid
        if f"xl/comments{n}.xml" in z.namelist():
            notes[sheet.get("name")] = {place(c.get("ref")): "".join(t.text for t in c.iterfind(".//m:t", NS))
                                        for c in ElementTree.fromstring(z.read(f"xl/comments{n}.xml")).iterfind(".//m:comment", NS)}
    assert tinted == {name: set(marks) for name, marks in notes.items()}, "each noted cell is tinted, and no other"
    return sheets, notes


def place(ref):
    letters, digits = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
    n = 0
    for letter in letters:
        n = n * 26 + ord(letter) - 64
    return int(digits) - 1, n - 1


def tables(raw):
    """{csv name: [[text]]}, read back from the .zip of CSV files."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    return {name: list(csv.reader(io.StringIO(z.read(name).decode("utf-8-sig"), newline=""))) for name in z.namelist()}


class Export(unittest.TestCase):
    def setUp(self):
        self.e = importlib.import_module("doc_extract.export")
        self.file = bakery()
        self.form, self.statement, self.payslip, self.invoice = self.file["documents"]

    def sheets(self):
        return book(self.e.excel(self.file, TYPES, MADE))

    def tables(self):
        return tables(self.e.csv(self.file, TYPES, MADE))

    def data(self):
        return json.loads(self.e.json(self.file, TYPES, MADE))

    def row(self, label, table="values-invoice.csv", line=1):
        """One cell of a CSV table by its heading."""
        got = self.tables()[table]
        return got[line][got[0].index(label)]

    def excel_cell(self, sheet, title, label, line=0):
        """(cell, note) under a heading in the table that starts with this title."""
        sheets, notes = self.sheets()
        grid = sheets[sheet]
        at = next(i for i, r in enumerate(grid) if r and r[0] and r[0][1] == title and len(r) == 1)
        column = [c and c[1] for c in grid[at + 1]].index(label)
        cells = grid[at + 2 + line]
        return cells[column] if column < len(cells) else None, notes.get(sheet, {}).get((at + 2 + line, column))

    def exceptions(self):
        got = self.tables()["exceptions.csv"]
        return [dict(zip(got[0], line)) for line in got[1:]]

    def everything(self):
        """All text in all three files, as one string."""
        excel, notes = self.sheets()
        return "\n".join([str(excel), str(notes), str(self.tables()), self.e.json(self.file, TYPES, MADE).decode()])

    # ---- the layout, as the Results screen was approved

    def test_the_sheets_follow_the_approved_screen(self):
        sheets, _ = self.sheets()
        self.assertEqual(list(sheets), ["Values", "Rows", "Exceptions", "States"])
        titles = [r[0][1] for r in sheets["Values"] if len(r) == 1]
        self.assertEqual(titles, ["Loan application form", "Bank statement", "Payslip", "Invoice"])
        self.assertEqual([r[0][1] for r in sheets["Rows"] if len(r) == 1], ["Bank statement", "Invoice"])

    def test_one_row_a_document_in_columns_named_as_on_screen(self):
        got = self.tables()["values-application_form.csv"]
        self.assertEqual(got[0], ["File", "Document", "Business name", "Contact name", "Date", "Amount asked", "Term in months",
                                  "Purpose", "Yearly sales", "Loan payments a month", "Owner's yearly pay", "Signed",
                                  "Still to check"])
        self.assertEqual(len(got), 2)
        self.assertEqual(got[1][:3], ["Barrowquay Bakery", "application-form.pdf", "BARROWQUAY BAKERY"])

    def test_two_documents_of_one_type_share_a_table(self):
        self.file["documents"].append(document("payslip-september.jpg", "payslip", PAYSLIP))
        self.assertEqual([line[1] for line in self.tables()["values-payslip.csv"]],
                         ["Document", "payslip-october.jpg", "payslip-september.jpg"])

    def test_rows_inside_tables(self):
        got = self.tables()["rows-invoice.csv"]
        self.assertEqual(got[0], ["File", "Document", "Row", "Item", "Quantity", "Unit price", "Line total", "Still to check"])
        self.assertEqual(got[2][2:], ["2", "Rye flour, 25 kg", "4", "23.50", "94.00", ""])

    def test_a_clients_own_type_needs_no_code(self):
        kind = CHECKS.load_type(purchase_order_file())
        order = {"values": {c: cell("5.00" if s == "amount" else "2026-10-01" if s == "date" else "A")
                            for c, s in kind["values"].items()}, "rows": []}
        file = {"name": "Orders", "documents": [{"name": "po.pdf", "type": "po", **CHECKS.check_document(kind, order, order)}]}
        got = tables(self.e.csv(file, {"po": kind}, MADE))
        self.assertEqual(got["values-po.csv"][0][2:5], ["Buyer", "Order number", "Order date"])

    # ---- an unsettled value stays empty and marked

    def test_excel_leaves_an_unsettled_value_empty_and_marked(self):
        found, note = self.excel_cell("Values", "Invoice", "Invoice number")
        self.assertIsNone(found)
        self.assertEqual(note, "Needs a check. The two readings differ.")
        waiting, _ = self.excel_cell("Values", "Invoice", "Still to check")
        self.assertEqual(waiting[1], "Invoice number: needs a check; Due date: spot check")

    def test_csv_leaves_it_empty_and_names_it(self):
        self.assertEqual(self.row("Invoice number"), "")
        self.assertEqual(self.row("Still to check"), "Invoice number: needs a check; Due date: spot check")
        self.assertEqual(self.row("Still to check", "values-payslip.csv"), "")

    def test_json_gives_null_and_its_state(self):
        got = self.data()["documents"][3]["values"]["invoice_number"]
        self.assertEqual(got, {"value": None, "state": "Needs a check", "reasons": ["second_differs"]})

    def test_its_two_readings_are_in_exceptions_only(self):
        sheets, notes = self.sheets()
        for text in ("LM-20417", "LM-2O417"):
            self.assertEqual([name for name, grid in sheets.items() if text in str(grid)], ["Exceptions"])
            self.assertNotIn(text, str(notes))
            self.assertEqual([name for name, got in self.tables().items() if text in str(got)], ["exceptions.csv"])
            self.assertNotIn(text, json.dumps(self.data()["documents"]))
        self.assertEqual([(e["first"], e["second"]) for e in self.data()["exceptions"] if e["column"] == "invoice_number"],
                         [("LM-20417", "LM-2O417")])

    def test_a_blank_is_told_apart_from_a_doubt(self):
        self.statement["rows"][1]["amount"].update(state="Blank", reasons=[], first=None, second=None)
        found, note = self.excel_cell("Rows", "Bank statement", "Amount", 1)
        self.assertEqual((found, note), (None, "Blank. Neither reading found a value here."))
        self.assertIn("Amount: blank", self.row("Still to check", "rows-bank_statement.csv", 2))
        self.assertEqual(self.data()["documents"][1]["rows"][1]["amount"]["state"], "Blank")

    def test_the_document_says_how_many_wait_in_its_rows(self):
        waiting = sum(c["state"] != "Sure" for r in self.statement["rows"] for c in r.values())
        self.assertGreater(waiting, 0)
        self.assertIn(f"{waiting} in Rows", self.row("Still to check", "values-bank_statement.csv"))

    # ---- spot checks: hidden everywhere until answered

    def test_an_unanswered_spot_check_is_nowhere(self):
        text = self.everything()
        serial = str((date(2026, 11, 13) - date(1899, 12, 30)).days)
        for shown in ("2026-11-13", "13 Nov", serial):
            self.assertNotIn(shown, text)
        self.assertEqual(self.data()["documents"][3]["values"]["due_date"], {"value": None, "state": "Spot check", "reasons": []})
        self.assertNotIn("Due date", [e["Value"] for e in self.exceptions()])
        self.assertEqual(self.excel_cell("Values", "Invoice", "Due date"), (None, "Spot check. Hidden until someone checks it."))

    def test_a_spot_check_that_matched_is_sure_and_no_exception(self):
        self.invoice["values"]["due_date"]["answer"] = answer("correct", "13 Nov 2026")
        self.assertEqual(self.row("Due date"), "2026-11-13")
        self.assertEqual(self.data()["documents"][3]["values"]["due_date"]["state"], "Sure")
        self.assertNotIn("Due date", [e["Value"] for e in self.exceptions()])

    def test_a_spot_check_that_found_a_mistake_is_an_exception(self):
        for reply, state, final in ((answer("correct", "2026-11-18"), "Corrected", "2026-11-18"),
                                    (answer("none"), "Not on the page", "")):
            self.invoice["values"]["due_date"]["answer"] = reply
            got = [e for e in self.exceptions() if e["Value"] == "Due date"]
            self.assertEqual([(e["First reading"], e["Answer"], e["Final value"]) for e in got], [("2026-11-13", state, final)])
            self.assertEqual(self.row("Due date"), final)

    def test_another_document_does_not_give_a_spot_check_away(self):
        name = self.form["values"]["business_name"]
        name.update(state="Needs a check", reasons=["file_differs"], other={"with": "bank_statement", "found": "Quennell Bakes"})
        self.assertEqual([e["Another document"] for e in self.exceptions() if e["Value"] == "Business name"],
                         ["Bank statement: Quennell Bakes"])
        self.statement["values"]["account_holder"].update(first="Quennell Bakes", second="Quennell Bakes", spot=True,
                                                          state="Sure", reasons=[])
        self.assertNotIn("Quennell", self.everything())
        self.assertEqual([e["Another document"] for e in self.exceptions() if e["Value"] == "Business name"],
                         ["Bank statement: Hidden until that document's spot checks are done"])

    def test_no_route_gives_a_spot_check_away(self):
        """Every value in turn is an unanswered spot check, while every other text that could repeat it does."""
        secret = "Zephyrine 7731"
        for d, document_ in enumerate(self.file["documents"]):
            places = [("values", c) for c in document_["values"]] + [(n, c) for n, r in enumerate(document_["rows"]) for c in r]
            for part, column in places:
                file = bakery()
                for c in (c for x in file["documents"] for p in (x["values"], *x["rows"]) for c in p.values()):
                    c.pop("spot", None)
                mine = file["documents"][d]
                spot = (mine["values"] if part == "values" else mine["rows"][part])[column]
                spot.update(first=secret, second=secret, state="Sure", reasons=["sum"], spot=True)
                other = file["documents"][(d + 1) % 4]["values"]
                next(iter(other.values())).update(state="Needs a check", reasons=["file_differs"],
                                                  other={"with": mine["type"], "found": secret})
                for row in (None, 1, 2, 9):
                    for reply in (None, {"says": "Row kept", "value": secret, "by": "You", "at": MADE}):
                        mine.setdefault("questions", []).append({"label": "A row in the table", "row": row, "first": secret,
                                                                 "second": secret, "reasons": ["row_twice"], "answer": reply})
                for make in (self.e.excel, self.e.csv, self.e.json):
                    self.assertNotIn(secret.encode(), make(file, TYPES, MADE), (mine["name"], part, column))

    # ---- what the person answered

    def test_each_answer(self):
        number = self.invoice["values"]["invoice_number"]
        for reply, value, state in ((answer("accept", "LM-20417"), "LM-20417", "Accepted"),
                                    (answer("correct", "LM-20418"), "LM-20418", "Corrected"),
                                    (answer("none"), None, "Not on the page"), (answer("cant"), None, "Can't read")):
            with self.subTest(state=state):
                number["answer"] = reply
                self.assertEqual(self.data()["documents"][3]["values"]["invoice_number"],
                                 {"value": value, "state": state, "reasons": ["second_differs"]})
                self.assertEqual(self.row("Still to check"), "Due date: spot check")
                got = [e for e in self.exceptions() if e["Value"] == "Invoice number"][0]
                self.assertEqual((got["Answer"], got["Final value"], got["Answered by"], got["Answered at"]),
                                 (state, value or "", "You", "2026-12-23 09:30 UTC"))
                self.assertIsNone(self.excel_cell("Values", "Invoice", "Invoice number")[1])

    def test_a_sure_value_the_person_changed_is_an_exception(self):
        self.payslip["values"]["employer"]["answer"] = answer("correct", "Barrowquay Bakers")
        self.assertEqual([e["First reading"] for e in self.exceptions() if e["Value"] == "Employer"], ["Barrowquay Bakery"])

    def test_the_cells_of_a_row_a_person_added_are_settled_but_the_row_is_listed_once(self):
        number = self.invoice["values"]["invoice_number"]
        for code in ("row_missing", "row_twice"):
            with self.subTest(code=code):
                number.update(state="Needs a check", reasons=[code], answer=answer("accept", "LM-20417"))
                self.assertEqual(self.data()["documents"][3]["values"]["invoice_number"],
                                 {"value": "LM-20417", "state": "Accepted", "reasons": [code]})
                self.assertEqual([e for e in self.exceptions() if e["Value"] == "Invoice number"], [])
        number.update(reasons=["row_missing"], answer=answer("correct", "LM-9"))
        self.assertEqual(len([e for e in self.exceptions() if e["Value"] == "Invoice number"]), 1)

    def test_an_answer_that_makes_no_sense_is_refused(self):
        for reply in (answer("accept"), answer("correct", " "), answer("none", "LM-1"), answer("maybe", "x"), {}):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                self.invoice["values"]["invoice_number"]["answer"] = reply
                self.e.json(self.file, TYPES, MADE)

    def test_a_state_or_column_that_is_not_known_is_refused(self):
        self.invoice["values"]["tax"]["state"] = "sure"
        with self.assertRaises(ValueError):
            self.e.excel(self.file, TYPES, MADE)
        self.file = bakery()
        del self.file["documents"][3]["values"]["tax"]  # a value must never drop out in silence
        with self.assertRaises(ValueError):
            self.e.excel(self.file, TYPES, MADE)

    def test_every_exception_says_why(self):
        self.statement["rows"][1]["amount"].update(state="Blank", reasons=[], first=None, second=None)
        self.invoice["values"]["due_date"]["answer"] = answer("correct", "2026-11-18")
        self.payslip["values"]["employer"]["answer"] = answer("correct", "Barrowquay Bakers")
        why = {e["Value"]: e["Why it was flagged"] for e in self.exceptions()}
        self.assertEqual((why["Amount"], why["Due date"], why["Employer"]),
                         ("Neither reading found a value here.", "A spot check found it. We had marked it sure.",
                          "We had marked it sure. A person changed it."))
        self.assertNotIn("", why.values())

    # ---- questions about a row or a whole document

    def test_a_row_question(self):
        asked = {"label": "A row in the table", "row": 3, "first": None, "second": "Delivery, one pallet, 1, 45.00, 45.00",
                 "reasons": ["row_missing"]}
        self.invoice["questions"] = [asked]
        self.assertIn("A row in the table: needs a check", self.row("Still to check"))
        for place_ in (2, 3):  # the missing row is not row 2, which is another row
            asked["row"] = place_
            self.assertEqual([(e["Answer"], e["Row"]) for e in self.exceptions() if e["Value"] == "A row in the table"], [("Waiting", "")])
            self.assertEqual(self.row("Still to check", "rows-invoice.csv", 2), "")
            self.assertEqual(self.data()["documents"][3]["rows_to_check"], [])
        asked["answer"] = {"says": "Row added", "value": None, "by": "You", "at": "2026-12-23T09:30:00Z"}
        self.assertNotIn("A row in the table", self.row("Still to check"))
        got = [e for e in self.exceptions() if e["Value"] == "A row in the table"][0]
        self.assertEqual((got["Answer"], got["Why it was flagged"], got["Row"]), ("Row added", "Only one reading found this row.", "3"))

    def test_a_row_still_in_question_is_marked_in_rows(self):
        asked = {"label": "A row in the table", "row": 2, "first": None, "second": None, "reasons": ["row_twice"]}
        self.invoice["questions"] = [asked]
        self.assertIn("A row in the table, row 2: needs a check", self.row("Still to check"))
        self.assertEqual([self.row("Still to check", "rows-invoice.csv", n) for n in (1, 2)], ["", "This row: needs a check"])
        self.assertEqual(self.data()["documents"][3]["rows_to_check"], [2])
        asked["answer"] = {"says": "Row kept", "value": None, "by": "You", "at": MADE}
        self.assertEqual(self.row("Still to check", "rows-invoice.csv", 2), "")
        self.assertEqual(self.data()["documents"][3]["rows_to_check"], [])

    def test_an_unknown_document_keeps_its_row(self):
        self.file["documents"].append({"name": "scan-0042.jpg", "type": None, "questions": [
            {"label": "Document type", "reasons": ["type_unknown"]}]})
        self.assertEqual(self.tables()["values-unknown-document.csv"],
                         [["File", "Document", "Still to check"], ["Barrowquay Bakery", "scan-0042.jpg", "Document type: needs a check"]])
        self.assertIsNone(self.data()["documents"][4]["type"])

    def test_a_flag_on_the_document_is_listed(self):
        self.invoice["flags"] = ["rows_differ"]
        self.assertEqual([e["Why it was flagged"] for e in self.exceptions() if e["Value"] == "Rows in the table"],
                         ["The two readings found a different number of rows."])
        self.assertEqual([e["Answer"] for e in self.exceptions() if e["Value"] == "Rows in the table"], ["See its rows"])
        self.invoice["flags"] = ["instructions"]  # a note on the whole document, not on its table
        self.assertEqual([(e["Why it was flagged"], e["Answer"]) for e in self.exceptions() if e["Value"] == "Document"],
                         [(WORDS["reasons"]["instructions"], "")])
        self.invoice["flags"] = ["a_new_code"]
        self.assertEqual([e["Answer"] for e in self.exceptions() if e["Value"] == "Document"], [""])

    # ---- real numbers, real dates, and text that cannot become a formula

    def test_amounts_and_dates_are_real_in_excel(self):
        self.assertEqual(self.excel_cell("Rows", "Bank statement", "Amount", 2)[0][:2], ("number", "-250.00"))
        self.assertEqual(self.excel_cell("Values", "Loan application form", "Amount asked")[0][:2], ("number", "40000"))
        found = self.excel_cell("Values", "Invoice", "Invoice date")[0]
        self.assertEqual(date(1899, 12, 30) + timedelta(days=int(found[1])), date(2026, 10, 14))

    def test_a_whole_amount_fits_its_column(self):
        for typed, shown in (("186500", "186,500.00"), ("-1234567", "-1,234,567.00"), ("123456789012", "123,456,789,012.00")):
            for r in self.statement["rows"]:
                r["amount"].update(first=typed, second=typed, state="Sure", reasons=[])
            raw = zipfile.ZipFile(io.BytesIO(self.e.excel(self.file, TYPES, MADE))).read("xl/worksheets/sheet2.xml").decode()
            self.assertGreaterEqual(int(re.search(r'<col min="6" max="6" width="(\d+)"', raw)[1]), len(shown) + 2)

    def test_a_date_in_numbers_that_can_be_only_one_date_is_that_date(self):
        due = self.invoice["values"]["due_date"]  # ours is 13 November
        for typed in ("13/11/2026", "11/13/2026", "13.11.2026", "13-11-2026"):
            due["answer"] = answer("correct", typed)
            self.assertEqual((self.row("Due date"), [e for e in self.exceptions() if e["Value"] == "Due date"]), ("2026-11-13", []))
        for typed, shown in (("5/5/2026", "2026-05-05"), ("3/4/2026", "3/4/2026"), ("13/11-2026", "13/11-2026"), ("31/02/2026", "31/02/2026")):
            due["answer"] = answer("correct", typed)
            self.assertEqual(self.row("Due date"), shown)

    def test_a_browsers_time_is_read(self):
        reply = {**answer("accept", "LM-20417"), "at": "2026-12-23T09:30:00.123Z"}
        self.invoice["values"]["invoice_number"]["answer"] = reply
        self.assertEqual([e["Answered at"] for e in self.exceptions() if e["Value"] == "Invoice number"], ["2026-12-23 09:30 UTC"])
        for make in (self.e.excel, self.e.csv):
            self.assertEqual(make(self.file, TYPES, "2026-12-23T10:00:00.987Z"), make(self.file, TYPES, MADE))

    def test_a_price_with_more_decimals_is_not_shown_rounded(self):
        two = self.excel_cell("Rows", "Invoice", "Unit price")[0]
        self.invoice["rows"][0]["unit_price"].update(first="0.125", second="0.125")
        fine = self.excel_cell("Rows", "Invoice", "Unit price")[0]
        self.assertEqual(fine[1], "0.125")
        self.assertNotEqual(two[2], fine[2])

    def test_a_corrected_value_is_tidied_or_kept_as_typed(self):
        tax = self.invoice["values"]["tax"]
        for typed, kind, value in (("$1,234.50", "number", "1234.50"), ("0029.00", "number", "29.00"), ("about 29", "text", "about 29"),
                                   ("٢٩", "text", "٢٩")):
            tax["answer"] = answer("correct", typed)
            self.assertEqual(self.excel_cell("Values", "Invoice", "Tax")[0][:2], (kind, value))
        due = self.invoice["values"]["due_date"]
        for typed, value in (("November 5, 2026", "2026-11-05"), ("5-nov-2026", "2026-11-05"), ("03/04/2026", "03/04/2026"),
                             ("31 Nov 2026", "31 Nov 2026")):
            due["answer"] = answer("correct", typed)
            self.assertEqual(self.row("Due date"), value)

    def test_a_date_before_excels_calendar_is_text(self):
        self.invoice["values"]["due_date"]["answer"] = answer("correct", "1899-12-31")
        self.assertEqual(self.excel_cell("Values", "Invoice", "Due date")[0][:2], ("text", "1899-12-31"))

    def test_a_planted_formula_stays_text(self):
        for planted in ("=1+1", "+1+cmd", "-2+3", "@SUM(A1)", "\t=1", "  =1+1", "＝1+1"):
            with self.subTest(planted=planted):
                self.invoice["values"]["supplier"].update(first=planted, second=planted)
                self.assertEqual(self.excel_cell("Values", "Invoice", "Supplier")[0][0], "text")
                self.assertTrue(self.row("Supplier").startswith("\t"), self.row("Supplier"))
                self.invoice["values"]["supplier"].update(state="Needs a check", reasons=["second_differs"])
                self.assertTrue(self.exceptions()[-2]["First reading"].startswith("\t") or
                                [e for e in self.exceptions() if e["Value"] == "Supplier"][0]["First reading"].startswith("\t"))
                self.invoice["values"]["supplier"].update(state="Sure", reasons=[])

    def test_no_formula_starts_where_the_separator_is_a_semicolon(self):
        """Some countries' Excel splits a CSV on semicolons, whatever the quotes say after a comma."""
        for planted in ("Mill;=1+1;x", 'Mill;"=1+1";x', "Mill; ;  @SUM(A1)", "Mill;＝1+1", ";-2+3"):
            self.invoice["values"]["supplier"].update(first=planted, second=planted)
            text = zipfile.ZipFile(io.BytesIO(self.e.csv(self.file, TYPES, MADE))).read("values-invoice.csv").decode("utf-8-sig")
            for line in csv.reader(io.StringIO(text, newline=""), delimiter=";"):
                for got in line:
                    self.assertNotRegex(got, r'^[ "]*[=+\-@＝]', planted)

    def test_a_negative_amount_is_not_taken_for_a_formula(self):
        self.assertEqual(self.row("Amount", "rows-bank_statement.csv", 3), "-250.00")

    def test_no_formula_part_exists(self):
        z = zipfile.ZipFile(io.BytesIO(self.e.excel(self.file, TYPES, MADE)))
        self.assertFalse([n for n in z.namelist() if re.search(rb"<f[ >]", z.read(n))])

    def test_awkward_text_survives(self):
        for text in ('Tom & "Jerry" <Ltd>', "007", "漢字 é 😀", "_x0041_ plain", " two  spaces "):
            with self.subTest(text=text):
                self.invoice["values"]["supplier"].update(first=text, second=text)
                shown = self.excel_cell("Values", "Invoice", "Supplier")[0][1]
                self.assertEqual(re.sub(r"_x([0-9A-F]{4})_", lambda m: chr(int(m[1], 16)), shown), text)
                self.assertEqual(self.row("Supplier"), text)
                self.assertEqual(self.data()["documents"][3]["values"]["supplier"]["value"], text)

    def test_characters_excel_refuses_are_dropped(self):
        self.invoice["values"]["supplier"].update(first="Mill\x00\x0b\ud800\uffff One\r\nTwo", second="x")
        self.invoice["values"]["supplier"]["answer"] = answer("accept", "Mill\x00\x0b\ud800\uffff One\r\nTwo")
        self.assertEqual(self.excel_cell("Values", "Invoice", "Supplier")[0][1], "Mill One Two")
        self.assertEqual(self.data()["documents"][3]["values"]["supplier"]["value"], "Mill One\nTwo")

    def test_text_over_excels_limit_is_cut_and_says_so(self):
        long = "é😀" * 20000
        self.invoice["values"]["supplier"].update(first=long, second=long)
        shown = self.excel_cell("Values", "Invoice", "Supplier")[0][1]
        self.assertLessEqual(len(shown.encode("utf-16-le")) // 2, 32767)
        self.assertTrue(shown.endswith(" [cut, full text in the JSON file]"))
        self.assertEqual(self.data()["documents"][3]["values"]["supplier"]["value"], long)

    # ---- the Excel file holds together

    def test_the_excel_parts_hold_together(self):
        raw = self.e.excel(self.file, TYPES, MADE)
        z = zipfile.ZipFile(io.BytesIO(raw))
        self.assertIsNone(z.testzip())
        names = set(z.namelist())
        for name in names:
            ElementTree.fromstring(z.read(name))
        kinds = ElementTree.fromstring(z.read("[Content_Types].xml"))
        for part in kinds.iterfind("{*}Override"):
            self.assertIn(part.get("PartName")[1:], names)
        listed = {p.get("PartName")[1:] for p in kinds.iterfind("{*}Override")}
        self.assertFalse([n for n in names if n.endswith(".xml") and n != "[Content_Types].xml" and n not in listed])
        for rel in (n for n in names if n.endswith(".rels")):
            home = Path(rel).parent.parent
            for link in ElementTree.fromstring(z.read(rel)):
                parts = []
                for bit in (home / link.get("Target")).parts:
                    parts.pop() if bit == ".." else parts.append(bit)
                self.assertIn("/".join(parts), names)
        sheets, notes = self.sheets()
        for sheet, marked in notes.items():
            for row, column in marked:
                self.assertTrue(column >= len(sheets[sheet][row]) or sheets[sheet][row][column] is None)

    def test_the_book_has_a_view_so_that_excel_can_print_it(self):
        root = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(self.e.excel(self.file, TYPES, MADE))).read("xl/workbook.xml"))
        self.assertEqual([part.tag.split("}")[1] for part in root], ["bookViews", "sheets"])
        self.assertEqual(len(root[0]), 1)

    def test_every_note_is_inside_the_blocks_its_sheet_declares(self):
        row = self.statement["rows"][0]
        for got in row.values():
            got.update(state="Needs a check", reasons=["quality"])
        doubtful = copy.deepcopy(self.invoice)
        for got in doubtful["values"].values():
            got.update(state="Needs a check", reasons=["quality"])
        for rows, invoices in ((255, 0), (256, 0), (300, 0), (600, 150)):
            self.statement["rows"] = [copy.deepcopy(row) for _ in range(rows)]
            self.file["documents"][4:] = [doubtful] * invoices
            z, used = zipfile.ZipFile(io.BytesIO(self.e.excel(self.file, TYPES, MADE))), []
            for name in sorted(n for n in z.namelist() if n.endswith(".vml")):
                drawn = z.read(name).decode()
                blocks = [int(n) for n in re.search(r'<o:idmap [^>]*data="([\d,]+)"', drawn)[1].split(",")]
                ids = [int(n) for n in re.findall(r'id="_x0000_s(\d+)"', drawn)]
                self.assertEqual({n // 1024 for n in ids} - set(blocks), set())
                self.assertEqual(len(ids), len(set(ids)))
                used += blocks
            self.assertEqual(len(used), len(set(used)), "two sheets share a block")

    def test_the_states_sheet_has_every_value(self):
        cells = sum(len(d["values"]) + sum(len(r) for r in d["rows"]) for d in self.file["documents"])
        got = self.tables()["states.csv"]
        self.assertEqual(len(got) - 1, cells)
        self.assertIn(["Barrowquay Bakery", "invoice-october.pdf", "Invoice", "", "Invoice number", "Needs a check", "second_differs"], got)

    def test_every_reason_code_has_words(self):
        code = (ROOT / "doc_extract" / "checks.py").read_text()
        raised = set(re.findall(r'(?:append\(|\[)"([a-z_]+)"[\])]', code)) - {"rows", "values", "checks", "words", "value", "page", "row", "at", "in_rows"}
        self.assertLessEqual({"sum", "date_order", "second_differs", "shape", "unconfirmed", "rows_differ"}, raised)
        self.assertLessEqual(raised - {"date_pairs", "file_tolerance", "spot_check_one_in", "reasons", "state", "start", "end"},
                             set(WORDS["reasons"]))

    def test_the_input_is_left_alone_and_the_same_input_gives_the_same_file(self):
        before = copy.deepcopy(self.file)
        one, two = (self.e.excel(self.file, TYPES, MADE) for _ in range(2))
        self.assertEqual(one, two)
        self.assertEqual(self.file, before)

    def test_an_empty_file_still_opens(self):
        self.file["documents"] = []
        self.assertEqual(list(self.sheets()[0]), ["Values", "Rows", "Exceptions", "States"])
        self.assertEqual(self.data()["documents"], [])


class Labels(unittest.TestCase):
    def load(self, text):
        path = Path(tempfile.mkdtemp()) / "t.toml"
        path.write_text(text)
        return CHECKS.load_type(path)

    def test_types_that_would_lose_a_column_are_refused(self):
        base = 'name = "T"\n[values]\na_b = "text"\nc = "text"\n'
        self.assertEqual(self.load(base + '[labels]\nc = "Sea"\n')["labels"], {"c": "Sea"})
        for wrong in ('[labels]\nd = "Dee"\n', '[labels]\nc = "A b"\n', '[labels]\nc = " "\n', '[labels]\nc = 5\n'):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.load(base + wrong)
        for column in ("file", "document", "still_to_check"):  # our own headings
            for part in ("[values]\n", "[values]\na = \"text\"\n[rows]\n"):
                with self.subTest(column=column), self.assertRaises(ValueError):
                    self.load(f'name = "T"\n{part}{column} = "text"\n')
        with self.assertRaises(ValueError):
            self.load('name = "T"\n[values]\na = "text"\n[rows]\nrow = "text"\n')
        self.load('name = "T"\n[values]\nrow = "text"\n')
        for name in ("", 'name = " "\n', "name = 5\n"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.load(name + '[values]\na = "text"\n')
        with self.assertRaises(ValueError):  # JavaScript puts names made of digits first
            self.load('name = "T"\n[values]\na = "text"\n2024 = "text"\n')


class SameInTheBrowser(unittest.TestCase):
    """web/export.js gives the same bytes as doc_extract/export.py."""

    def setUp(self):
        self.e = importlib.import_module("doc_extract.export")
        self.assertIsNotNone(shutil.which("node"), "Node is needed to compare the two exporters")

    def when(self, n):
        return MADE if n == 0 else f"20{30 + n % 60}-0{1 + n % 9}-1{n % 10}T1{n % 10}:{n % 60:02}:{(n * 7) % 60:02}Z"

    def both(self, files):
        """(Python's three files, the browser code's three files) for each loan file."""
        jobs = [{"file": file, "made": self.when(n)} for n, file in enumerate(files)]
        run = subprocess.run(["node", str(ROOT / "tests" / "export_run.mjs")], capture_output=True, text=True,
                             input=json.dumps({"jobs": jobs, "types": TYPES, "words": WORDS}))
        self.assertEqual(run.returncode, 0, run.stderr[-600:])
        for n, (file, theirs) in enumerate(zip(files, json.loads(run.stdout), strict=True)):
            ours = []
            for make in (self.e.excel, self.e.csv, self.e.json):
                try:
                    ours.append(make(file, TYPES, self.when(n)))
                except ValueError:
                    ours.append("refused")
            yield ours, [t if t == "refused" else base64.b64decode(t) for t in theirs]

    def compare(self, files):
        seen = {"made": 0, "refused": 0}
        for n, (ours, theirs) in enumerate(self.both(files)):
            for kind, a, b in zip(("excel", "csv", "json"), ours, theirs):
                self.assertTrue(a == b, f"file {n}, {kind}: Python and the browser differ")
                seen["refused" if a == "refused" else "made"] += 1
        return seen

    def test_the_example_file(self):
        unknown = bakery()
        unknown["documents"].append({"name": "scan.jpg", "type": None, "questions": [
            {"label": "Document type", "reasons": ["type_unknown"], "answer": {"says": "Set aside", "by": "You", "at": MADE}}]})
        zero = bakery()
        zero["documents"][3]["values"]["tax"].update(first="0.00", second="0.00", state="Sure", reasons=[], answer=answer("correct", "-0"))
        self.assertEqual(self.compare([bakery(), unknown, zero, {"name": "None", "documents": []}]), {"made": 12, "refused": 0})
        self.assertNotIn(b"Corrected", self.e.json(zero, TYPES, MADE))

    def test_dates_and_a_big_file(self):
        files = [bakery() for _ in range(12)]
        for file, typed in zip(files, ("3/4/2026", "13/11/2026", "11.13.2026", "5-5-2026", "31/02/2026", "1/2.2026", "1 Jan 0000",
                                       "1/1/0000", "13/13/2026", "\u00a013/11/2026", "13/11/2026\u3000", "\u2007 13.11.2026")):
            file["documents"][3]["values"]["due_date"]["answer"] = answer("correct", typed)
        big = bakery()
        for got in big["documents"][3]["values"].values():
            got.update(state="Needs a check", reasons=["quality"], spot=False)
        big["documents"] += big["documents"][3:] * 150
        self.assertEqual(self.compare([*files, big]), {"made": 39, "refused": 0})

    def test_many_awkward_files(self):
        dice = random.Random(6)
        texts = ["", " ", "=1+1", "-250.00", "-", "$1,234.50", "-$5", "1,23", "0007", "-0.00", "1234567890123", "0.125", "٢٩", "١٤ Oct 2026",
                 "2026-10-14", "2026-1-5", "5 nov 2026", "Nov 5, 2026", "May 5,2026", "31 Feb 2026", "29 Feb 1900", "1900-02-28",
                 "1900-03-01", "0000-01-01", "9999-12-31", "14/10/2026", "10.14.2026", "3-4-2026", "5/5/2026", "31/02/2026", "13/13/2026", "a;=1", "a; \"@b", "186500", "05-Nov-2026", "5 November 2026", "_x0041_", "_xZZZZ_", "a\tb", "a\r\nb",
                 "a\x85b", "\x1c5\x1f", "\ufeff5", "\u00a05\u2028", "\u200b5", "😀" * 9, "é&<>\"'", "a;b,c", "\x7f\x80", "constructor",
                 "x" * 40000, "😀" * 17000, "5.", ".5", "1e5", "+5", "İstanbul", "5\n", "\ufffe", "2026-13-05",
                 "2026-10-00", "\udc00x", "\ud83d", "0", "-0", "290.0", "290.00"]

        def some():
            return dice.choice([None, dice.choice(texts), dice.choice(texts) + dice.choice(texts)])

        def cell_of():
            got = {"state": dice.choice(["Sure", "Sure", "Needs a check", "Blank"]), "first": some(), "second": some(),
                   "reasons": dice.sample(list(WORDS["reasons"]) + ["a_new_code"], dice.randint(0, 3))}
            if dice.random() < .15:
                got["reasons"] = dice.choice([["row_missing"], ["row_twice"]])
            if dice.random() < .2:
                got["spot"] = True
            if dice.random() < .2:
                got["other"] = {"with": dice.choice(list(TYPES)), "found": some()}
            if dice.random() < .3:
                action = dice.choice(["accept", "correct", "none", "cant"])
                value = None if action in ("none", "cant") else dice.choice([t for t in texts if t.isprintable() and t.strip()])
                if value and got["first"] and dice.random() < .5:  # the same value, written another way
                    value = dice.choice([" {}", "{}\x85", "\u3000{}\ufeff", "{}.00", "${}", "-{}", "{} "]).format(got["first"])
                    value = value if value.strip("\0\x1c\x85\ufeff\u200b\ufffe\udc00\ud83d \u3000\n") else "x"
                got["answer"] = {"action": action, "value": value, "by": some(), "at": dice.choice([MADE, None, "yesterday", "2026-12-23T09:30:00.123Z"])}
            return got

        def one():
            documents = []
            for _ in range(dice.randint(0, 4)):
                name = dice.choice([*TYPES, None])
                kind = TYPES.get(name, {"values": {}, "rows": {}})
                documents.append({
                    "name": dice.choice(texts), "type": name, "flags": dice.sample(["rows_differ", "new"], dice.randint(0, 2)),
                    "values": {c: cell_of() for c in kind["values"]},
                    "rows": [{c: cell_of() for c in kind["rows"]} for _ in range(dice.randint(0, 3) if kind["rows"] else 0)],
                    "questions": [{"label": some() or "Q", "row": dice.choice([None, 2]), "first": some(), "second": some(), "reasons": [dice.choice(["row_twice", "row_missing"])],
                                   "answer": dice.choice([None, {"says": "Row kept", "value": some(), "by": "You", "at": MADE}])}
                                  for _ in range(dice.randint(0, 2))]})
            return {"name": dice.choice(texts), "documents": documents}

        seen = self.compare([one() for _ in range(150)])
        self.assertGreater(seen["made"], 400)
        broken = bakery()
        broken["documents"][3]["values"]["tax"]["answer"] = answer("none", "5")
        self.assertEqual(self.compare([broken]), {"made": 0, "refused": 3})


if __name__ == "__main__":
    unittest.main()
