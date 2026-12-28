"""SPEC section 5: how a value becomes Sure, Needs a check or Blank.

Run: python3 -m unittest discover -s tests

What the code must offer, in doc_extract/checks.py:
  load_type(path)                      one settings file (TOML) for one document type
  check_document(kind, first, second=None, source=None, poor_pages=(), date_order=None)
      date_order: "day first" or "month first", the client's own setting
      -> {"values": {column: result}, "rows": [{column: result}], "flags": [code]}
      result = {"state": "Sure" | "Needs a check" | "Blank", "reasons": [code],
                "first": text, "second": text, "offer": the value Accept saves, or None}
  compare_file(form, payslip, statement, tolerance=0.05) -> {form column: {"with": type, "found": text}}
  pick_spot_checks(checked, seed, one_in=20) -> [("values", column) or ("rows", row, column)]
Reason codes: not_on_page, shape, sum, second_differs, quality, date_order, words_differ, unconfirmed. Document flags: rows_differ.
A row only one reading found, or one reading has twice, is a question; figures of a sum that hangs on it wait (row_open).
"""
import copy
import importlib
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from samples import (COLUMNS, FORM, INVOICE, PAYSLIP, ROOT, STATEMENT, cell, changed, purchase_order_file, reading,
                     source_of)


class Rules(unittest.TestCase):
    def setUp(self):
        self.c = importlib.import_module("doc_extract.checks")

    def kind(self, name):
        return self.c.load_type(ROOT / "config" / "types" / f"{name}.toml")

    def check(self, name, first, second=None, **more):
        return self.c.check_document(self.kind(name), first, second, **more)

    def state(self, result, column, row=None):
        return (result["values"] if row is None else result["rows"][row])[column]["state"]

    def reasons(self, result, column, row=None):
        return (result["values"] if row is None else result["rows"][row])[column]["reasons"]

    def flagged(self, result):
        single = {k for k, v in result["values"].items() if v["state"] == "Needs a check"}
        return single | {(i, k) for i, r in enumerate(result["rows"]) for k, v in r.items()
                         if v["state"] == "Needs a check"}


class Types(Rules):
    def test_four_types_hold_exactly_the_agreed_columns(self):
        for name, (values, rows) in COLUMNS.items():
            with self.subTest(type=name):
                kind = self.kind(name)
                self.assertEqual(sorted(kind["values"]), sorted(values))
                self.assertEqual(sorted(kind.get("rows", {})), sorted(rows))

    def test_a_fifth_type_needs_a_settings_file_and_no_code(self):
        kind = self.c.load_type(purchase_order_file())
        order = reading({"buyer": "Barrowquay Bakery", "order_number": "PO-118", "order_date": "2026-10-05",
                         "goods": "60.00", "delivery": "5.00", "total": "65.00"},
                        [{"item": "Trays", "quantity": "12", "unit_price": "5.00", "line_total": "60.00"}])
        good = self.c.check_document(kind, order)
        self.assertEqual(good["values"]["total"]["state"], "Sure")
        self.assertEqual(good["rows"][0]["line_total"]["state"], "Sure")
        bad = self.c.check_document(kind, changed(order, total="66.00"))
        self.assertEqual(bad["values"]["total"]["state"], "Needs a check")


    def test_the_order_of_sums_in_a_settings_file_does_not_matter(self):
        path = purchase_order_file()
        head, *sums = path.read_text().split("[[sums]]")
        path.write_text(head + "".join("[[sums]]" + block for block in reversed(sums)))
        order = reading({"buyer": "B", "order_number": "1", "order_date": "2026-10-05", "goods": "60.00",
                         "delivery": "5.00", "total": "65.00"},
                        [{"item": "Trays", "quantity": "12", "unit_price": "5.00", "line_total": "50.00"}])
        got = self.c.check_document(self.c.load_type(path), order, order)
        self.assertEqual(got["values"]["goods"]["state"], "Sure")  # the broken line explains the gap

    def test_a_settings_file_with_a_mistake_is_refused(self):
        good = purchase_order_file().read_text()
        for wrong in (good.replace('"total = goods + delivery"', '"total = goods + postage"'),
                      good.replace('buyer = "text"', 'buyer = "words"'),
                      good.replace('values = "total', 'valves = "total')):
            path = purchase_order_file()
            path.write_text(wrong)
            with self.subTest(wrong=wrong[-60:]), self.assertRaises(ValueError):
                self.c.load_type(path)


class Confirming(Rules):
    def test_a_scan_with_two_matching_readings_is_sure(self):
        self.assertEqual(self.flagged(self.check("application_form", FORM, FORM)), set())

    def test_readings_match_after_tidying(self):
        other = changed(FORM, amount_asked="40000.00", business_name="BARROWQUAY  BAKERY")
        self.assertEqual(self.flagged(self.check("application_form", FORM, other)), set())

    def test_a_column_the_reader_left_out_is_blank(self):
        short = {"values": {k: v for k, v in FORM["values"].items() if k != "purpose"}, "rows": []}
        got = self.check("application_form", short, short)["values"]["purpose"]
        self.assertEqual((got["state"], got["first"]), ("Blank", None))

    def test_two_different_unreadable_texts_do_not_match(self):
        got = self.check("application_form", changed(FORM, yearly_sales="18G,500"),
                         changed(FORM, yearly_sales="1BG,500"))["values"]["yearly_sales"]
        self.assertEqual(sorted(got["reasons"]), ["second_differs", "shape"])

    def test_a_dollar_sign_is_part_of_an_amount_not_a_mistake(self):
        dollars = changed(FORM, yearly_sales="$186,500")
        self.assertEqual(self.flagged(self.check("application_form", dollars, FORM)), set())

    def test_names_must_match_in_full(self):
        other = changed(FORM, contact_name="Odile Tennik")
        self.assertEqual(self.flagged(self.check("application_form", FORM, other)), {"contact_name"})

    def test_letter_o_and_zero_are_different(self):
        result = self.check("invoice", INVOICE, changed(INVOICE, invoice_number="LM-2O417"))
        self.assertEqual(self.reasons(result, "invoice_number"), ["second_differs"])

    def test_a_scan_with_nothing_to_confirm_it_needs_a_check(self):
        result = self.check("application_form", FORM)
        self.assertEqual(self.flagged(result), set(FORM["values"]))
        self.assertEqual(self.reasons(result, "term_months"), ["unconfirmed"])

    def test_when_the_second_reader_fails_a_sum_still_confirms_its_own_values_only(self):
        result = self.check("payslip", PAYSLIP, None)
        for column in ("gross_pay", "total_deductions", "net_pay"):
            self.assertEqual(self.state(result, column), "Sure", column)
        self.assertEqual(self.reasons(result, "employer"), ["unconfirmed"])

    def test_a_digital_value_found_on_the_page_is_sure_without_a_second_reading(self):
        self.assertEqual(self.flagged(self.check("application_form", FORM, source=source_of(FORM))), set())


