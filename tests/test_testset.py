"""SPEC section 4: the accuracy test's two sets of made-up documents and their answer key.

What testset/make_sets.py must offer:
  documents(name) -> the documents of "dev" or "heldout", the same every time, without Chrome. Each is the entry of
      key.json and an "html" (the page source; a document of several pages is one html).
  python -B testset/make_sets.py -> writes testset/<name>/<file> and testset/<name>/key.json
key.json = {"documents": [entry]}
entry = {"id", "file", "type": a type or None, "layout", "scan": bool, "pages": int, "planted": [at most one case],
         "problem": None | "more_than_one" | "type_unknown",
         "values": {column: the right answer or None}, "printed": {column: the words on the page or None},
         "rows": [{column: the right answer}], "printed_rows": [{column: the words on the page}]}
Answers: dates YYYY-MM-DD, amounts and numbers plain ("-1482.60", "36"), text as printed, "signed" "yes" or "no".
testset/names.txt: every made-up business, bank and person name used, one a line.

No reading by a model is looked at here, and nothing is tuned to these files.
"""
import html
import json
import re
import sys
import unittest
from collections import Counter
from functools import cache

from samples import ROOT

from doc_extract import checks, pages
from doc_extract.values import tidy

SETS = ROOT / "testset"
sys.path.insert(0, str(SETS))
TYPES = {name: checks.load_type(ROOT / "config" / "types" / f"{name}.toml")
         for name in ("application_form", "bank_statement", "payslip", "invoice")}
CASES = {"missing": None, "smudged": None, "o_zero": {"invoice"}, "date_order": None,
         "bad_total": {"invoice", "payslip", "bank_statement"}, "row_cut": {"bank_statement"}, "handwriting": None,
         "tick_between": {"application_form"}, "instruction": None}
BLANKED = {"missing", "smudged", "tick_between"}  # the cases whose right answer is a blank
NAMED = ("business_name", "contact_name", "supplier", "customer", "employer", "employee", "bank", "account_holder")
NAMES = ("dev", "heldout")


@cache
def key(name):
    return json.loads((SETS / name / "key.json").read_text(encoding="utf-8"))["documents"]


@cache
def planned(name):
    import make_sets
    return make_sets.documents(name)


@cache
def prepared(name, file):
    return pages.prepare((SETS / name / file).read_bytes())


def typed(name):
    return [d for d in key(name) if d["type"]]


def shapes(document, part):
    return TYPES[document["type"]][part]


def flat(text):
    """A page's words with no spaces, as a value is looked for in them."""
    return re.sub(r"\s+", "", text).casefold()


def of_html(source):
    return flat(html.unescape(re.sub(r"<[^>]*>", " ", source)))


def figure(words):
    """A figure as a business prints it: $1,534.81, ($1,534.81), 1,384.66- or -12.00. Read here by the test's own rule,
    not by the reader's, so that a form the reader cannot take stays in the sets and shows in the results."""
    found = re.fullmatch(r"(\()?\s*(-)?\s*\$?\s*(-)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(-)?\s*(\))?", words.strip())
    if not found or bool(found[1]) != bool(found[6]):
        return None
    return -number(found[4]) if found[1] or found[2] or found[3] or found[5] else number(found[4])


NUMERIC = re.compile(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4})")


def orders(words, answer):
    """Which of month-first and day-first give this answer, for a date printed in numbers. None for any other date."""
    found = NUMERIC.fullmatch(words)
    if not found:
        return None
    first, second, year = int(found[1]), int(found[3]), int(found[4])
    return {order for order, month, day in (("mdy", first, second), ("dmy", second, first))
            if answer == f"{year}-{month:02}-{day:02}"}


def dates_of(d):
    """[(answer, words)] for every date on a document."""
    pairs = [(d["values"][c], d["printed"][c]) for c, shape in shapes(d, "values").items() if shape == "date"]
    pairs += [(row[c], words[c]) for row, words in zip(d["rows"], d["printed_rows"])
              for c, shape in shapes(d, "rows").items() if shape == "date"]
    return [(answer, words) for answer, words in pairs if answer is not None]


def number(text):
    return float(text.replace(",", ""))


def sums_hold(d):
    v = {k: number(x) for k, x in d["values"].items() if x is not None and shapes(d, "values")[k] == "amount"}
    close = lambda a, b: abs(a - b) < 0.005
    if d["type"] == "payslip":
        return len(v) < 3 or close(v["net_pay"], v["gross_pay"] - v["total_deductions"])
    if d["type"] == "invoice":
        lines = [(number(r["quantity"]), number(r["unit_price"]), number(r["line_total"])) for r in d["rows"]]
        fine = all(close(q * p, t) for q, p, t in lines)
        if "subtotal" in v:
            fine = fine and close(v["subtotal"], sum(t for _, _, t in lines))
        return fine and (len(v) < 3 or close(v["total"], v["subtotal"] + v["tax"]))
    if d["type"] == "bank_statement":
        if len(v) < 2:
            return True
        running = v["opening_balance"]
        for row in d["rows"]:
            running = round(running + number(row["amount"]), 2)
            if not close(running, number(row["balance"])):
                return False
        return close(running, v["closing_balance"])
    return True


