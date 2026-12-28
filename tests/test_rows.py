"""web/rows.js: what a person's answer about a row makes of the table, and which figures it leaves to be checked
(SPEC section 5). Its sums are held against doc_extract/sums.py."""
import json
import random
import subprocess
import unittest

from samples import INVOICE, ROOT, STATEMENT, cell, reading

from doc_extract import checks, queue, reader
from doc_extract.doctype import load_type
from doc_extract.sums import _sums, _values, table_sums_failing

TYPES = {p.stem: load_type(p) for p in (ROOT / "config" / "types").glob("*.toml")}
WORDS = json.loads((ROOT / "config" / "words.json").read_text(encoding="utf-8"))


def node(*jobs):
    run = subprocess.run(["node", str(ROOT / "tests" / "rows_run.mjs")], capture_output=True, text=True,
                         input=json.dumps({"jobs": jobs, "types": TYPES, "words": WORDS}))
    if run.returncode:
        raise AssertionError(run.stderr[-800:])
    return json.loads(run.stdout)


def named(key):
    return ".".join(map(str, key))


class Sums(unittest.TestCase):
    def test_the_browser_flags_what_the_checks_flag_on_any_table(self):
        dice = random.Random(3)
        pool = ["10", "10.00", "-10", "20.00", "0", "1,000.00", "$5", "2.5", "3", "7.5", "", None, "abc", "12.345"]
        jobs, wanted = [], []
        for _ in range(3000):
            name = dice.choice(["invoice", "bank_statement"])
            kind = TYPES[name]
            small = ["1", "2", "3", "4", "6", "10", "10.00", "20", "30", "0"] if dice.random() < .7 else pool
            values = {column: dice.choice(small) for column in kind["values"]}
            rows = [{column: dice.choice(small) for column in kind["rows"]} for _ in range(dice.randint(0, 3))]
            table = {("values", c): {"value": v} for c, v in values.items()}
            table.update({("rows", n, c): {"value": v} for n, row in enumerate(rows) for c, v in row.items()})
            unknown = {key for what, keys, _, _ in _sums(kind, len(rows))
                       if what not in ("each_row", "values") and _values(table, keys, kind) is None for key in keys}
            wanted.append({"flagged": sorted(map(named, table_sums_failing(kind, table, len(rows)))), "unknown": sorted(map(named, unknown))})
            jobs.append({"what": "failing", "type": name, "values": values, "rows": rows})
        self.assertGreater(sum(bool(w["flagged"]) for w in wanted), 500)
        self.assertEqual(node(*jobs), wanted)