class Found(Rules):
    def test_words_that_are_not_on_the_page_are_flagged_even_if_both_readers_agree(self):
        source = source_of(changed(FORM, term_months="48"))
        result = self.check("application_form", FORM, FORM, source=source)
        self.assertEqual(self.reasons(result, "term_months"), ["not_on_page"])

    def test_hidden_words_do_not_count(self):
        shown = source_of(changed(FORM, amount_asked="4,000"), hidden="40,000")
        result = self.check("application_form", FORM, FORM, source=shown)
        self.assertEqual(self.reasons(result, "amount_asked"), ["not_on_page"])

    def test_a_number_inside_a_longer_number_does_not_count(self):
        for shown in ("1,250", "250.75", "2501"):
            with self.subTest(shown=shown):
                source = source_of(changed(FORM, monthly_loan_payments=shown))
                self.assertEqual(self.reasons(self.check("application_form", FORM, FORM, source=source),
                                              "monthly_loan_payments"), ["not_on_page"])

    def test_the_value_must_be_what_its_own_words_say(self):
        read = changed(FORM, yearly_sales=cell("168,500", "186,500"))
        result = self.check("application_form", read, source=source_of(FORM))
        self.assertEqual(self.reasons(result, "yearly_sales"), ["not_on_page"])


    def test_a_currency_sign_before_the_number_is_fine(self):
        source = source_of(changed(FORM, yearly_sales="$186,500"))
        self.assertEqual(self.flagged(self.check("application_form", FORM, source=source)), set())


class Shape(Rules):
    def test_a_date_that_is_not_a_date(self):
        bad = changed(FORM, date="2026-02-30")
        self.assertEqual(self.reasons(self.check("application_form", bad, bad), "date"), ["shape"])

    def test_an_amount_that_is_not_an_amount(self):
        bad = changed(FORM, yearly_sales="18G,500")
        self.assertEqual(self.reasons(self.check("application_form", bad, bad), "yearly_sales"), ["shape"])

    def test_due_before_the_invoice_date_flags_both(self):
        bad = changed(INVOICE, due_date="2026-10-13")
        self.assertEqual(self.flagged(self.check("invoice", bad, bad)), {"invoice_date", "due_date"})

    def test_due_on_the_invoice_date_is_fine(self):
        same = changed(INVOICE, due_date="2026-10-14")
        self.assertEqual(self.flagged(self.check("invoice", same, same)), set())