class TheSets(unittest.TestCase):
    def test_how_many_of_each(self):
        self.assertEqual(Counter(d["type"] for d in key("dev")), {name: 10 for name in TYPES})
        self.assertEqual(Counter(d["type"] for d in key("heldout") if d["type"]), {name: 15 for name in TYPES})
        extra = [d for d in key("heldout") if not d["type"]]
        self.assertEqual(Counter(d["problem"] for d in extra), {"more_than_one": 3, "type_unknown": 3})
        for d in typed("dev") + typed("heldout"):
            self.assertIsNone(d["problem"], d["id"])
        for d in extra:
            self.assertEqual((d["values"], d["rows"], d["planted"]), ({}, [], []), d["id"])
        ids = [d["id"] for name in NAMES for d in key(name)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_half_of_each_set_is_scan_like(self):
        self.assertEqual(sum(d["scan"] for d in key("dev")), 20)
        self.assertEqual(sum(d["scan"] for d in typed("heldout")), 30)
        self.assertEqual(sum(d["scan"] for d in key("heldout") if not d["type"]), 3)
        for name in NAMES:
            for kind in TYPES:
                share = [d["scan"] for d in typed(name) if d["type"] == kind]
                self.assertTrue(0.3 <= sum(share) / len(share) <= 0.7, (name, kind))

    def test_two_of_each_types_four_layouts_are_never_seen_in_development(self):
        for kind in TYPES:
            seen = {d["layout"] for d in typed("dev") if d["type"] == kind}
            held = [d["layout"] for d in typed("heldout") if d["type"] == kind]
            self.assertEqual((len(seen), len(set(held))), (2, 4), kind)
            self.assertLess(seen, set(held), kind)
            self.assertGreaterEqual(sum(layout not in seen for layout in held), 6, kind)

    def test_the_planted_cases_are_in_both_sets_in_the_same_proportions(self):
        for name, times in (("dev", 2), ("heldout", 3)):
            planted = [(case, d) for d in key(name) for case in d["planted"]]
            self.assertEqual(Counter(case for case, _ in planted), {case: times for case in CASES}, name)
            for d in key(name):
                self.assertLessEqual(len(d["planted"]), 1, d["id"])
            for case, d in planted:
                with self.subTest(id=d["id"], case=case):
                    self.assertIn(d["type"], CASES[case] or set(TYPES))
                    if case in ("smudged", "handwriting"):
                        self.assertTrue(d["scan"])
                    if case == "row_cut":
                        self.assertEqual(d["pages"], 2)
                    if case == "o_zero":
                        self.assertRegex(d["values"]["invoice_number"], r"^(?=.*O)(?=.*0)")

    def test_every_answer_has_its_columns_and_shape(self):
        for name in NAMES:
            for d in typed(name):
                with self.subTest(d["id"]):
                    self.assertEqual(list(d["values"]), list(shapes(d, "values")))
                    self.assertEqual(list(d["printed"]), list(shapes(d, "values")))
                    for column, answer in d["values"].items():
                        if answer is not None:
                            self.assertIsNotNone(tidy(shapes(d, "values")[column], answer), column)
                            if shapes(d, "values")[column] == "date":
                                self.assertRegex(answer, r"^\d{4}-\d\d-\d\d$")
                    self.assertEqual(len(d["rows"]), len(d["printed_rows"]))
                    self.assertEqual(bool(d["rows"]), bool(shapes(d, "rows")))
                    for row in d["rows"] + d["printed_rows"]:
                        self.assertEqual(list(row), list(shapes(d, "rows")))
        # 33 single values in a set of one of each type, 15 such sets (SPEC section 4).
        self.assertEqual(sum(len(d["values"]) for d in typed("heldout")), 495)

    def test_a_blank_is_the_answer_only_where_it_was_planted(self):
        for name in NAMES:
            for d in typed(name):
                with self.subTest(d["id"]):
                    blanks = [column for column, answer in d["values"].items() if answer is None]
                    self.assertEqual(len(blanks), 1 if set(d["planted"]) & BLANKED else 0, blanks)
                    if "tick_between" in d["planted"]:
                        self.assertEqual(blanks, ["purpose"])
                    for row in d["rows"]:
                        self.assertNotIn(None, row.values())

    def test_the_printed_words_say_the_answer(self):
        for name in NAMES:
            sources = {d["id"]: of_html(d["html"]) for d in planned(name)}
            for d in typed(name):
                pairs = [(shapes(d, "values")[c], d["values"][c], d["printed"][c], False) for c in d["values"] if c != "signed"]
                # A statement with Debit and Credit columns prints money out with no minus sign (SPEC section 15);
                # the running balance, checked below, still pins the sign.
                pairs += [(shapes(d, "rows")[c], row[c], words[c], d["type"] == "bank_statement" and c == "amount")
                          for row, words in zip(d["rows"], d["printed_rows"]) for c in row]
                seen = None if d["scan"] else flat(" ".join(page["visible"] for page in prepared(name, d["file"])["pages"]))
                for shape, answer, words, column_signs in pairs:
                    with self.subTest(id=d["id"], answer=answer, words=words):
                        self.assertEqual(answer is None, words is None)
                        if answer is None:
                            continue
                        if shape == "date":
                            if orders(words, answer) is None:  # a month written as a word
                                self.assertEqual(tidy(shape, words), tidy(shape, answer))
                            else:
                                self.assertTrue(orders(words, answer), "the answer is neither month-first nor day-first")
                        elif shape in ("amount", "number"):
                            said = figure(words)
                            if column_signs and said is not None and said > 0 and float(answer) < 0:
                                said = -said
                            self.assertEqual(said, float(answer))
                        else:
                            self.assertEqual(tidy(shape, words), tidy(shape, answer))
                        self.assertIn(flat(words), sources[d["id"]])
                        if seen is not None:  # a person can see them: hidden words are kept apart by the reader
                            for word in words.split():  # a name that wraps may be broken by the column beside it
                                self.assertIn(flat(word), seen)

    def test_no_value_is_shown_in_small_capitals(self):
        """Names are compared letter for letter, and small capitals read as capitals on the page while the page's
        text keeps the small letters, so no text check can see it."""
        for name in NAMES:
            for d in planned(name):
                with self.subTest(d["id"]):
                    self.assertNotIn("small-caps", d["html"])

    def test_one_document_writes_its_dates_one_way(self):
        """Month first, as US documents do, unless a day over 12 shows otherwise; one date on purpose the other way."""
        for name in NAMES:
            for d in typed(name):
                with self.subTest(d["id"]):
                    ways = [found for answer, words in dates_of(d) if (found := orders(words, answer)) is not None]
                    common = lambda sets: set.intersection({"mdy", "dmy"}, *sets)
                    if "date_order" in d["planted"]:
                        self.assertFalse(common(ways))
                        odd = [n for n in range(len(ways)) if common(ways[:n] + ways[n + 1:])]
                        self.assertTrue(odd, ways)  # leaving one date out, the rest agree
                        self.assertTrue(any(len(ways[n]) == 1 for n in odd), ways)
                    else:
                        self.assertTrue(common(ways), ways)
                    for answer, words in dates_of(d):  # nothing on the page settles it: then it is month first
                        if "date_order" not in d["planted"] and common(ways) == {"mdy", "dmy"} and orders(words, answer):
                            self.assertIn("mdy", orders(words, answer), words)

    def test_the_sums_hold_except_where_one_was_broken_on_purpose(self):
        for name in NAMES:
            for d in typed(name):
                with self.subTest(d["id"]):
                    self.assertEqual(sums_hold(d), "bad_total" not in d["planted"])

    def test_the_names_are_all_on_the_list(self):
        listed = set((SETS / "names.txt").read_text(encoding="utf-8").split("\n"))
        for name in NAMES:
            for d in typed(name):
                for column in NAMED:
                    if d["values"].get(column) is not None:
                        self.assertIn(d["values"][column], listed, (d["id"], column))

    def test_no_held_out_document_repeats_a_development_one(self):
        seen = {json.dumps([d["type"], d["values"]], sort_keys=True) for d in typed("dev")}
        for d in typed("heldout"):
            self.assertNotIn(json.dumps([d["type"], d["values"]], sort_keys=True), seen, d["id"])


class TheFiles(unittest.TestCase):
    def test_the_key_is_the_one_the_code_makes(self):
        for name in NAMES:
            self.assertEqual(key(name), [{k: v for k, v in d.items() if k != "html"} for d in planned(name)], name)

    def test_every_file_is_there_and_the_reader_can_open_it(self):
        for name in NAMES:
            self.assertEqual({p.name for p in (SETS / name).iterdir()}, {"key.json", *(d["file"] for d in key(name))})
            for d in key(name):
                with self.subTest(d["id"]):
                    opened = prepared(name, d["file"])["pages"]
                    self.assertEqual(len(opened), d["pages"])
                    self.assertEqual([page["digital"] for page in opened], [not d["scan"]] * d["pages"])

    def test_the_sets_stay_small_enough_to_keep_in_the_repository(self):
        self.assertLess(sum(p.stat().st_size for name in NAMES for p in (SETS / name).iterdir()), 25_000_000)


if __name__ == "__main__":
    unittest.main()