class AfterAnAnswer(unittest.TestCase):
    ROWS = {"flour": INVOICE["rows"][0], "rye": INVOICE["rows"][1]}

    def job(self, first, second, *answers, name="invoice", base=INVOICE, rows=None):
        lines = rows or self.ROWS
        one, two = (reading(base["values"], [lines[row] for row in table]) for table in (first, second))
        found = {"type": name, "first": one, "second": two, "flags": []}
        checked = checks.check_document(TYPES[name], one, two)
        asked = [reader._row_question(TYPES[name], question) for question in checked.pop("questions")]
        document = {"name": "x.pdf", "type": name, **checked, "flags": checked["flags"] + found["flags"], "questions": asked}
        entries = [e for e in queue.items({"name": "f", "documents": [document]}, TYPES, WORDS) if e["kind"] == "row"]
        return {"what": "recheck", "document": document, "entries": entries, "answers": list(answers)}

    def one(self, *args, **kwargs):
        return node(self.job(*args, **kwargs))[0]

    def items(self, table):
        return [(row["from"], row["ask"], row["cells"]["item"][:3]) for row in table]

    def test_until_the_row_is_answered_nothing_more_is_asked(self):
        got = self.one(["flour", "rye"], ["flour"], None)
        self.assertEqual((got["open"], got["asked"]), (True, []))
        self.assertEqual(self.items(got["table"]), [(0, None, "Str"), (None, 0, "Rye")])

    def test_adding_the_missing_row_leaves_nothing_to_ask(self):
        got = self.one(["flour", "rye"], ["flour"], {"action": "accept"})
        self.assertEqual((got["open"], got["asked"]), (False, []))
        self.assertEqual(self.items(got["table"]), [(0, None, "Str"), (None, 0, "Rye")])

    def test_a_row_that_is_not_on_the_page_leaves_the_sum_to_be_checked(self):
        for action in ("none", "cant"):
            got = self.one(["flour", "rye"], ["flour"], {"action": action})
            self.assertEqual(got["asked"], ["rows.0.line_total", "values.subtotal"])
            self.assertEqual(self.items(got["table"]), [(0, None, "Str")])
            self.assertEqual(got["whys"]["values.subtotal"],
                             "The lines come to 196.00. The page's subtotal is 290.00. Each figure in that sum needs a check.")

    def test_a_missing_first_row_goes_back_on_top(self):
        got = self.one(["flour", "rye"], ["rye"], {"action": "accept"})
        self.assertEqual(self.items(got["table"]), [(None, 0, "Str"), (0, None, "Rye")])
        self.assertEqual(got["asked"], [])

    def test_removing_the_copy_leaves_nothing_to_ask(self):
        got = self.one(["flour", "rye", "rye"], ["flour", "rye"], {"action": "none"})
        self.assertEqual((got["asked"], self.items(got["table"])), ([], [(0, None, "Str"), (1, None, "Rye")]))

    def test_keeping_the_copy_asks_about_every_figure_of_the_sum(self):
        got = self.one(["flour", "rye", "rye"], ["flour", "rye"], {"action": "accept"})
        self.assertEqual(got["asked"], ["rows.0.line_total", "rows.1.line_total", "rows.2.line_total", "values.subtotal"])
        self.assertEqual(len(got["table"]), 3)

    def test_keeping_a_row_the_second_reading_has_twice_puts_it_in(self):
        got = self.one(["flour", "rye"], ["flour", "rye", "rye"], {"action": "accept"})
        self.assertEqual((len(got["table"]), "values.subtotal" in got["asked"]), (3, True))

    def test_a_typed_row_that_does_not_fit_the_sum_is_checked(self):
        typed = {"item": "Rye flour", "quantity": "4", "unit_price": "23.00", "line_total": "92.00"}
        got = self.one(["flour", "rye"], ["flour"], {"action": "correct", "row": typed})
        self.assertEqual(got["asked"], ["ask.0.line_total", "rows.0.line_total", "values.subtotal"])
        self.assertEqual(got["table"][1]["cells"], typed)

    def test_a_typed_row_with_no_amount_settles_nothing_by_itself(self):
        typed = {"item": "Rye flour", "quantity": "4", "unit_price": "23.50", "line_total": ""}
        got = self.one(["flour", "rye"], ["flour"], {"action": "correct", "row": typed})
        self.assertEqual(got["asked"], ["rows.0.line_total", "values.subtotal"])
        self.assertEqual(got["whys"]["values.subtotal"], WORDS["row_unread"])

    def test_a_row_put_in_whose_own_line_does_not_multiply_out_is_checked(self):
        lines = {"flour": INVOICE["rows"][0], "rye": {**INVOICE["rows"][1], "line_total": cell("92.00")}}  # 4 x 23.50 is 94
        base = reading({**INVOICE["values"], "subtotal": cell("288.00"), "total": cell("317.00")})
        got = self.one(["flour", "rye"], ["flour"], {"action": "accept"}, base=base, rows=lines)
        self.assertEqual(got["asked"], ["ask.0.line_total", "ask.0.quantity", "ask.0.unit_price"])
        self.assertEqual(got["whys"]["ask.0.line_total"], "4 times 23.50 is 94.00, but the line total is 92.00.")

    def test_a_row_put_in_that_breaks_the_sum_is_one_of_the_figures_to_check(self):
        lines = {"flour": INVOICE["rows"][0], "rye": {**INVOICE["rows"][1], "quantity": cell("-4"), "line_total": cell("-94.00")}}
        got = self.one(["flour", "rye"], ["flour"], {"action": "accept"}, rows=lines)
        self.assertEqual(got["asked"], ["ask.0.line_total", "rows.0.line_total", "values.subtotal"])
        self.assertIn("The lines come to 102.00.", got["whys"]["ask.0.line_total"])

    def test_on_a_statement_a_row_put_in_that_does_not_follow_is_checked(self):
        lines = dict(enumerate(STATEMENT["rows"]))
        lines[1] = {**lines[1], "amount": cell("-1,000.00")}
        got = self.one([0, 1, 2, 3], [0, 2, 3], {"action": "accept"}, name="bank_statement", base=STATEMENT, rows=lines)
        self.assertEqual(got["asked"], ["ask.0.amount", "ask.0.balance"])

    def test_a_doubt_about_how_the_row_was_read_comes_back_once_it_is_added(self):
        lines = dict(enumerate(STATEMENT["rows"]))
        lines[1] = {**lines[1], "date": cell("2026-10-09", "09/10/2026")}
        job = lambda answer: self.one([0, 1, 2, 3], [0, 2, 3], answer, name="bank_statement", base=STATEMENT, rows=lines)
        got = job({"action": "accept"})
        self.assertEqual((got["asked"], got["whys"]["ask.0.date"]), (["ask.0.date"], WORDS["reasons"]["date_order"]))
        self.assertEqual(got["codes"]["ask.0.date"], ["date_order"])
        typed = {"date": "2026-10-09", "description": "Flour", "amount": "-120.00", "balance": "1380.00"}
        self.assertEqual(job({"action": "correct", "row": typed})["asked"], ["ask.0.date"])  # the date was left as read
        self.assertEqual(job({"action": "correct", "row": {**typed, "date": "2026-10-10"}})["asked"], [])

    def test_cannot_read_leaves_a_row_read_twice_out_whichever_reading_has_the_copy(self):
        for first, second in ((["flour", "rye", "rye"], ["flour", "rye"]), (["flour", "rye"], ["flour", "rye", "rye"])):
            got = self.one(first, second, {"action": "cant"})
            self.assertEqual((len(got["table"]), got["asked"]), (2, []))

    def blanked(self, column):
        return {**self.ROWS, "rye": {**self.ROWS["rye"], column: cell(None)}}

    def test_a_blank_figure_of_a_copy_that_is_kept_is_asked_whatever_the_sums_say(self):
        for column in ("unit_price", "line_total"):
            got = self.one(["flour", "rye", "rye"], ["flour", "rye"], {"action": "accept"}, rows=self.blanked(column))
            self.assertEqual(got["blank"], [f"rows.2.{column}"])
            self.assertNotIn(f"rows.2.{column}", got["asked"])  # one state, as any blank

    def test_a_blank_figure_of_a_row_added_as_read_is_asked_and_one_the_person_left_empty_is_not(self):
        job = lambda answer: self.one(["flour", "rye"], ["flour"], answer, rows=self.blanked("unit_price"))
        self.assertEqual(job({"action": "accept"})["blank"], ["ask.0.unit_price"])
        typed = {"item": "Rye flour, 25 kg", "quantity": "4", "unit_price": None, "line_total": "94.00"}
        self.assertEqual(job({"action": "correct", "row": typed})["blank"], [])

    def test_every_figure_the_screen_may_be_told_to_ask_has_something_to_show(self):
        """Whatever is blank, whichever reading has the extra row and whether it is read twice or once."""
        for column in TYPES["invoice"]["rows"]:
            for first, second in ((["flour", "rye", "rye"], ["flour", "rye"]), (["flour", "rye"], ["flour"]), (["flour"], ["flour", "rye"])):
                job = self.job(first, second, {"action": "accept"}, rows=self.blanked(column))
                got, = node(job)
                listed = queue.items({"name": "f", "documents": [job["document"]]}, TYPES, WORDS)
                ready = {named(e["key"]): e for e in [*listed, *listed[0]["follow"]] if e["kind"] != "row"}
                for key in [*got["asked"], *got["blank"]]:
                    with self.subTest(column=column, first=first, second=second, key=key):
                        self.assertIn(key, ready)
                        self.assertTrue(ready[key]["kind"] == "blank" or ready[key]["a"] is not None, ready[key])

    def test_the_figures_of_two_rows_put_in_have_names_of_their_own(self):
        job = self.job(["flour", "rye"], [], rows=self.ROWS)
        labels = [e["label"] for e in job["entries"][0]["follow"] if e["key"][0] == "ask"]
        self.assertEqual(len(labels), len(set(labels)))

    def test_on_a_statement_only_the_broken_step_is_asked(self):
        lines = dict(enumerate(STATEMENT["rows"]))
        got = self.one([0, 1, 2, 3], [0, 2, 3], {"action": "none"}, name="bank_statement", base=STATEMENT, rows=lines)
        # The document's table lacks the row in question, so the page's third row is its second: it no longer follows.
        self.assertEqual(got["asked"], ["rows.1.amount", "rows.1.balance"])
        self.assertEqual(got["whys"]["rows.1.amount"], WORDS["row_balances"])


if __name__ == "__main__":
    unittest.main()