class UnclearDates(Rules):
    """03/04/2026 is 4 March month first, 3 April day first. MARCH and APRIL are the two ways to read it."""
    MARCH, APRIL = cell("2026-03-04", "03/04/2026"), cell("2026-04-03", "03/04/2026")

    def form(self, date, second=None, **more):
        second = changed(FORM, date=second or date)
        return self.check("application_form", changed(FORM, date=date), second, **more)["values"]["date"]

    def test_nothing_settles_it_so_a_person_does_even_when_the_readers_agree(self):
        for date in (self.MARCH, cell("2026-03-04", "03.04.2026"), cell("2026-03-04", "3-4-2026")):
            with self.subTest(words=date["words"]):
                got = self.form(date)
                self.assertEqual((got["state"], got["reasons"]), ("Needs a check", ["date_order"]))

    def test_the_client_sets_the_order_in_the_settings_file(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "settings.toml"
            settings.write_text('[checks]\ndate_order = "month first"\n')
            with mock.patch.object(self.c, "SETTINGS", settings):
                got = self.form(self.MARCH)
                passed_in = self.form(self.APRIL, date_order="day first")
        self.assertEqual((got["state"], passed_in["state"]), ("Sure", "Sure"))

    def test_the_demo_leaves_the_order_unset(self):
        with open(self.c.SETTINGS, "rb") as handle:
            self.assertEqual(tomllib.load(handle)["checks"]["date_order"], "")

    def test_being_on_the_page_does_not_settle_it(self):
        read = changed(FORM, date=self.MARCH)
        got = self.check("application_form", read, source=source_of(read))["values"]["date"]
        self.assertEqual(got["reasons"], ["date_order"])

    def test_dates_that_are_never_unclear(self):
        for value, words in (("2026-03-04", "4 March 2026"), ("2026-03-04", "2026-03-04"),
                             ("2026-04-04", "04/04/2026"), ("2026-04-25", "25/04/2026"),
                             ("2026-04-25", "04/25/2026")):
            with self.subTest(words=words):
                self.assertEqual(self.form(cell(value, words))["state"], "Sure")

    def test_the_clients_setting_decides_whatever_the_readers_guessed(self):
        for order, right in (("month first", "2026-03-04"), ("day first", "2026-04-03")):
            for first, second in ((self.MARCH, self.MARCH), (self.APRIL, self.APRIL), (self.MARCH, self.APRIL)):
                with self.subTest(order=order, first=first["value"], second=second["value"]):
                    got = self.form(first, second, date_order=order)
                    self.assertEqual((got["state"], got["first"], got["offer"]), ("Sure", right, right))

    def slip(self, start, end, **more):
        read = changed(PAYSLIP, period_start=start, period_end=end)
        return self.check("payslip", read, read, **more)["values"]["period_start"]

    def test_a_clear_date_in_the_same_document_settles_it_before_the_setting(self):
        for order in (None, "month first"):
            got = self.slip(self.MARCH, cell("2026-04-25", "25/04/2026"), date_order=order)
            self.assertEqual((got["state"], got["first"]), ("Sure", "2026-04-03"))
        got = self.slip(self.APRIL, cell("2026-04-25", "04/25/2026"), date_order="day first")
        self.assertEqual((got["state"], got["first"]), ("Sure", "2026-03-04"))

    def test_a_clear_date_in_a_table_row_counts(self):
        read = changed(STATEMENT, period_start=self.MARCH)
        read = changed(read, row=2, date=cell("2026-04-16", "16/04/2026"))
        got = self.check("bank_statement", read, read)["values"]["period_start"]
        self.assertEqual((got["state"], got["first"]), ("Sure", "2026-04-03"))

    def test_a_month_name_settles_nothing(self):
        self.assertEqual(self.slip(self.MARCH, cell("2026-04-25", "25 Apr 2026"))["reasons"], ["date_order"])

    def test_clues_that_disagree_go_to_a_person_even_with_a_setting(self):
        read = changed(PAYSLIP, period_start=self.MARCH, period_end=cell("2026-04-25", "25/04/2026"),
                       pay_date=cell("2026-04-28", "04/28/2026"))
        got = self.check("payslip", read, read, date_order="day first")["values"]["period_start"]
        self.assertEqual(got["reasons"], ["date_order"])

    def test_a_due_date_cannot_fall_before_the_invoice_date(self):
        # Month first the due date is 4 March, before the invoice; day first it is 3 April.
        read = changed(INVOICE, invoice_date=cell("2026-03-20", "20 Mar 2026"), due_date=self.MARCH)
        for order in (None, "month first"):
            got = self.check("invoice", read, read, date_order=order)["values"]["due_date"]
            self.assertEqual((got["state"], got["first"]), ("Sure", "2026-04-03"))

    def test_a_date_quoted_as_part_of_a_range_never_lets_the_other_order_win(self):
        # Pay date day first, the period month first. The second reader quotes the period as one range.
        first = changed(PAYSLIP, pay_date=cell("2026-07-26", "26.07.2026"), period_start=cell("2026-07-01", "07.01.2026"),
                        period_end=cell("2026-07-31", "07.31.2026"))
        span = "From 07.01.2026 To 07.31.2026"
        second = changed(first, period_start=cell("2026-07-01", span), period_end=cell("2026-07-31", span))
        got = self.check("payslip", first, second)["values"]["period_start"]
        self.assertEqual((got["state"], got["first"], got["offer"]), ("Needs a check", "2026-07-01", "2026-07-01"))
        self.assertIn("date_order", got["reasons"])

    def test_a_digital_document_with_numeric_dates_is_found_on_the_page(self):
        for date, order in ((cell("2026-04-25", "25/04/2026"), None), (self.MARCH, "month first")):
            with self.subTest(words=date["words"]):
                read = changed(FORM, date=date)
                got = self.check("application_form", read, source=source_of(read), date_order=order)
                self.assertEqual(got["values"]["date"]["reasons"], [])
                self.assertEqual(got["values"]["date"]["state"], "Sure")

    def test_a_two_digit_year_or_a_label_in_the_words_does_not_hide_it(self):
        for words in ("03/04/26", "Date: 03/04/2026.", "(3.4.2026)"):
            with self.subTest(words=words):
                self.assertEqual(self.form(cell("2026-03-04", words))["reasons"], ["date_order"])

    def test_month_first_with_a_month_name_is_clear(self):
        read = changed(FORM, date=cell("2026-03-04", "March 4, 2026"))
        got = self.check("application_form", read, source=source_of(read))["values"]["date"]
        self.assertEqual(got["state"], "Sure")

    def test_a_value_that_is_neither_way_of_reading_its_words(self):
        got = self.form(cell("2026-05-25", "25/04/2026"))
        self.assertEqual((got["state"], got["reasons"]), ("Needs a check", ["words_differ"]))

    def test_two_guesses_at_an_unclear_date_are_one_doubt(self):
        self.assertEqual(self.form(self.MARCH, self.APRIL)["reasons"], ["date_order"])

    def test_two_dates_in_the_words_are_never_guessed(self):
        both = cell("2026-03-04", "03/04/2026 to 02/05/2026")
        self.assertEqual(self.form(both, date_order="month first")["reasons"], ["date_order"])

    def test_a_date_that_does_not_exist(self):
        self.assertEqual(self.form(cell("2026-03-02", "30/02/2026"))["reasons"], ["shape"])

    def test_a_due_date_clue_the_readers_disagree_on_settles_nothing(self):
        first = changed(INVOICE, invoice_date=cell("2026-03-20", "20 Mar 2026"), due_date=self.MARCH)
        second = changed(first, due_date=cell("2026-04-08", "08/04/2026"))
        got = self.check("invoice", first, second)["values"]["due_date"]
        self.assertIn("date_order", got["reasons"])

    def test_a_clue_the_readers_disagree_on_settles_nothing(self):
        first = changed(PAYSLIP, period_start=self.MARCH, period_end=cell("2026-04-25", "25/04/2026"))
        second = changed(first, period_end=cell("2026-04-23", "23/04/2026"))
        got = self.check("payslip", first, second)["values"]["period_start"]
        self.assertEqual(got["reasons"], ["date_order"])

    def test_a_due_date_that_fits_both_ways_settles_nothing(self):
        read = changed(INVOICE, invoice_date=cell("2026-02-20", "20 Feb 2026"), due_date=self.MARCH)
        self.assertEqual(self.check("invoice", read, read)["values"]["due_date"]["reasons"], ["date_order"])


class Sums(Rules):
    def test_good_documents_pass(self):
        for name, read in (("invoice", INVOICE), ("bank_statement", STATEMENT), ("payslip", PAYSLIP)):
            with self.subTest(type=name):
                self.assertEqual(self.flagged(self.check(name, read, read)), set())

    def test_a_failed_payslip_sum_flags_every_value_in_it(self):
        bad = changed(PAYSLIP, net_pay="2,387.60")
        self.assertEqual(self.flagged(self.check("payslip", bad, bad)), {"gross_pay", "total_deductions", "net_pay"})

    def test_when_the_other_reading_makes_the_sum_work_only_the_differing_value_is_flagged(self):
        result = self.check("payslip", changed(PAYSLIP, net_pay="2,387.60"), PAYSLIP)
        self.assertEqual(self.flagged(result), {"net_pay"})
        self.assertEqual(sorted(self.reasons(result, "net_pay")), ["second_differs", "sum"])

    def test_a_broken_invoice_line_is_named_and_the_other_line_is_not(self):
        bad = changed(INVOICE, row=0, quantity="9")
        self.assertEqual(self.flagged(self.check("invoice", bad, bad)),
                         {(0, "quantity"), (0, "unit_price"), (0, "line_total")})

    def test_a_wrong_line_total_is_named_and_the_sum_of_lines_blames_nothing_else(self):
        bad = changed(INVOICE, row=0, line_total="186.00")
        self.assertEqual(self.flagged(self.check("invoice", bad, bad)),
                         {(0, "quantity"), (0, "unit_price"), (0, "line_total")})

    def test_lines_that_each_work_but_do_not_reach_the_subtotal(self):
        bad = changed(INVOICE, subtotal="280.00", total="309.00")
        self.assertEqual(self.flagged(self.check("invoice", bad, bad)),
                         {"subtotal", (0, "line_total"), (1, "line_total")})

    def test_a_broken_line_that_does_not_explain_the_gap_excuses_nothing(self):
        bad = changed(changed(INVOICE, row=0, quantity="9"), subtotal="280.00", total="309.00")
        self.assertEqual(self.flagged(self.check("invoice", bad, bad)), {
            "subtotal", (0, "quantity"), (0, "unit_price"), (0, "line_total"), (1, "line_total")})

    def test_line_totals_round_to_the_cent(self):
        ok = reading({**INVOICE["values"], "subtotal": "10.01", "tax": "0.00", "total": "10.01"},
                     [{"item": "Twine", "quantity": "2.5", "unit_price": "4.005", "line_total": "10.01"}])
        self.assertEqual(self.flagged(self.check("invoice", ok, ok)), set())

    def test_a_wrong_amount_in_a_statement_flags_its_own_row(self):
        bad = changed(STATEMENT, row=1, amount="-210.00")
        self.assertEqual(self.flagged(self.check("bank_statement", bad, bad)), {(1, "amount"), (1, "balance")})

    def test_a_wrong_first_row_also_flags_the_opening_balance(self):
        bad = changed(STATEMENT, opening_balance="1,100.00")
        self.assertEqual(self.flagged(self.check("bank_statement", bad, bad)),
                         {"opening_balance", (0, "amount"), (0, "balance")})

    def test_a_wrong_closing_balance_is_flagged_with_the_last_balance(self):
        bad = changed(STATEMENT, closing_balance="1,380.00")
        self.assertEqual(self.flagged(self.check("bank_statement", bad, bad)), {"closing_balance", (3, "balance")})

    def test_a_missing_row_shows_at_the_next_row(self):
        bad = reading(STATEMENT["values"], [r for i, r in enumerate(STATEMENT["rows"]) if i != 1])
        self.assertEqual(self.flagged(self.check("bank_statement", bad, bad)), {(1, "amount"), (1, "balance")})

    def test_extra_rows_that_cancel_out_are_still_asked_about(self):
        extra = [{"date": "2026-10-03", "description": "Refund", "amount": "50.00", "balance": "1,550.00"},
                 {"date": "2026-10-04", "description": "Refund returned", "amount": "-50.00", "balance": "1,500.00"}]
        full = reading(STATEMENT["values"], STATEMENT["rows"][:1] + extra + STATEMENT["rows"][1:])
        uneven = self.check("bank_statement", STATEMENT, full)
        self.assertEqual([(q["reading"], q["at"], q["cells"]["description"]) for q in uneven["questions"]],
                         [("second", 1, "Refund"), ("second", 1, "Refund returned")])
        self.assertEqual((uneven["flags"], self.flagged(uneven), len(uneven["rows"])), ([], set(), 4))
        self.assertEqual(self.check("bank_statement", STATEMENT, STATEMENT)["questions"], [])

    def test_a_sum_does_not_apply_when_one_of_its_values_is_blank(self):
        gap = changed(PAYSLIP, total_deductions=cell(None))
        result = self.check("payslip", gap)
        self.assertEqual(self.reasons(result, "net_pay"), ["unconfirmed"])


class RowQuestions(Rules):
    """A table row that only one reader found, or read twice, is asked about before the other figures of that table
    (SPEC section 5). The second reading has as many rows as it found."""

    def invoice(self, *rows, **values):
        lines = {"flour": INVOICE["rows"][0], "rye": INVOICE["rows"][1]}
        return reading({**INVOICE["values"], **{k: cell(v) for k, v in values.items()}}, [lines[name] for name in rows])

    def asked(self, result):
        return [(q["reading"], q["twice"], q["at"], q["in_rows"], q["cells"]["item"][:3]) for q in result["questions"]]

    def test_a_row_only_the_first_reading_found_waits_outside_the_table(self):
        got = self.check("invoice", self.invoice("flour", "rye"), self.invoice("flour"))
        self.assertEqual(self.asked(got), [("first", False, 1, False, "Rye")])
        self.assertEqual((len(got["rows"]), got["flags"]), (1, []))
        self.assertEqual(self.flagged(got), {"subtotal", (0, "line_total")})
        self.assertEqual(self.reasons(got, "subtotal"), ["row_open"])
        self.assertEqual(self.state(got, "item", 0), "Sure")

    def test_a_row_only_the_second_reading_found(self):
        got = self.check("invoice", self.invoice("flour"), self.invoice("flour", "rye"))
        self.assertEqual(self.asked(got), [("second", False, 1, False, "Rye")])
        self.assertEqual(self.flagged(got), {"subtotal", (0, "line_total")})

    def test_a_missing_first_row_is_put_back_at_the_top(self):
        got = self.check("invoice", self.invoice("flour", "rye"), self.invoice("rye"))
        self.assertEqual(self.asked(got), [("first", False, 0, False, "Str")])

    def test_a_row_the_first_reading_has_twice_stays_in_the_table_until_answered(self):
        got = self.check("invoice", self.invoice("flour", "rye", "rye"), self.invoice("flour", "rye"))
        self.assertEqual(self.asked(got), [("first", True, 2, True, "Rye")])
        copy = {(2, column) for column in got["rows"][2]}  # without the copy the sum works; the copy itself waits
        self.assertEqual((len(got["rows"]), self.flagged(got)), (3, copy))

    def test_a_row_the_second_reading_has_twice(self):
        got = self.check("invoice", self.invoice("flour", "rye"), self.invoice("flour", "rye", "rye"))
        self.assertEqual(self.asked(got), [("second", True, 2, False, "Rye")])
        self.assertEqual((len(got["rows"]), self.flagged(got)), (2, set()))

    def test_a_row_printed_twice_holds_the_sum_until_the_row_is_answered(self):
        both = {"subtotal": "384.00", "total": "413.00"}
        got = self.check("invoice", self.invoice("flour", "rye", "rye", **both), self.invoice("flour", "rye", **both))
        copy = {(2, column) for column in got["rows"][2]}
        self.assertEqual(self.flagged(got), {"subtotal", (0, "line_total"), (1, "line_total")} | copy)

    def statement(self, **second_row):
        """The statement with its second row changed, and the same without that row, as a reader who missed it."""
        lines = [dict(row) for row in STATEMENT["rows"]]
        lines[1].update(second_row)
        return reading(STATEMENT["values"], lines), reading(STATEMENT["values"], [r for i, r in enumerate(lines) if i != 1])

    def test_the_date_of_the_row_in_question_follows_the_documents_order(self):
        full, short = self.statement(date=cell("2026-09-10", "09/10/2026"))  # read month first
        for found in (full, short):  # a clear date elsewhere on the page settles the order
            found["rows"][-1]["date"] = cell("2026-10-30", "30/10/2026")
        got = self.check("bank_statement", full, short)
        self.assertEqual((got["questions"][0]["cells"]["date"], got["questions"][0]["doubts"]), ("2026-10-09", {}))

    def test_an_unclear_or_unreadable_figure_on_the_row_in_question_stays_a_doubt(self):
        for change, doubt in (({"date": cell("2026-10-09", "09/10/2026")}, {"date": ["date_order"]}),
                              ({"amount": cell("-12O.00")}, {"amount": ["shape"]})):
            got = self.check("bank_statement", *self.statement(**change))
            self.assertEqual(got["questions"][0]["doubts"], doubt)

    def test_accept_offers_what_a_sum_supports_while_a_row_is_in_question(self):
        lines = STATEMENT["rows"]
        one = reading(STATEMENT["values"], [{**lines[0], "amount": cell("50.00")}, *lines[1:]])
        got = self.check("bank_statement", one, reading(STATEMENT["values"], lines[:3]))
        self.assertEqual(got["rows"][0]["amount"]["offer"], "500.00")

    def test_a_missing_statement_row_holds_the_figures_of_the_broken_step(self):
        short = reading(STATEMENT["values"], [r for i, r in enumerate(STATEMENT["rows"]) if i != 1])
        got = self.check("bank_statement", STATEMENT, short)
        self.assertEqual([(q["at"], q["in_rows"]) for q in got["questions"]], [(1, False)])
        self.assertEqual(self.flagged(got), {(1, "amount"), (1, "balance")})  # the balance above is proved by its own row

    def test_a_sum_that_has_nothing_to_do_with_rows_holds_nothing_for_the_row(self):
        wrong = self.invoice("flour", "rye", total="999.00"), self.invoice("flour", total="999.00")
        got = self.check("invoice", *wrong)
        self.assertEqual(self.reasons(got, "total"), ["sum"])
        self.assertNotIn("row_open", self.reasons(got, "tax"))

    def test_a_broken_line_that_explains_the_subtotal_holds_nothing_else(self):
        broken = {**INVOICE["rows"][0], "line_total": cell("200.00")}  # the page's subtotal fits the right product
        rows = [broken, INVOICE["rows"][1]]
        got = self.check("invoice", reading(INVOICE["values"], rows), reading(INVOICE["values"], rows + rows[1:]))
        self.assertNotIn("row_open", self.reasons(got, "subtotal"))

    def test_a_held_value_the_readers_differ_on_keeps_both_reasons(self):
        got = self.check("invoice", self.invoice("flour", "rye"), self.invoice("flour", subtotal="280.00"))
        self.assertEqual(sorted(self.reasons(got, "subtotal")), ["row_open", "second_differs"])

    def test_a_matched_row_is_still_compared_value_by_value(self):
        second = self.invoice("flour")
        second["rows"][0]["quantity"] = cell("3")
        got = self.check("invoice", self.invoice("flour", "rye"), second)
        self.assertIn("second_differs", self.reasons(got, "quantity", 0))

    def test_rows_that_cannot_be_matched_are_flagged_as_a_count(self):
        other = reading(INVOICE["values"], [{"item": "Trays", "quantity": "2", "unit_price": "5.00", "line_total": "10.00"}])
        got = self.check("invoice", INVOICE, other)
        self.assertEqual((got["flags"], got["questions"], len(got["rows"])), (["rows_differ"], [], 2))

    def test_more_than_three_extra_rows_are_flagged_as_a_count(self):
        got = self.check("invoice", self.invoice("flour", "rye", "rye", "rye", "rye"), self.invoice("flour"))
        self.assertEqual((got["flags"], got["questions"]), (["rows_differ"], []))

    def test_with_no_second_reading_there_is_nothing_to_ask(self):
        self.assertEqual(self.check("invoice", INVOICE)["questions"], [])


class Blanks(Rules):
    def test_both_blank_is_blank_and_never_filled_from_the_sum(self):
        gap = changed(PAYSLIP, net_pay=cell(None))
        result = self.check("payslip", gap, gap)["values"]["net_pay"]
        self.assertEqual((result["state"], result["first"], result["offer"]), ("Blank", None, None))

    def test_one_reader_blank_and_the_other_not_is_a_mismatch(self):
        gap = changed(FORM, term_months=cell(None))
        for first, second in ((FORM, gap), (gap, FORM)):
            result = self.check("application_form", first, second)
            self.assertEqual(self.state(result, "term_months"), "Needs a check")
            self.assertEqual(self.reasons(result, "term_months"), ["second_differs"])


class Quality(Rules):
    def test_a_bad_page_flags_every_value_even_when_the_readers_agree(self):
        result = self.check("payslip", PAYSLIP, PAYSLIP, poor_pages={1})
        self.assertEqual(self.flagged(result), set(PAYSLIP["values"]))
        self.assertEqual(self.reasons(result, "employer"), ["quality"])


class Accept(Rules):
    def offer(self, result, column):
        return result["values"][column]["offer"]

    def test_the_reading_the_sum_supports(self):
        wrong = changed(PAYSLIP, net_pay="2,387.60")
        self.assertEqual(self.offer(self.check("payslip", wrong, PAYSLIP), "net_pay"), "2,337.60")
        self.assertEqual(self.offer(self.check("payslip", PAYSLIP, wrong), "net_pay"), "2,337.60")

    def test_the_first_reading_when_no_sum_applies(self):
        other = changed(INVOICE, invoice_number="LM-2O417")
        self.assertEqual(self.offer(self.check("invoice", INVOICE, other), "invoice_number"), "LM-20417")

    def test_two_sums_pointing_different_ways_offer_the_first_reading(self):
        first = changed(INVOICE, total="309.00")
        second = changed(INVOICE, subtotal="280.00", total="309.00")
        self.assertEqual(self.offer(self.check("invoice", first, second), "subtotal"), "290.00")

    def test_nothing_to_accept_when_the_first_reading_is_blank(self):
        gap = changed(FORM, term_months=cell(None))
        self.assertIsNone(self.offer(self.check("application_form", gap, FORM), "term_months"))


class AcrossTheFile(Rules):
    def compare(self, form=FORM, payslip=PAYSLIP, statement=STATEMENT, **more):
        return self.c.compare_file(form, payslip, statement, **more)

    def test_a_file_that_agrees_raises_nothing(self):
        for dash in ("-", "N/A"):  # nothing filled in is nothing to compare
            self.assertEqual(self.compare(statement=changed(STATEMENT, account_holder=dash)), {}, dash)
        self.assertEqual(self.compare(), {})  # BARROWQUAY BAKERY against Barrowquay Bakery Ltd is the same business

    def test_a_different_business(self):
        self.assertEqual(self.compare(form=changed(FORM, business_name="Barrowquay Bakers")),
                         {"business_name": {"with": "bank_statement", "found": "Barrowquay Bakery Ltd"}})

    def test_yearly_pay_that_disagrees(self):
        self.assertEqual(self.compare(form=changed(FORM, owner_yearly_pay="38,400")),
                         {"owner_yearly_pay": {"with": "payslip", "found": "34,200.00"}})

    def test_the_five_percent_line(self):
        # The payslip gives 34,200. Five percent of the form's 36,000 is 1,800, so 36,000 is just inside.
        self.assertEqual(self.compare(form=changed(FORM, owner_yearly_pay="36,000")), {})
        self.assertIn("owner_yearly_pay", self.compare(form=changed(FORM, owner_yearly_pay="36,001")))
        self.assertIn("owner_yearly_pay", self.compare(form=changed(FORM, owner_yearly_pay="36,000"), tolerance=0.04))

    def test_pay_periods_come_from_the_length_of_the_period(self):
        for end, gross, yearly in (("2026-10-07", "700.00", "36,400"), ("2026-10-14", "1,400.00", "36,400"),
                                   ("2026-10-15", "1,500.00", "36,000"), ("2026-10-31", "3,000.00", "36,000")):
            with self.subTest(end=end):
                slip = changed(PAYSLIP, period_end=end, gross_pay=gross)
                self.assertEqual(self.compare(form=changed(FORM, owner_yearly_pay=yearly), payslip=slip,
                                              tolerance=0.001), {})
                self.assertIn("owner_yearly_pay",  # and it really was compared
                              self.compare(form=changed(FORM, owner_yearly_pay="90,000"), payslip=slip))

    def test_an_odd_pay_period_or_a_statement_without_rows_is_not_compared(self):
        part = changed(PAYSLIP, period_end="2026-10-20")
        self.assertEqual(self.compare(form=changed(FORM, owner_yearly_pay="90,000"), payslip=part), {})
        self.assertEqual(self.compare(statement=reading(STATEMENT["values"])), {})

    def test_loan_payments_are_added_up(self):
        two = reading(STATEMENT["values"], STATEMENT["rows"] + [
            {"date": "2026-10-31", "description": "VAN LOAN", "amount": "-150.00", "balance": "1,180.00"}])
        self.assertEqual(self.compare(statement=two),
                         {"monthly_loan_payments": {"with": "bank_statement", "found": "400.00"}})
        self.assertEqual(self.compare(form=changed(FORM, monthly_loan_payments="400"), statement=two), {})

    def test_money_received_from_a_lender_is_not_a_payment(self):
        money_in = reading(STATEMENT["values"], STATEMENT["rows"] + [
            {"date": "2026-10-31", "description": "Loan received", "amount": "40,000.00", "balance": "41,330.00"}])
        self.assertEqual(self.compare(statement=money_in), {})

    def test_what_cannot_be_read_is_not_compared_and_nothing_breaks(self):
        self.assertEqual(self.compare(payslip=changed(PAYSLIP, gross_pay=cell(None))), {})
        self.assertEqual(self.compare(payslip=changed(PAYSLIP, period_end=cell(None))), {})
        self.assertEqual(self.compare(statement=changed(STATEMENT, row=2, amount=cell(None))), {})

    def test_a_blank_is_not_a_disagreement(self):
        self.assertEqual(self.compare(form=changed(FORM, owner_yearly_pay=cell(None))), {})


class JudgedColumns(Rules):
    """A yes or no read off the page, such as whether it is signed, is not a word printed on it (SPEC section 5:
    a check that does not apply does not count against the value)."""

    def judged(self, second):
        kind = self.c.load_type(ROOT / "config" / "types" / "application_form.toml")
        read = changed(FORM, signed=cell("yes", "O. Tennick"))
        return self.c.check_document(kind, read, second and copy.deepcopy(read), source=source_of(read))["values"]["signed"]

    def test_a_signature_both_readers_saw_is_sure_on_a_digital_page(self):
        self.assertEqual((self.judged(True)["state"], self.judged(True)["reasons"]), ("Sure", []))

    def test_the_page_alone_cannot_confirm_it(self):
        found = self.judged(False)
        self.assertEqual((found["state"], found["reasons"]), ("Needs a check", ["unconfirmed"]))

    def test_the_setting_names_only_columns_the_type_has(self):
        path = purchase_order_file()
        path.write_text('judged = ["paid"]\n' + path.read_text())
        with self.assertRaises(ValueError):
            self.c.load_type(path)


class SpotChecks(Rules):
    def many(self):
        rows = [{"date": "2026-10-02", "description": f"Sale {i}", "amount": "1.00", "balance": f"{1001 + i}.00"}
                for i in range(200)]
        read = reading({**STATEMENT["values"], "closing_balance": "1,200.00"}, rows)
        other = changed(read, bank="Quillstow Rank", account_last4="4411")
        for i in range(0, 200, 4):
            other = changed(other, row=i, description="Sole")
        return self.check("bank_statement", read, other)

    def test_only_sure_values_are_picked_about_one_in_twenty(self):
        checked = self.many()
        picks = self.c.pick_spot_checks(checked, one_in=20, seed=1)
        self.assertEqual(len(picks), len(set(picks)))
        self.assertTrue(25 <= len(picks) <= 52, len(picks))  # 755 sure values, so 38 give or take
        for seed in range(100):
            for where, *rest in self.c.pick_spot_checks(checked, one_in=20, seed=seed):
                found = checked[where][rest[0]] if where == "values" else checked[where][rest[0]][rest[1]]
                self.assertEqual(found["state"], "Sure")

    def test_the_same_seed_gives_the_same_pick_and_another_gives_another(self):
        checked = self.many()
        pick = lambda seed: sorted(self.c.pick_spot_checks(checked, one_in=20, seed=seed))
        self.assertEqual(pick(1), pick(1))
        self.assertNotEqual(pick(1), pick(2))

    def test_single_values_and_table_cells_are_both_reached(self):
        checked = self.many()
        kinds = {p[0] for seed in range(40) for p in self.c.pick_spot_checks(checked, one_in=20, seed=seed)}
        self.assertEqual(kinds, {"values", "rows"})


class DateWords(Rules):
    """A date is trusted only when the code can read its own words."""

    def form(self, date, **more):
        read = changed(FORM, date=date)
        return self.check("application_form", read, read, **more)["values"]["date"]

    def test_spaces_an_apostrophe_and_long_dashes_do_not_hide_an_unclear_date(self):
        for words in ("03 / 04 / 2026", "03/04/'26", "03\u201304\u20132026", "03 - 04 - 2026"):
            with self.subTest(words=words):
                self.assertEqual(self.form(cell("2026-03-04", words))["reasons"], ["date_order"])
                got = self.form(cell("2026-03-04", words), date_order="month first")
                self.assertEqual(got["state"], "Sure")

    def test_words_the_code_cannot_read_as_one_date_need_a_check(self):
        for words in ("03 04 2026", "01/02/2026-03/04/2026", "early spring", None):
            with self.subTest(words=words):
                got = self.form({"value": "2026-03-04", "words": words, "page": 1}, date_order="month first")
                self.assertEqual((got["state"], got["reasons"]), ("Needs a check", ["words_differ"]))

    def test_a_month_name_that_says_another_date_is_not_passed(self):
        got = self.form(cell("2026-03-04", "4 April 2026"))
        self.assertEqual((got["state"], got["reasons"]), ("Needs a check", ["words_differ"]))

    def test_the_usual_ways_of_writing_a_date_in_words_stay_clear(self):
        for value, words in (("2026-03-04", "4th March 2026"), ("2026-03-04", "4 March, 2026"),
                             ("2026-03-04", "Date: 4 March 2026"), ("2026-03-04", "March 4 2026"),
                             ("2026-03-04", "2026/03/04"), ("2026-09-04", "4 Sept 2026")):
            with self.subTest(words=words):
                read = changed(FORM, date=cell(value, words))
                got = self.check("application_form", read, source=source_of(read))["values"]["date"]
                self.assertEqual((got["state"], got["reasons"]), ("Sure", []))

    def test_a_date_returned_as_printed_is_worked_out(self):
        got = self.form(cell("25/04/2026", "25/04/2026"))
        self.assertEqual((got["state"], got["first"]), ("Sure", "2026-04-25"))


class CluesMustStandUp(Rules):
    MARCH = cell("2026-03-04", "03/04/2026")
    LATE = cell("2026-04-25", "25/04/2026")

    def start(self, first, second=None, **more):
        return self.check("payslip", first, second, **more)["values"]["period_start"]

    def slip(self, **more):
        return changed(PAYSLIP, period_start=self.MARCH, period_end=self.LATE, **more)

    def test_a_clear_date_on_the_page_settles_it_with_one_reader(self):
        read = self.slip()
        got = self.start(read, source=source_of(read))
        self.assertEqual((got["state"], got["first"]), ("Sure", "2026-04-03"))

    def test_a_clue_that_is_not_on_the_page_settles_nothing(self):
        read = self.slip()
        page = changed(read, period_end=cell("2026-04-25", "04/25/2026"))
        self.assertEqual(self.start(read, read, source=source_of(page))["reasons"], ["date_order"])

    def test_a_clue_the_other_reader_left_blank_settles_nothing(self):
        read = self.slip()
        got = self.start(read, changed(read, period_end=cell(None)))
        self.assertEqual(got["reasons"], ["date_order"])

    def test_a_clue_whose_value_is_not_what_its_words_say_settles_nothing(self):
        read = changed(self.slip(), period_end=cell("2026-05-25", "25/04/2026"))
        self.assertEqual(self.start(read, read)["reasons"], ["date_order"])

    def test_month_name_dates_the_readers_disagree_on_settle_nothing(self):
        first = changed(INVOICE, invoice_date=cell("2026-03-20", "20 Mar 2026"), due_date=self.MARCH)
        for other in (cell("2026-02-20", "20 Feb 2026"), cell(None)):
            with self.subTest(other=other["words"]):
                got = self.check("invoice", first, changed(first, invoice_date=other))["values"]["due_date"]
                self.assertEqual(got["reasons"], ["date_order"])

    def test_a_row_date_that_has_no_second_reading_settles_nothing(self):
        first = changed(STATEMENT, period_start=self.MARCH)
        first = changed(first, row=3, date=cell("2026-04-16", "16/04/2026"))
        second = {"values": first["values"], "rows": first["rows"][:3]}  # the row with the clue is in question
        got = self.check("bank_statement", first, second)["values"]["period_start"]
        self.assertEqual(got["reasons"], ["date_order"])

    def test_a_date_order_the_code_does_not_know_is_refused(self):
        for order in ("day-first", "DMY", "Day first"):
            with self.subTest(order=order), self.assertRaises(ValueError):
                self.check("payslip", PAYSLIP, PAYSLIP, date_order=order)


class OnThePageInFull(Rules):
    def payments(self, shown):
        read = changed(FORM, monthly_loan_payments="250.00")
        page = source_of(changed(read, monthly_loan_payments=shown))
        return self.check("application_form", read, source=page)["values"]["monthly_loan_payments"]

    def test_a_sign_beside_the_number_is_part_of_what_the_page_says(self):
        for shown in ("(250.00)", "($250.00)", "-$250.00", "\u2212250.00", "- 250.00", "- $250.00", "250.00-"):
            with self.subTest(shown=shown):
                self.assertEqual(self.payments(shown)["reasons"], ["not_on_page"])

    def test_the_number_with_ordinary_punctuation_is_found(self):
        for shown in ("$250.00", "Payments: 250.00.", "250.00, paid monthly", "250.00 - monthly"):
            with self.subTest(shown=shown):
                self.assertEqual(self.payments(shown)["state"], "Sure")

    def test_a_space_may_stand_for_the_comma_in_thousands(self):
        read = changed(FORM, monthly_loan_payments="250.00")
        for shown in ("1 250.00", "12 250.00", "1 100 250.00", "1, 250.00"):
            page = source_of(changed(read, monthly_loan_payments=shown))
            self.assertEqual(self.check("application_form", read, source=page)["values"]["monthly_loan_payments"]["reasons"], ["not_on_page"], shown)
        for shown, part in (("40 000", "40"), ("1 250 000", "250"), ("1 250.00", "1"), ("40, 000", "40")):
            read = changed(FORM, monthly_loan_payments=part)
            page = source_of(changed(read, monthly_loan_payments=shown))
            self.assertEqual(self.check("application_form", read, source=page)["values"]["monthly_loan_payments"]["reasons"], ["not_on_page"], shown)
        for shown in ("24.50 250.00", "2026 250.00", "8 24.50 250.00", "250.00 196.00", "250.00 12", "250.00, paid 12 May"):
            read = changed(FORM, monthly_loan_payments="250.00")
            page = source_of(changed(read, monthly_loan_payments=shown))
            self.assertEqual(self.check("application_form", read, source=page)["values"]["monthly_loan_payments"]["state"], "Sure", shown)

    def test_a_figure_with_letters_missing_after_it_is_not_the_figure(self):
        read = changed(FORM, monthly_loan_payments="250")
        for shown in ("250..75", "250.,75", "250,,000"):
            with self.subTest(shown=shown):
                page = source_of(changed(read, monthly_loan_payments=shown))
                self.assertEqual(self.check("application_form", read, source=page)["values"]["monthly_loan_payments"]["reasons"], ["not_on_page"])

    def test_part_of_a_longer_code_is_not_the_code(self):
        for shown in ("LM-20417-A", "LM-20417/2", "A/LM-20417"):
            with self.subTest(shown=shown):
                page = source_of(changed(INVOICE, invoice_number=shown))
                got = self.check("invoice", INVOICE, source=page)["values"]["invoice_number"]
                self.assertEqual(got["reasons"], ["not_on_page"])

    def test_two_dates_joined_by_a_dash_are_both_found(self):
        read = changed(PAYSLIP, period_start=cell("2026-10-13", "13/10/2026"),
                       period_end=cell("2026-10-26", "26/10/2026"))
        page = source_of(read)
        page[1]["visible"] += "\nPeriod 13/10/2026-26/10/2026"
        page[1]["visible"] = page[1]["visible"].replace("13/10/2026\n26/10/2026\n", "")
        got = self.check("payslip", read, source=page)["values"]
        self.assertEqual((got["period_start"]["state"], got["period_end"]["state"]), ("Sure", "Sure"))

    def test_numbers_side_by_side_in_a_table_are_found(self):
        page = source_of(INVOICE)
        page[1]["visible"] += "\n8 24.50 196.00\n4 23.50 94.00"
        self.assertEqual(self.flagged(self.check("invoice", INVOICE, source=page)), set())

    def test_the_words_are_looked_for_on_their_own_page(self):
        read = changed(FORM, contact_name=cell("Odile Tennick", page=2))
        page = source_of(FORM)
        got = self.check("application_form", read, source=page)["values"]["contact_name"]
        self.assertEqual(got["reasons"], ["not_on_page"])


class NothingNamedNothingPassed(Rules):
    def test_a_balance_no_sum_has_confirmed_is_flagged_when_the_next_row_fails(self):
        read = changed(STATEMENT, row=1, amount=cell(None), balance="1,880.00")
        got = self.check("bank_statement", read, read)["rows"][1]["balance"]
        self.assertEqual((got["state"], got["reasons"]), ("Needs a check", ["sum"]))

    def test_an_invoice_with_no_lines_does_not_reach_its_subtotal(self):
        read = reading(INVOICE["values"])
        got = self.check("invoice", read, read)
        self.assertEqual(self.reasons(got, "subtotal"), ["sum"])

    def test_a_statement_with_no_rows_must_close_where_it_opened(self):
        read = reading(STATEMENT["values"])
        got = self.check("bank_statement", read, read)
        self.assertEqual((self.reasons(got, "opening_balance"), self.reasons(got, "closing_balance")),
                         (["sum"], ["sum"]))
        still = reading({**STATEMENT["values"], "closing_balance": "1,000.00"})
        self.assertEqual(self.flagged(self.check("bank_statement", still, still)), set())


class UntidyReadings(Rules):
    """What a model returns is not always the shape asked for. It is checked, never a crash."""

    def one(self, column, given, **more):
        read = {"values": {column: given}, "rows": []}
        return self.check("application_form", read, **more)["values"][column]

    def test_an_empty_cell_is_blank(self):
        self.assertEqual(self.one("date", None)["state"], "Blank")

    def test_a_bare_value_is_kept_and_not_passed(self):
        got = self.one("contact_name", "Odile Tennick", source=source_of(FORM))
        self.assertEqual((got["first"], got["reasons"]), ("Odile Tennick", ["not_on_page"]))

    def test_numbers_where_text_is_expected_are_read_as_text(self):
        self.assertEqual(self.one("term_months", {"value": 36, "words": 36, "page": 1})["first"], "36")
        self.assertEqual(self.one("date", {"value": "2026-01-01", "words": 5, "page": 1})["reasons"],
                         ["words_differ"])

    def test_missing_parts_do_not_stop_the_checks(self):
        self.assertEqual(self.one("contact_name", {"value": "a"}, source={})["reasons"], ["not_on_page"])
        for read in ({"values": {}}, {"values": {}, "rows": None}, {"values": None, "rows": [None]}):
            with self.subTest(read=read):
                self.check("application_form", read, read)
                self.check("bank_statement", read, read)

    def test_a_page_number_given_as_text_is_still_that_page(self):
        got = self.one("contact_name", {"value": "Odile Tennick", "words": "Odile Tennick", "page": "1"},
                       source=source_of(FORM))
        self.assertEqual(got["state"], "Sure")

    def test_rows_that_are_not_a_list_are_no_rows(self):
        for rows in ({"item": "Rye flour"}, 5, "Rye flour"):
            with self.subTest(rows=rows):
                read = {"values": INVOICE["values"], "rows": rows}
                self.assertEqual(self.check("invoice", read, read)["rows"], [])

    def test_comparing_the_file_survives_the_same(self):
        self.assertEqual(self.c.compare_file(FORM, PAYSLIP, {"values": {}, "rows": None}), {})
        odd = changed(STATEMENT, row=0, description={"value": 5, "words": "5", "page": 1})
        self.assertEqual(self.c.compare_file(FORM, PAYSLIP, odd), {})

    def test_a_number_too_long_to_be_one_is_flagged(self):
        read = changed(INVOICE, row=0, quantity="9" * 30)
        self.assertIn("shape", self.check("invoice", read, read)["rows"][0]["quantity"]["reasons"])

    def test_a_dollar_sign_in_the_middle_is_not_an_amount(self):
        read = changed(FORM, yearly_sales="1$86,500")
        self.assertIn("shape", self.check("application_form", read, read)["values"]["yearly_sales"]["reasons"])


class MoreAcrossTheFile(Rules):
    compare = AcrossTheFile.compare

    def months(self, start, end, count):
        rows = [{"date": f"2026-{10 - i:02d}-16", "description": "Oven loan repayment", "amount": "-250.00",
                 "balance": "0.00"} for i in range(count)]
        return reading({**STATEMENT["values"], "period_start": start, "period_end": end}, rows)

    def test_loan_payments_are_taken_a_month(self):
        for start, end, count in (("2026-08-01", "2026-10-31", 3), ("2026-09-01", "2026-10-31", 2),
                                  ("2026-10-01", "2026-10-28", 1)):
            with self.subTest(start=start, end=end):
                self.assertEqual(self.compare(statement=self.months(start, end, count)), {})

    def test_loan_payments_over_an_odd_or_unknown_period_are_not_compared(self):
        form = changed(FORM, monthly_loan_payments="900")
        for start, end in (("2026-09-01", "2026-10-15"), (None, "2026-10-31"), ("2026-10-01", "2026-10-10")):
            with self.subTest(start=start, end=end):
                self.assertEqual(self.compare(form=form, statement=self.months(start, end, 1)), {})

    def test_company_endings_do_not_make_another_business(self):
        for ending in ("Co.", "Corp", "PLC", "Limited", "Company"):
            with self.subTest(ending=ending):
                named = changed(STATEMENT, account_holder=f"Barrowquay Bakery {ending}")
                self.assertEqual(self.compare(statement=named), {})

    def test_month_lengths_of_a_pay_period(self):
        for end, gross, yearly in (("2026-10-13", "1,500.00", "36,000"), ("2026-10-16", "1,500.00", "36,000"),
                                   ("2026-10-28", "3,000.00", "36,000"), ("2026-10-30", "3,000.00", "36,000")):
            with self.subTest(end=end):
                slip = changed(PAYSLIP, period_end=end, gross_pay=gross)
                self.assertEqual(self.compare(form=changed(FORM, owner_yearly_pay=yearly), payslip=slip), {})


class MoreSpotChecks(Rules):
    many = SpotChecks.many

    def test_each_document_brings_its_own_seed(self):
        checked = self.many()
        with self.assertRaises(TypeError):
            self.c.pick_spot_checks(checked)
        self.assertEqual(self.c.pick_spot_checks(checked, "loan-file-7/invoice"),
                         self.c.pick_spot_checks(checked, "loan-file-7/invoice"))
        self.assertNotEqual(self.c.pick_spot_checks(checked, "loan-file-7/invoice"),
                            self.c.pick_spot_checks(checked, "loan-file-8/invoice"))

    def test_zero_turns_it_off(self):
        self.assertEqual(self.c.pick_spot_checks(self.many(), 1, one_in=0), [])


class AfterTheRecheck(Rules):
    def digital(self, column, name, read):
        return self.check(name, read, source=source_of(read))["values"][column]

    def date(self, words, value="2026-10-14"):
        return self.digital("date", "application_form", changed(FORM, date=cell(value, words)))

    def test_one_end_of_a_range_is_never_passed_as_a_date(self):
        for words in ("1 - 31 Oct 2026", "1 Oct - 31 Oct 2026", "October 1 - October 31, 2026",
                      "1 to 31 October 2026", "01/10 - 31/10/2026"):
            with self.subTest(words=words):
                got = self.date(words, "2026-10-31")
                self.assertEqual(got["state"], "Needs a check")
                self.assertIn("words_differ", got["reasons"])

    def test_more_ways_of_writing_one_date(self):
        for words in ("14\xa0Oct\xa02026", "14 October\n2026", "14\tOct 2026", "14-Oct-26", "14 Oct 26",
                      "14/Oct/2026", "14Oct2026", "October 14,2026", "Oct.14, 2026", "2026 - 10 - 14",
                      "14 . 10 . 2026", "14. Oct 2026", "Wed 14 Oct 2026"):
            with self.subTest(words=words):
                got = self.date(words)
                self.assertEqual((got["state"], got["reasons"]), ("Sure", []))

    def test_a_date_stuck_to_something_else_is_not_found(self):
        read = changed(FORM, date=cell("2026-10-14", "14 Oct 2026"))
        page = source_of(changed(read, date=cell("2026-10-14", "REF14 Oct 2026")))
        got = self.check("application_form", read, source=page)["values"]["date"]
        self.assertEqual(got["reasons"], ["not_on_page"])

    def test_two_clear_dates_in_one_cell_are_not_an_order_question(self):
        self.assertEqual(self.date("1 Oct 2026 to 14 Oct 2026")["reasons"], ["words_differ"])

    def test_an_odd_letter_in_a_month_name_does_not_crash(self):
        self.assertEqual(self.date("14 \u017fep 2026")["state"], "Needs a check")

    def test_a_second_reading_without_words_is_compared_by_its_value(self):
        read = changed(FORM, date=cell("2026-10-14", "14 Oct 2026"))
        second = changed(read, date={"value": "2026-10-14", "words": None, "page": 1})
        got = self.check("application_form", read, second, source=source_of(read))["values"]["date"]
        self.assertEqual(got["state"], "Sure")

    def payments(self, shown):
        read = changed(FORM, monthly_loan_payments="250.00")
        page = source_of(changed(read, monthly_loan_payments=shown))
        return self.check("application_form", read, source=page)["values"]["monthly_loan_payments"]

    def test_more_ways_of_printing_money_out(self):
        for shown in ("(USD 250.00)", "(US$250.00)", "-US$250.00", "-USD 250.00", "-\u20ac250.00", "250.00 DR",
                      "250.00 OD", "minus 250.00", "\uff08250.00\uff09", "\ufe63250.00", "\u2043250.00"):
            with self.subTest(shown=shown):
                self.assertEqual(self.payments(shown)["reasons"], ["not_on_page"])

    def test_a_unit_after_a_figure_does_not_hide_it(self):
        self.assertEqual(self.payments("250.00/month")["state"], "Sure")
        read = changed(FORM, term_months="36")
        page = source_of(changed(read, term_months="36-month term"))
        got = self.check("application_form", read, source=page)["values"]["term_months"]
        self.assertEqual(got["state"], "Sure")

    def test_a_masked_account_number_is_found(self):
        for shown in ("XXXX-4471", "XXXX-XXXX-4471", "****-4471", "...4471", "XXXX4471"):
            with self.subTest(shown=shown):
                page = source_of(changed(STATEMENT, account_last4=shown))
                got = self.check("bank_statement", STATEMENT, source=page)["values"]["account_last4"]
                self.assertEqual(got["state"], "Sure")

    def test_a_second_reading_that_is_not_a_reading_counts_as_no_second_reading(self):
        for second in ([], "text", 5):
            with self.subTest(second=second):
                got = self.check("payslip", PAYSLIP, second)["values"]["net_pay"]
                self.assertEqual((got["state"], got["second"]), ("Sure", None))

    def test_a_first_reading_that_is_not_a_reading_is_refused_by_name(self):
        for first in (None, [], "text"):
            with self.subTest(first=first), self.assertRaises(ValueError):
                self.check("payslip", first)

    def test_a_file_with_a_document_missing_is_not_compared_with_it(self):
        self.assertEqual(self.c.compare_file(FORM, None, []), {})

    def test_two_very_long_numbers_do_not_crash_the_line_sum(self):
        read = changed(INVOICE, row=0, quantity="9" * 15, unit_price="9" * 15)
        self.assertIn("shape", self.check("invoice", read, read)["rows"][0]["quantity"]["reasons"])

    def test_untidy_page_numbers(self):
        def got(page):
            given = {"value": "Odile Tennick", "words": "Odile Tennick", "page": page}
            read = {"values": {"contact_name": given}, "rows": []}
            return self.check("application_form", read, source=source_of(FORM))["values"]["contact_name"]["state"]
        self.assertEqual((got(1.0), got("9" * 5000)), ("Sure", "Needs a check"))

    def test_a_row_with_nothing_in_it_is_no_row(self):
        for rows in ([{}], [{"item": cell(None), "quantity": cell("")}]):
            with self.subTest(rows=rows):
                read = {"values": INVOICE["values"], "rows": rows}
                got = self.check("invoice", read, read)
                self.assertEqual((got["rows"], self.reasons(got, "subtotal")), ([], ["sum"]))


if __name__ == "__main__":
    unittest.main()
