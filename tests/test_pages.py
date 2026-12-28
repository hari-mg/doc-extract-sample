"""SPEC section 3, steps 1 and 2 (Take in, Prepare), section 5 (found on the page, page quality), section 10 (PDF limits).

What the code must offer, in doc_extract/pages.py:
  prepare(raw, settings=None) -> {"pages": [page]}, or raises Refused(code); code is a key of "refused" in config/words.json
  page = {"number", "picture": PNG bytes, "width", "height", "digital": it holds text a person can see,
          "words": [{"text", "box": [left, top, right, bottom] as parts of the picture, "hidden": None or why}],
          "visible", "hidden": the text of each kind, "quality": None or {"sharp", "light", "print", "dots", "tilt"}, "poor": [code]}
  source_of(prepared), poor_pages(prepared) -> what check_document takes
"""
import importlib
import io
import json
import math
import time
import unicodedata
import unittest
from types import SimpleNamespace
from unittest import mock

from pdf import grey_picture, pdf, text
from samples import FORM, INVOICE, PAYSLIP, ROOT, STATEMENT, cell, changed, reading

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    import pypdfium2  # noqa: F401
    READY = True
except ImportError:
    READY = False

CHECKS = importlib.import_module("doc_extract.checks")
SAMPLES = {"application_form": FORM, "bank_statement": STATEMENT, "payslip": PAYSLIP, "invoice": INVOICE}


def picture(page):
    return Image.open(io.BytesIO(page["picture"])).convert("RGB")


def saved(image, kind="PNG", **how):
    out = io.BytesIO()
    image.save(out, kind, **how)
    return out.getvalue()


@unittest.skipUnless(READY, "needs the packages in requirements.txt: run with .venv/bin/python")
class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = importlib.import_module("doc_extract.pages")

    def page(self, raw, n=0):
        return self.p.prepare(raw)["pages"][n]

    def amount(self, raw, value, page=1):
        """What the checks say when one reader read this amount on this page, and no sum or second reader helps."""
        kind = {"name": "T", "values": {"net_pay": "amount"}, "rows": {}, "sums": [], "date_pairs": [], "labels": {}}
        prepared = self.p.prepare(raw)
        got = CHECKS.check_document(kind, reading({"net_pay": cell(value, page=page)}), None, source=self.p.source_of(prepared),
                                    poor_pages=self.p.poor_pages(prepared))["values"]["net_pay"]
        return got["state"], got["reasons"]

    def refused(self, raw, **settings):
        with self.assertRaises(self.p.Refused) as caught:
            self.p.prepare(raw, {**self.p.settings(), **settings})
        return caught.exception.code


class Words(Pages):
    """Letters into words, by their places. The engine's own lines are not used: it breaks payslip-boxed.pdf after every letter."""

    def test_every_value_is_found_on_the_eight_pages(self):
        files = sorted((ROOT / "tests" / "pages").glob("*.pdf"))
        self.assertEqual(len(files), 8)
        for file in files:
            kind = file.stem.split("-")[0]
            with self.subTest(file=file.name):
                prepared = self.p.prepare(file.read_bytes())
                self.assertEqual([(p["digital"], p["hidden"], p["quality"]) for p in prepared["pages"]], [(True, "", None)])
                got = CHECKS.check_document(CHECKS.load_type(ROOT / "config" / "types" / f"{kind}.toml"), SAMPLES[kind], None,
                                            source=self.p.source_of(prepared))
                for found in (*got["values"].values(), *(c for r in got["rows"] for c in r.values())):
                    self.assertEqual((found["state"], found["reasons"]), ("Sure", []), found["first"])

    def test_words_are_whole_and_in_their_place(self):
        page = self.page((ROOT / "tests" / "pages" / "payslip-boxed.pdf").read_bytes())
        words = [w["text"] for w in page["words"]]
        self.assertIn("Barrowquay", words)
        self.assertIn("2,337.60", words)
        self.assertIn("Payslip", words)  # set with wide letter spacing
        image, box = picture(page).convert("L"), next(w["box"] for w in page["words"] if w["text"] == "2,337.60")
        left, top, right, bottom = (int(v * s) for v, s in zip(box, (page["width"], page["height"]) * 2))
        self.assertLess(image.crop((left, top, right, bottom)).getextrema()[0], 120)  # ink inside
        self.assertGreater(image.crop((left - 6, top, left - 2, bottom)).getextrema()[0], 200)  # none just outside
        self.assertGreater(image.crop((right + 2, top, right + 6, bottom)).getextrema()[0], 200)

    def test_a_line_that_wraps_in_its_column_stays_together(self):
        raw = pdf(text("Strong white flour,", 60, 700, 9) + text("25 kg", 60, 689, 9) + text("8", 300, 700, 9) + text("24.50", 360, 700, 9))
        self.assertIn("Strong white flour,\n25 kg", self.page(raw)["visible"])

    def test_a_minus_far_from_its_figure_stays_with_it(self):
        for sign, where in (("-", 300), ("(", 300), ("- $", 300), ("$ -", 300), ("-", 420), ("DR", 420), ("Dr", 420), ("- EUR", 300), ("-GBP", 300)):
            column = "".join(text(sign, where, y) + text(v, 360, y) for y, v in ((700, "250.00"), (686, "310.00"), (672, "75.00")))
            with self.subTest(sign=sign, where=where):
                self.assertEqual(self.amount(pdf(text("Loan", 60) + column), "310.00"), ("Needs a check", ["not_on_page"]))
        for label in ("Loan -", "Loan (", "Loan - $"):  # beside the label, not alone in its place
            two = text("Rent -") + text("120.00", 260) + text(label, 60, 686) + text("250.00", 260, 686)
            self.assertEqual(self.amount(pdf(two), "250.00"), ("Needs a check", ["not_on_page"]), label)
        for near in ("#250.00", "250.00 Dr", "-GBP 250.00", "- EUR 250.00", "250.00DR"):
            self.assertEqual(self.amount(pdf(text(near)), "250.00"), ("Needs a check", ["not_on_page"]), near)
        for plain in ("GBP 250.00", "Pay 250.00", "250.00 Drawings"):
            self.assertEqual(self.amount(pdf(text(plain)), "250.00"), ("Sure", []), plain)

    def test_a_letter_the_file_gives_no_meaning_for_is_not_passed_over(self):
        for code in ("0000", "0020", "00A0", "00AD", "2015", "02D7", "200B", "E000", "FFFD", "FEFF"):
            with self.subTest(code=code):
                self.assertEqual(self.amount(pdf(text("Loan -250.00"), means={"-": code}), "250.00"), ("Needs a check", ["not_on_page"]))
                self.assertEqual(self.amount(pdf(text("Loan 1250.00"), means={"1": code}), "250.00"), ("Needs a check", ["not_on_page"]))
                self.assertEqual(self.amount(pdf(text("Loan") + text("-", 200) + text("250.00", 260), means={"-": code}), "250.00")[0], "Needs a check")
        self.assertEqual(self.amount(pdf(text("Loan $951,440.17"), means={"4": "0000"}), "951")[0], "Needs a check")
        self.assertEqual(self.amount(pdf(text("Loan 1250.00"), names="49 /g123"), "250.00")[0], "Needs a check")
        self.assertEqual(self.amount(pdf(text("Loan\xa0250.00")), "250.00"), ("Sure", []))  # a real wide space
        self.assertEqual(self.amount(pdf(text("Loan \xad250.00")), "-250.00"), ("Sure", []))
        self.assertEqual(self.amount(pdf(text("Loan -250.00"), means={"-": "00AD"}), "-250.00"), ("Sure", []))

    def test_one_shape_for_two_or_three_letters(self):
        for word, means in (("O\x01ce", "006600660069"), ("O\x01ce", "FB03"), ("Be\x01y", "00740074"), ("Mar\x01n", "00740069")):
            whole = word.replace("\x01", "".join(chr(int(means[n:n + 4], 16)) for n in range(0, len(means), 4)))
            with self.subTest(whole=whole):
                self.assertEqual(self.page(pdf(text(word + " 5.00"), means={"\x01": means}, names="1 /W"))["visible"], unicodedata.normalize("NFKC", whole) + " 5.00")

    def test_narrow_letters(self):
        for tz in (100, 90, 82, 70, 60):
            self.assertEqual(self.page(pdf(text("Phillip Williams 1,111.10", how=f"{tz} Tz")))["visible"], "Phillip Williams 1,111.10", tz)
        self.assertEqual(self.page(pdf(text("8 24.50 196.00", how="-2 Tw")))["visible"], "8 24.50 196.00")

    def test_figures_in_two_cells_do_not_join(self):
        for gap in (1, 1.5, 2, 4):
            drawn = text("100", 60) + text("250.00", 60 + 20.02 + gap)
            self.assertNotIn("100250", self.page(pdf(drawn))["visible"], gap)

    def unsure(self, raw, *figures):
        """No reading of this print passes on its own."""
        for figure in figures:
            self.assertEqual(self.amount(raw, figure), ("Needs a check", ["not_on_page"]), figure)

    def test_figures_that_may_or_may_not_be_one_pass_as_neither(self):
        for gap in (0.6, 0.8, 1, 1.5):
            with self.subTest(gap=gap):
                self.unsure(pdf(text("1", 60) + text("250.00", 66.67 + gap)), "250.00", "1250.00")
        for wide in (0.8, 1.2, 3, 8, 12):  # each digit on its own, as in the boxes of a form
            places = [60 + sum((3.336 if c == "." else 6.672) + wide for c in "1250.00"[:i]) for i in range(7)]
            with self.subTest(wide=wide):
                self.unsure(pdf("".join(text(c, x) for c, x in zip("1250.00", places))), "1", "0", "0.0", "50.0")
        self.unsure(pdf(text("Amount"), form="/V (40000) /MaxLen 8 /Ff 16777216"), "4", "0")
        self.unsure(pdf(text("1250.00", how="4 Tc")), "1", "0", "0.0")
        self.unsure(pdf(text("1", 60) + text("7", 78)), "1", "7")
        for size, wide, high in ((10, 19.85, 14), (9, 17, 13)):  # two rows of boxes, read column by column
            rows = "".join(text(c, 60 + wide * i, 600 - high * j, size) for j, row in enumerate(("41205", "38917")) for i, c in enumerate(row))
            self.unsure(pdf(rows), *"4120538917")
        self.assertEqual(self.amount(pdf(text("1250.00", how="1.2 Tc")), "1250.00"), ("Sure", []))  # set wide, but in one piece
        for one, x, rest, y, size in (("1", 60, "250.00", 700, 10), ("1", 60, "250.00", 701.8, 12), ("1", 60, "250.00", 698.2, 12)):  # not set alike
            with self.subTest(y=y, size=size):
                self.unsure(pdf(text(one, x, 700, size) + text(rest, x + 0.556 * size, y)), "250.00", "1250.00", "1")
        self.assertEqual(self.amount(pdf(text("3", 60) + text("4", 100)), "3"), ("Sure", []))  # two columns, not two boxes
        for plain in (text("8", 60) + text("24.50", 90), text("Pay 8 of 12") + text("24.50", 200)):
            self.assertEqual(self.amount(pdf(plain), "24.50"), ("Sure", []))

    def test_slanted_print_confirms_nothing(self):
        for degrees in (15, 30, 45, 60, 75, 100, 200, 340):
            a = math.radians(degrees)
            raw = pdf(text("Total 319.00") + f"BT /F1 12 Tf {math.cos(a):.4f} {math.sin(a):.4f} {-math.sin(a):.4f} {math.cos(a):.4f} 300 400 Tm (2500) Tj ET")
            page = self.page(raw)
            with self.subTest(degrees=degrees):
                self.assertEqual(page["visible"], "Total 319.00")
                self.assertEqual([w["hidden"] for w in page["words"] if w["text"] != "319.00" and w["text"] != "Total"], ["slanted"])
                self.unsure(raw, "2500", "250", "0")
        for degrees in (1, 3, 91, 179):  # a page put in slightly askew
            a = math.radians(degrees)
            self.assertEqual(self.page(pdf(f"BT /F1 12 Tf {math.cos(a):.4f} {math.sin(a):.4f} {-math.sin(a):.4f} {math.cos(a):.4f} 300 400 Tm (2500 1,100.00) Tj ET"))["visible"], "2500 1,100.00", degrees)

    def test_leaning_letters_keep_every_letter(self):
        for lean in (0.2, 0.3):  # italics made by leaning, where the places of neighbours overlap
            for words in ("Raffles Coffee Jeff Cliff", "Total 2,337.60 1,100.00", "P. J. Fifer, Fjell"):
                self.assertEqual(self.page(pdf(f"BT /F1 12 Tf 1 0 {lean} 1 60 600 Tm ({words}) Tj ET"))["visible"], words)

    def test_italic_fonts_keep_every_letter(self):
        for font in ("Times-Italic", "Times-BoldItalic", "Helvetica-Oblique"):
            for size in (7, 9, 12):
                for words in ("Jeff Cliff", "Raffles Coffee", "Griffith & Co", "Fjell Office", "P. J. Fifer", "Total 2,337.60", "1,100.00 -7,777.00"):
                    with self.subTest(font=font, size=size, words=words):
                        self.assertEqual(self.page(pdf(text(words, size=size), font=font))["visible"], words)

    def test_print_a_font_calls_a_space_is_found_whichever_way_the_line_runs(self):
        for way in ("1 0 0 1", "0 1 -1 0", "-1 0 0 -1", "0 -1 1 0"):
            raw = pdf(text("Loan") + f"BT /F1 12 Tf {way} 300 400 Tm (-250.00) Tj ET", means={"-": "0020"})
            within = pdf(f"BT /F1 12 Tf {way} 300 400 Tm (Loan -250.00 paid) Tj ET", means={"-": "0020"})
            with self.subTest(way=way):
                self.unsure(raw, "250.00")
                self.unsure(within, "250.00")

    def test_print_without_a_letter_before_a_date_or_a_code(self):
        kind = {"name": "T", "values": {"day": "date", "code": "text"}, "rows": {}, "sums": [], "date_pairs": [], "labels": {}}
        for code in ("0020", "0000"):
            prepared = self.p.prepare(pdf(text("Date 31 Oct 2026") + text("Account 34471", 60, 600), means={"3": code}))
            got = CHECKS.check_document(kind, reading({"day": cell("2026-10-01", words="1 Oct 2026"), "code": cell("4471")}), None,
                                        source=self.p.source_of(prepared), poor_pages=self.p.poor_pages(prepared))["values"]
            for name in ("day", "code"):
                with self.subTest(code=code, name=name):
                    self.assertEqual(got[name]["state"], "Needs a check")

    def test_a_figure_with_any_mark_between_its_parts_does_not_pass_in_part(self):
        for mark in ("'", "\u2018", "\u2019", "`", "\u00b4", ":", "|", '"', "\u201c", "\u00b7", "=", "~", "*", "\u02d9", "' ", " '", "\u2019 ", " \u2019", " . ", ". ", " ,", ", ", "''", "$", "("):
            with self.subTest(mark=mark):
                self.assertEqual([self.whole(f"1{mark}250.00", part) for part in ("1", "250.00")], ["Needs a check"] * 2)
        for shown, part in (("250 .50", "250"), ("12 ,50", "12"), ("250'000.00", "250"), *((f"2.5{word}", "2.5") for word in (
                " million", " millions", " Million", "-million", "million", " lakh", " lakhs", " lac", " lacs", " crore", " crores", " thousands", " mil", " mn", " mio", " bn", " k", "k", " K", " M", "M", " million. Costs fell", " lakhs. Paid", " crore. The bank", " Mio. EUR", " k. Net", " Cr", " L", " trillion", " tn", " MM", " (million)", " USD million")),
                            ("12 Cr", "12")):
            with self.subTest(shown=shown):
                self.assertEqual(self.whole(shown, part), "Needs a check")

    def test_a_mark_that_parts_two_figures_does_no_harm(self):
        for shown, part in (("Net: 250.00", "250.00"), ("'250.00'", "250.00"), ("| 250.00 |", "250.00"), ("Tax 10% 29.00", "29.00"), ("Qty 4 23.50 94.00", "23.50"), ("Qty 4 23.50 94.00", "4"), ("8 $124.50 $996.00", "124.50"), ("8 $124.50 $996.00", "8"),
                            ("8 \u00a324.50", "24.50"), ("8 | 124.50 | 996.00", "124.50"), ("204: 319.00", "319.00"), ("36 (3 years)", "36"), ("(1) 250.00", "250.00"), ("8 @ 24.50 = 196.00", "24.50"),
                            ("8 @ 24.50 = 196.00", "8"), ("250.00 CR", "250.00"), ("1,250.00 Cr", "1,250.00"),
                            *((line, "29.00") for line in ("Tax (10%) 29.00", "GST (9%) $29.00", "GST 9%: 29.00", "250.00 + 29.00 = 279.00", "Box [8] 29.00", "Invoice 204: $29.00", "250.00\u20ac 29.00\u20ac", "8 | $29.00 | $996.00")),
                            ("8 @ $24.50 = $196.00", "8"), ("8 @ $24.50 = $196.00", "24.50"), ("8 @ $24.50 = $196.00", "196.00"), ("$250.00 ($29.00 tax)", "250.00"), ("36 months", "36"), ("36\nK Barrow", "36")):
            with self.subTest(shown=shown, part=part):
                self.assertEqual(self.whole(shown, part), "Sure")

    def whole(self, shown, part):
        """The same as amount(), from text alone."""
        kind = {"name": "T", "values": {"net_pay": "amount"}, "rows": {}, "sums": [], "date_pairs": [], "labels": {}}
        return CHECKS.check_document(kind, reading({"net_pay": cell(part)}), None, source={1: {"visible": "Net " + shown, "hidden": ""}}, poor_pages=[])["values"]["net_pay"]["state"]

    def test_a_joined_letter_keeps_all_its_letters(self):
        for size in (5, 7, 9, 12):
            with self.subTest(size=size):
                page = self.page(pdf(text("WolW TraWic", size=size), means={"W": "00660066"}))
                self.assertEqual((page["visible"], page["hidden"]), ("ffolff Traffic", ""))
        # Some fonts, Seravek at 7 points for one, give both letters one start on the line but each its own place.
        one = {"text": "f", "along": 65.32, "from": 65.4, "to": 67.08, "size": 7, "line": 0, "run": 1, "joined": 0, "hidden": None, "space": False}
        self.assertEqual([len(word) for word in self.p._words([one, {**one, "from": 67.08, "to": 68.76}])], [2])

    def test_a_sign_before_any_currency_is_seen(self):
        for shown in ("-S$250.00", "- S$250.00", "(S$250.00", "-A$250.00", "-HK$ 250.00", "-R$250.00", "-Rs 250.00", "-Rs.250.00", "-RM 250.00", "-kr 250.00", "- kr. 250.00", "-USD250.00"):
            with self.subTest(shown=shown):
                self.unsure(pdf(text(shown)), "250.00")
        self.unsure(pdf(text("- S$") + text("250.00", 200)), "250.00")
        for shown in ("S$250.00", "Rs 250.00", "RM 250.00", "pre-tax 250.00", "Loan - paid 250.00"):
            self.assertEqual(self.amount(pdf(text(shown)), "250.00"), ("Sure", []), shown)

    def test_raised_cents_belong_to_the_figure(self):
        for big, small in ((12, 7), (12, 8), (12, 9), (14, 10), (20, 14), (20, 15), (12, 10)):
            for rise in (0.716 * (big - small), 2, big / 3):
                with self.subTest(big=big, small=small, rise=rise):
                    self.unsure(pdf(f"BT /F1 {big} Tf 60 600 Td (Total 250) Tj /F1 {small} Tf {rise:.2f} Ts (50) Tj ET"), "250", "25050", "50")
                    self.unsure(pdf(f"BT /F1 {big} Tf 60 600 Td (Total 250) Tj /F1 {small} Tf {rise:.2f} Ts (.50) Tj ET"), "250", "250.50")
        for whole, raised in (("250.", "50"), ("250,", "50"), ("250", "50*"), ("250", ".50CR"), ("250", "-50"), ("250", "(50)"), ("250", "50/100")):
            with self.subTest(whole=whole, raised=raised):
                raised = raised.replace("(", "\\(").replace(")", "\\)")
                self.unsure(pdf(f"BT /F1 12 Tf 60 600 Td (Total {whole}) Tj /F1 7 Tf 4 Ts ({raised}) Tj ET"), "250")
        self.assertEqual(self.amount(pdf("BT /F1 12 Tf 60 600 Td (Total 250.00) Tj /F1 7 Tf 5 Ts (1) Tj ET"), "250.00"), ("Sure", []))  # a footnote

    def test_figures_in_tight_columns_are_apart_but_one_grouped_by_a_space_is_not(self):
        row = text("8", 60) + text("124.50", 60 + 6.672 + 8) + text("996.00", 60 + 6.672 + 8 + 36.7 + 8)
        for value in ("8", "124.50", "996.00"):
            self.assertEqual(self.amount(pdf(row), value), ("Sure", []), value)
        self.unsure(pdf(row), "8,124.50", "8124.50")
        for font in ("Helvetica", "Courier"):  # one piece of print; the second has a wide space
            self.unsure(pdf(text("8 124.50"), font=font), "8", "124.50")
        self.unsure(pdf(text("8", 60) + text("124.50", 60 + 6.672 + 3.3)), "8", "124.50")  # a space, drawn in two pieces
        for size in (7, 9, 12):  # a wide space, each word a piece of its own
            step = 0.6 * size
            words = lambda *all: "".join(text(w, 60 + step * n, size=size) for n, w in all)
            for raw, figures in ((words((0, "Total"), (6, "1"), (8, "250.00")), ("1", "250.00")), (words((0, "Loan"), (5, "40"), (8, "000"), (12, "paid")), ("40",)),
                                 (words((0, "Net"), (4, "12"), (7, "345.60"), (14, "EUR")), ("12", "345.60"))):
                self.unsure(pdf(raw, font="Courier"), *figures)
        one = {"text": "1", "from": 0, "to": 3, "run": 1}  # a narrow 1, as in some fonts: the wider digit counts
        self.assertEqual(self.p._between(one, {"text": "2", "from": 8, "to": 14, "run": 2}), " ")
        for gap in (0.55, 0.7, 0.8):  # a mark says that both are one figure, however far apart
            self.unsure(pdf(text("1,") + text("250.00", 60 + 10 + 12 * gap)), "1", "250.00")
            self.unsure(pdf(text("250") + text(".50", 60 + 20 + 12 * gap)), "250")

    def test_letters_drawn_one_by_one_and_tight_or_wide_spacing(self):
        one_by_one = "".join(text(c, 60 + 7 * i, 700, 12) for i, c in enumerate("LM20417"))
        self.assertIn("LM20417", self.page(pdf(one_by_one))["visible"])
        self.assertIn("Net pay due", self.page(pdf(text("Net pay due", how="-0.3 Tc")))["visible"])
        self.assertIn("Net pay due", self.page(pdf(text("Net pay due", how="1.2 Tc")))["visible"])
        self.assertIn("Net pay", self.page(pdf("BT /F1 12 Tf 60 700 Td [(Net) -400 (pay)] TJ ET"))["visible"])  # no space letter at all

    def test_text_turned_on_its_side(self):
        self.assertIn("Reference LM-20417", self.page(pdf("BT /F1 12 Tf 0 1 -1 0 80 300 Tm (Reference LM-20417) Tj ET"))["visible"])

    def test_a_turned_page_gives_an_upright_picture_and_matching_places(self):
        page = self.page(pdf(text("Total 319.00"), page_extra="/Rotate 90"))
        self.assertGreater(page["width"], page["height"])
        self.assertIn("Total 319.00", page["visible"])
        left, top, right, bottom = next(w["box"] for w in page["words"] if w["text"] == "319.00")
        w, h = page["width"], page["height"]
        self.assertLess(picture(page).convert("L").crop((int(left * w), int(top * h), int(right * w), int(bottom * h))).getextrema()[0], 120)

    def test_bold_made_by_printing_twice_is_read_once(self):
        for by in (0.1, 0.4, 0.6, 1, 1.5):
            self.assertEqual(self.page(pdf(text("Total 311.00") + text("Total 311.00", 60 + by, 700 + by / 2)))["visible"], "Total 311.00", by)
        self.assertEqual(self.page(pdf(text("Total 311.00") + text("Total 311.00", size=12.2)))["visible"], "Total 311.00")

    def test_a_filled_in_form_field_with_no_stored_picture_is_read(self):
        page = self.page(pdf(text("Amount asked"), form="/V (40,000)"))
        self.assertIn("40,000", page["visible"])

    def test_a_filled_in_form_field_is_read(self):
        look = ("/Type /XObject /Subtype /Form /BBox [0 0 200 20]", b"BT /F1 12 Tf 2 5 Td (40,000) Tj ET")
        page = self.page(pdf(text("Amount asked"), annots=[look]))
        self.assertIn("40,000", page["visible"])
        left, top, right, bottom = next(w["box"] for w in page["words"] if w["text"] == "40,000")
        self.assertTrue(0.25 < top < bottom < 0.32, (top, bottom))


class Hidden(Pages):
    """A word nobody can see is kept apart, with the reason, and never confirms a value."""

    def both(self, drawn, **how):
        page = self.page(pdf(text("Total 319.00") + drawn, **how))
        self.assertIn("Total 319.00", page["visible"])
        return page

    def test_each_way_of_hiding_text(self):
        alpha = "/Clear << /ca 0.02 /CA 0.02 >>"
        cover = "1 g 50 590 300 30 re f\n"
        for name, drawn, how in (
                ("white on white", text("Pay 999.00", 60, 600, how="1 g"), {}),
                ("nearly white", text("Pay 999.00", 60, 600, how="0.97 g"), {}),
                ("no ink at all", text("Pay 999.00", 60, 600, how="3 Tr"), {}),
                ("see-through", text("Pay 999.00", 60, 600, how="/Clear gs"), {"states": alpha}),
                ("tiny", text("Pay 999.00", 60, 600, 1), {}),
                ("off the page", text("Pay 999.00", 700, 600), {}),
                ("above the page", text("Pay 999.00", 60, 900), {}),
                ("under a white box", text("Pay 999.00", 60, 600) + cover, {}),
                ("under a picture", text("Pay 999.00", 60, 600) + "q 300 0 0 30 50 590 cm /Im1 Do Q\n", {"things": grey_picture()}),
                ("cut away", "q 0 0 10 10 re W n " + text("Pay 999.00", 60, 600) + "Q\n", {}),
                ("same colour as its box", "0.2 0.4 0.6 rg 50 590 300 30 re f\n" + text("Pay 999.00", 60, 600, how="0.2 0.4 0.6 rg"), {}),
                ("white under other text", text("Pay 999.00", 60, 600, how="1 g") + text("Thanks for all", 60, 600), {})):
            with self.subTest(name=name):
                page = self.both(drawn, **how)
                self.assertNotIn("999", page["visible"])
                self.assertIn("999", page["hidden"])
                self.assertTrue(all(w["hidden"] for w in page["words"] if "999" in w["text"]))

    def test_the_reason_is_told(self):
        for why, drawn in (("no_ink", text("999", how="3 Tr")), ("off_page", text("999", 700)), ("tiny", text("999", size=1)),
                           ("colour", text("999", how="1 g")), ("covered", text("999") + "q 1 g 50 690 100 30 re f Q ")):
            self.assertEqual([w["hidden"] for w in self.page(pdf(text("Total", 60, 500) + drawn))["words"]], [None, why])

    def test_hardly_seen_or_partly_covered_is_not_trusted(self):
        eights, states = text("800.00", 60, 700, 14), "/Faint << /ca 0.1 /CA 0.1 >> /Veil << /ca 0.8 >>"
        for name, drawn in (
                ("pale grey", text("800.00", how="0.905 g")), ("pale yellow", text("800.00", how="1 1 0.88 rg")), ("one tenth ink", text("800.00", how="/Faint gs")),
                ("dark blue on black", "q 0 g 50 690 100 30 re f Q " + text("800.00", how="0 0 0.4 rg")),
                ("lower half", eights + "q 1 g 50 690 300 14 re f Q "), ("upper half", eights + "q 1 g 50 705.5 300 14 re f Q "),
                ("left of the 8", eights + "q 1 g 50 690 14 30 re f Q "), ("stripes", eights + "q 1 g " + "".join(f"50 {699 + 2 * n} 200 0.9 re f " for n in range(7)) + "Q "),
                ("lower half under a veil", eights + "q /Veil gs 1 g 50 690 300 15 re f Q "),
                ("white, striped over", "q 0.1 g 50 690 100 30 re f Q " + text("800.00", 60, 700, 14, how="1 g") + "q 0.1 g " + "".join(f"50 {699 + 2 * n} 200 0.9 re f " for n in range(7)) + "Q "),
                ("struck out thickly", eights + "q 0 g 50 703 100 3 re f Q "), ("cut in half", "q 50 690 300 15 re W n " + eights + "Q ")):
            with self.subTest(name=name):
                self.assertEqual(self.amount(pdf(text("Total", 60, 500) + drawn, states=states), "800.00"), ("Needs a check", ["not_on_page"]))

    def test_a_figure_with_a_part_hidden_does_not_pass_as_a_shorter_one(self):
        for name, raw, value in (
                ("stamp over the start", pdf(text("Net 1,250.00", 60, 700) + "q 1 0 0 rg 82 695 10.5 20 re f Q "), "250.00"),
                ("first figure without ink", pdf(text("Net") + "BT /F1 12 Tf 60 600 Td 3 Tr (1) Tj 0 Tr (50.00) Tj ET"), "50.00"),
                ("cut by the page edge", pdf(text("Net", 90, 500) + text("1999.00", 60), page_extra="/CropBox [66 0 595 842]"), "999.00"),
                ("last figures covered", pdf(text("Net 250.75") + "q 1 g 109 690 30 30 re f Q "), "250")):
            with self.subTest(name=name):
                self.assertEqual(self.amount(raw, value), ("Needs a check", ["not_on_page"]))

    def test_two_black_texts_in_one_place(self):
        seen = self.both(text("Pay 940.00", 60, 600) + text("Pay 310.00", 60, 600))["visible"]
        self.assertNotIn("940", seen)
        self.assertNotIn("310", seen)
        for x, y, size in ((60, 604.3, 12), (62, 603.7, 10), (61, 605, 10)):  # half a line higher, so on a line of its own
            seen = self.both(text("Pay 940.00", 60, 600) + text("Pay 310.00", x, y, size))["visible"]
            self.assertEqual([c for c in "94" if c in seen.replace("Total 319.00", "")], [], (x, y, size))

    def test_one_figure_printed_twice_at_two_sizes_does_not_pass_as_a_shorter_one(self):
        for words, short, size, by in (("Total 311.75", "3", 10, 0), ("Total 311.75", "311", 10.5, 2), ("Total 311.75", "311", 11.5, 0), ("Net 1250.50", "1", 9, 3), ("Total 311.75", "3", 9, 3)):
            with self.subTest(words=words, size=size, by=by):
                self.assertEqual(self.amount(pdf(text("Paid", 60, 500) + text(words) + text(words, 60 + by, 700, size)), short), ("Needs a check", ["not_on_page"]))

    def test_text_inside_a_drawing_of_its_own_is_seen(self):
        drawing = {"Fm1": ("/Type /XObject /Subtype /Form /BBox [0 0 600 800]", text("Pay 940.00", 60, 600).encode())}
        self.assertEqual(self.both("/Fm1 Do\n", things=drawing)["visible"], "Total 319.00\nPay 940.00")

    def test_two_texts_on_top_of_each_other_are_not_trusted(self):
        page = self.both(text("Pay 999.00", 60, 600) + "1 g 50 590 300 30 re f\n0 g\n" + text("Pay 111.00", 60, 600))
        self.assertNotIn("999", page["visible"])

    def test_one_hidden_letter_does_not_join_the_figure(self):
        page = self.both("BT /F1 12 Tf 60 600 Td (1) Tj 3 Tr (9) Tj 0 Tr (50.00) Tj ET\n")
        self.assertNotIn("1950.00", page["visible"])
        self.assertNotIn("150.00", page["visible"])

    def test_text_people_can_see_is_not_hidden(self):
        for name, drawn, how in (
                ("white on a dark box", "0.1 0.2 0.3 rg 50 590 300 30 re f\n" + text("Pay 999.00", 60, 600, how="1 g"), {}),
                ("grey", text("Pay 999.00", 60, 600, how="0.6 g"), {}), ("pale red", text("Pay 999.00", 60, 600, how="1 0.5 0.5 rg"), {}),
                ("dark outline, white inside", text("Pay 999.00", 60, 600, 24, how="1 Tr 1 g 0 G"), {}),
                ("underlined and in a tight box", text("Pay 999.00", 60, 600) + "0.5 w 60 598.5 70 0 l S 58 597.5 72 13 re S\n", {}), ("yellow", text("Pay 999.00", 60, 600, how="0.8 0.6 0 rg"), {}),
                ("small print", text("Pay 999.00", 60, 600, 5), {}), ("outline only", text("Pay 999.00", 60, 600, 24, how="1 Tr"), {}),
                ("on a picture", "q 300 0 0 30 50 590 cm /Im1 Do Q\n" + text("Pay 999.00", 60, 600), {"things": grey_picture(shade=200)}),
                ("bold and light together", text("Pay 999.00", 60, 600, how="2 Tr"), {})):
            with self.subTest(name=name):
                page = self.both(drawn, **how)
                self.assertIn("Pay 999.00", page["visible"])
                self.assertEqual(page["hidden"], "")

    def test_a_hidden_part_a_little_way_off_still_counts(self):
        for gap in (1, 3, 5):
            for how in ("1 g", "3 Tr", "0.95 g"):
                with self.subTest(gap=gap, how=how):
                    self.assertEqual(self.amount(pdf(text("Total 100.") + text("10", 111.4 + gap, how=how)), "100")[0], "Needs a check")
        twice = text("Total 100") + text("Total 100", 61, 700, 11.9)  # bold made by printing twice: the second print is the one beside it
        self.assertEqual(self.amount(pdf(twice + text("10", 113.4, how="1 g")), "100")[0], "Needs a check")
        self.assertEqual(self.amount(pdf(text("Total 100.10") + text("draft", 130, how="1 g")), "100.10"), ("Sure", []))
        self.assertEqual(self.amount(pdf(text("8", 150, how="1 g") + text("250.00", 200)), "250.00"), ("Sure", []))  # in another column

    def test_print_squashed_into_one_place_is_not_trusted(self):
        self.assertEqual(self.page(pdf(text("Total", 60, 600) + text("1250", how="-4 Tc")))["visible"], "Total")
        self.assertEqual(self.page(pdf(text("Total", 60, 600) + text("m") + text("w", 62.4)))["visible"], "Total")
        for tight in (-5.5, -6, -6.3):
            for words in ("1250.00", "50505", "nnuunn"):
                with self.subTest(tight=tight, words=words):
                    self.assertEqual(self.page(pdf(text("Total", 60, 600) + text(words, how=f"{tight} Tc")))["visible"], "Total")

    def test_what_is_left_of_two_names_in_one_place_is_not_a_name(self):
        for one, two, x, y, size in (("Orla Tennick", "Mill Supplies", 109.8, 702, 10), ("Paper sacks", "2,337.60", 111.4, 702, 9)):
            with self.subTest(one=one, two=two):
                seen = self.page(pdf(text("Total", 60, 600) + text(one) + text(two, x, y, size)))["visible"].split()
                self.assertEqual([word for word in (one + " " + two).split()[:2] if word in seen], [])

    def test_hidden_words_do_not_confirm_a_value(self):
        raw = pdf(text("Amount asked 4,000") + text("40,000", 60, 600, how="1 g"))
        read = changed(FORM, amount_asked="40,000")
        got = CHECKS.check_document(CHECKS.load_type(ROOT / "config" / "types" / "application_form.toml"), read, read,
                                    source=self.p.source_of(self.p.prepare(raw)))
        self.assertEqual(got["values"]["amount_asked"]["reasons"], ["not_on_page"])


class Scans(Pages):
    def scan(self, size=(1240, 1754), ink=20, paper=250):
        image = Image.new("L", size, paper)
        draw = ImageDraw.Draw(image)
        for n in range(30):
            draw.text((120, 150 + 45 * n), f"Row {n}   Card takings   {n * 37}.50   1,{n:03}.00", fill=ink, font_size=28)
        return image

    def test_png_and_jpg(self):
        for kind in ("PNG", "JPEG"):
            page = self.page(saved(self.scan(), kind))
            self.assertEqual((page["digital"], page["words"], page["poor"], page["width"]), (False, [], [], 1240))
        prepared = self.p.prepare(saved(self.scan()))
        self.assertEqual(self.p.source_of(prepared), {1: None})

    def test_a_photo_taken_sideways_is_turned(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        page = self.page(saved(self.scan(), "JPEG", exif=exif.tobytes()))
        self.assertEqual((page["width"], page["height"]), (1754, 1240))

    def test_a_clear_background_becomes_white_paper(self):
        image = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
        ImageDraw.Draw(image).text((50, 50), "Total", fill=(0, 0, 0, 255), font_size=40)
        self.assertEqual(picture(self.page(saved(image))).getpixel((5, 5)), (255, 255, 255))

    def test_a_scan_with_a_machines_own_text_under_it_is_still_a_scan(self):
        raw = pdf("q 595 0 0 842 0 0 cm /Im1 Do Q\n0 g 60 690 200 20 re f\n" + text("Total 319.00", how="3 Tr"), things=grey_picture(shade=230))
        prepared = self.p.prepare(raw)
        self.assertEqual((prepared["pages"][0]["digital"], self.p.source_of(prepared)), (False, {1: None}))

    def test_a_scanned_page_in_a_digital_file_is_not_held_to_the_page_check(self):
        raw = pdf(text("Total 319.00"), "q 595 0 0 842 0 0 cm /Im1 Do Q\n0 g 60 690 200 20 re f\n", things=grey_picture(shade=230))
        source = self.p.source_of(self.p.prepare(raw))
        self.assertIsNone(source[2])
        read = changed(PAYSLIP, employer=cell("Barrowquay Bakery", page=2), employee=cell("Odile Tennick", page=1),
                       pay_date=cell("2026-10-30", "30 Oct 2026", page=9))
        got = CHECKS.check_document(CHECKS.load_type(ROOT / "config" / "types" / "payslip.toml"), read, read, source=source)["values"]
        self.assertEqual([got[c]["reasons"] for c in ("employer", "employee", "pay_date")], [[], ["not_on_page"], ["not_on_page"]])

    def test_a_date_on_a_scan_still_tells_the_order_of_another(self):
        read = changed(INVOICE, invoice_date=cell("2026-10-23", "23/10/2026"), due_date=cell("2026-11-03", "03/11/2026"))
        got = CHECKS.check_document(CHECKS.load_type(ROOT / "config" / "types" / "invoice.toml"), read, read, source={1: None})["values"]
        self.assertEqual([got[c]["reasons"] for c in ("invoice_date", "due_date")], [[], []])

    def poor(self, image):
        """What the measures say of a picture, without the way in and out of a process of its own."""
        quality = importlib.import_module("doc_extract.quality")
        return quality.poor(quality.measure(image), self.p.settings())

    def test_a_poor_scan_is_flagged_and_says_how(self):
        good = self.scan()
        shadow = Image.linear_gradient("L").resize(good.size).point(lambda v: 40 + v * 215 // 255)
        self.assertEqual(self.page(saved(good.filter(ImageFilter.GaussianBlur(6)).rotate(8, fillcolor=250)))["poor"], ["blurred", "tilted"])
        for poor, image in ((["faint"], self.scan(ink=212)), (["blurred"], good.filter(ImageFilter.GaussianBlur(6))), (["dark"], good.point(lambda v: v // 4)),
                            (["dark"], Image.composite(good, Image.new("L", good.size, 0), shadow)),
                            (["tilted"], good.rotate(8, fillcolor=250)), (["tilted"], good.rotate(-8, fillcolor=250)),
                            ([], good), ([], good.rotate(1, fillcolor=250)), ([], good.filter(ImageFilter.GaussianBlur(0.7))),
                            ([], good.point(lambda v: v * 9 // 10))):
            with self.subTest(poor=poor):
                self.assertEqual(self.poor(image), poor)

    def test_grain_from_a_camera_does_not_hide_blur(self):
        for grain, blur, poor in ((6, 0, []), (18, 0.8, []), (6, 3.5, ["blurred"]), (18, 3.5, ["blurred"]), (18, 6, ["blurred"])):
            image = self.scan().filter(ImageFilter.GaussianBlur(blur))
            with self.subTest(grain=grain, blur=blur):
                self.assertEqual(self.poor(ImageChops.add(image, Image.effect_noise(image.size, grain), 1, -128)), poor)

    def test_a_page_blurred_in_one_part_is_flagged(self):
        good = self.scan()
        half = Image.new("L", good.size, 0)
        half.paste(255, (0, good.height * 6 // 10, good.width, good.height))
        self.assertEqual(self.poor(Image.composite(good.filter(ImageFilter.GaussianBlur(5)), good, half)), ["blurred"])

    def test_worse_pages_measure_worse(self):
        good, quality = self.scan(), importlib.import_module("doc_extract.quality")
        sharp = [quality.measure(good.filter(ImageFilter.GaussianBlur(r)))["sharp"] for r in (0, 1, 2, 4, 8)]
        self.assertEqual(sharp, sorted(sharp, reverse=True))
        for angle in (-6, 3, 4.5):
            self.assertAlmostEqual(quality.measure(good.rotate(angle, fillcolor=250))["tilt"], angle, delta=0.3)

    def test_grain_on_a_nearly_empty_page_is_not_blur(self):
        image = Image.new("L", (1240, 1754), 235)
        ImageDraw.Draw(image).text((120, 150), "Total 319.00 due on receipt", fill=20, font_size=28)
        self.assertEqual(self.poor(ImageChops.add(image, Image.effect_noise(image.size, 18), 1, -128)), [])
        blurred = image.filter(ImageFilter.GaussianBlur(3.5))
        self.assertIn("blurred", self.poor(ImageChops.add(blurred, Image.effect_noise(image.size, 18), 1, -128)))  # nor does grain hide it

    def test_a_dense_table_slightly_turned_is_not_blur(self):
        image = Image.new("L", (1240, 1754), 250)
        draw = ImageDraw.Draw(image)
        for n in range(68):
            draw.line((40, 40 + 25 * n, 1200, 40 + 25 * n), fill=30, width=2)
            for m in range(8):
                draw.text((48 + 145 * m, 43 + 25 * n), f"{n * 37 + m}.50 {m}", fill=20, font_size=20)
        for m in range(9):
            draw.line((40 + 145 * m, 40, 40 + 145 * m, 1715), fill=30, width=2)
        for angle in (0, 0.5, 1.5, 3):
            self.assertEqual(self.poor(image.rotate(angle, Image.Resampling.BICUBIC, fillcolor=250)), [], angle)

    def test_a_page_far_turned_is_flagged(self):
        for file in ("payslip-boxed", "application_form-boxed", "invoice-plain"):
            page = Image.open(io.BytesIO(self.page((ROOT / "tests" / "pages" / f"{file}.pdf").read_bytes())["picture"])).convert("L")
            self.assertEqual(self.poor(page), [], file)
            for angle in (30, 45, -60, 75, 90):
                self.assertIn("tilted", self.poor(page.rotate(angle, expand=True, fillcolor=255)), (file, angle))

    def test_a_very_dark_or_faint_scan_is_flagged_not_called_empty(self):
        for name, image in (("dark", self.scan().point(lambda v: v // 8)), ("faint", self.scan(ink=212))):
            for raw in (saved(image), pdf(text("Total 319.00"), "q 595 0 0 842 0 0 cm /Im1 Do Q\n",
                                          things={"Im1": ("/Type /XObject /Subtype /Image /Width 1240 /Height 1754 /ColorSpace /DeviceGray /BitsPerComponent 8", image.tobytes())})):
                with self.subTest(name=name, raw=raw[:4]):
                    self.assertTrue(self.p.prepare(raw)["pages"][-1]["poor"])

    def test_a_scan_with_too_few_dots_is_flagged(self):
        small = self.scan().resize((420, 594), Image.Resampling.LANCZOS)
        self.assertIn("small", self.page(saved(small))["poor"])
        things = {"Im1": ("/Type /XObject /Subtype /Image /Width 420 /Height 594 /ColorSpace /DeviceGray /BitsPerComponent 8", small.tobytes())}
        self.assertIn("small", self.page(pdf("q 595 0 0 842 0 0 cm /Im1 Do Q\n", things=things))["poor"])
        self.assertNotIn("small", self.page(saved(self.scan()))["poor"])

    def test_dots_are_counted_over_every_picture_on_the_page(self):
        def page(*places):  # each: across, down in dots, then its width, height and place in points
            things, drawn = {}, ""
            for n, (across, down, wide, high, x, y) in enumerate(places):
                things.update(grey_picture(f"Im{n}", 90, across, down))
                drawn += f"q {wide} 0 0 {high} {x} {y} cm /Im{n} Do Q\n"
            return self.page(pdf(drawn + "90 90 200 9 re f\n", things=things))["poor"]
        strips = lambda dots: [(round(dots * 595 / 842), dots // 6, 595, 842 / 6, 0, 842 / 6 * n) for n in range(6)]
        self.assertIn("small", page(*strips(600)))
        self.assertNotIn("small", page(*strips(1800)))
        self.assertNotIn("small", page(*strips(1200)))
        sideways = pdf("q 0 842 -595 0 595 0 cm /Im1 Do Q\n0 g 90 90 200 9 re f\n", things=grey_picture("Im1", 90, 1200, 848))
        self.assertNotIn("small", self.page(sideways)["poor"])
        self.assertIn("small", page((200, 3000, 595, 842, 0, 0)))  # enough dots one way only
        self.assertIn("small", page((3000, 200, 595, 842, 0, 0)))
        self.assertIn("small", page((140, 200, 200, 300, 60, 400)))  # a small receipt alone on its page

    def test_a_sharp_page_with_one_line_is_not_faint(self):
        for ink, poor in ((30, False), (215, True)):
            image = Image.new("L", (1240, 1754), 250)
            ImageDraw.Draw(image).text((150, 300), "Total due 1,319.00", fill=ink, font_size=19)
            with self.subTest(ink=ink):
                self.assertEqual(bool(self.poor(image)), poor)

    def test_a_scan_in_sixteen_bits(self):
        deep = self.scan().convert("I").point(lambda v: v * 257).convert("I;16")
        page = self.page(saved(deep))
        self.assertEqual(page["poor"], [])
        self.assertLess(picture(page).convert("L").getextrema()[0], 40)

    def test_a_blank_page_confirms_nothing(self):
        for second in ("", text("777.00", how="1 g")):
            raw = pdf(text("Total 319.00"), second)
            self.assertEqual(self.p.source_of(self.p.prepare(raw))[2]["visible"], "")
            self.assertEqual(self.amount(raw, "777.00", page=2), ("Needs a check", ["not_on_page"]))

    def test_only_the_poor_pages_values_are_flagged(self):
        read = changed(PAYSLIP, employer=cell("Barrowquay Bakery", page=2), employee=cell("Odile Tennick", page=None))
        got = CHECKS.check_document(CHECKS.load_type(ROOT / "config" / "types" / "payslip.toml"), read, read, poor_pages={2})["values"]
        self.assertEqual([got[c]["reasons"] for c in ("employer", "employee", "net_pay")], [["quality"], ["quality"], []])
        got = CHECKS.check_document(CHECKS.load_type(ROOT / "config" / "types" / "payslip.toml"), read, read)["values"]
        self.assertEqual(got["employee"]["reasons"], [])  # no page is poor, so a value without a page is not either
        self.assertEqual(self.p.poor_pages({"pages": [{"number": 1, "poor": []}, {"number": 2, "poor": ["dark"]}]}), {2})


class TakeIn(Pages):
    def test_what_cannot_be_read_is_refused_with_the_reason(self):
        good = pdf(text("Total 319.00"))
        gif = saved(Image.new("L", (50, 50)), "GIF")
        jpeg = saved(Image.effect_noise((800, 800), 60), "JPEG")
        for code, raw in (("empty", b""), ("empty", pdf("", "")), ("empty", saved(Image.new("L", (800, 800), 255))), ("type", b"Hello there"),
                          ("type", gif), ("type", b"PK\x03\x04" + b"0" * 500), ("type", b"%!PS-Adobe-3.0 EPSF-3.0\n"),
                          ("locked", pdf(text("Total"), password="secret")), ("broken", b"%PDF-1.7\n" + b"nonsense " * 50),
                          ("broken", jpeg[:len(jpeg) // 3]), ("broken", b"\x89PNG\r\n\x1a\n" + b"\0" * 100)):
            with self.subTest(code=code, raw=raw[:20]):
                self.assertEqual(self.refused(raw), code)
        self.assertEqual(self.refused(good, max_bytes=100), "too_big")
        self.assertEqual(self.refused(pdf(*["0 0 9 9 re f"] * 4), max_pages=3), "too_many_pages")
        self.assertEqual(self.refused(saved(Image.new("1", (12000, 12000), 1))), "too_big")

    def test_a_picture_with_damaged_notes_still_opens(self):
        good = saved(Image.effect_noise((800, 800), 60), "JPEG")
        for notes in (b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\xff\xff\xff\xff\0\x06", b"Exif\0\0II*\0\x08\0\0\0\x01\0\x12\x01\x02\0\x01\0\0\0A\0\0\0", b"Exif\0\0MM"):
            raw = good[:2] + b"\xff\xe1" + (len(notes) + 2).to_bytes(2, "big") + notes + good[2:]
            self.assertEqual(self.page(raw)["width"], 800)
        with mock.patch("PIL.ImageOps.exif_transpose", side_effect=TypeError):  # whatever the damage raises
            self.assertEqual(self.p._picture_page(good, self.p.settings())["width"], 800)

    def test_the_engine_falling_over_is_a_broken_file(self):
        with mock.patch.object(self.p.subprocess, "run", return_value=SimpleNamespace(returncode=-11, stdout=b"", stderr=b"")):
            self.assertEqual(self.refused(b"%PDF-1.7"), "broken")

    def test_running_out_of_memory_says_the_file_is_too_big(self):
        given, said = SimpleNamespace(buffer=io.BytesIO(json.dumps(self.p.settings()).encode() + b"\n%PDF-1.7")), io.StringIO()
        with mock.patch.object(self.p, "_pdf_pages", side_effect=MemoryError), mock.patch.object(self.p, "_limit_memory"), \
                mock.patch.object(self.p.sys, "stdin", given), mock.patch.object(self.p.sys, "stdout", said):
            self.p._work()
        self.assertEqual(json.loads(said.getvalue()), {"refused": "too_big"})

    def test_memory_is_limited_on_linux(self):
        import resource
        with mock.patch.object(resource, "setrlimit") as limit, mock.patch.object(self.p.sys, "platform", "linux"):
            self.p._limit_memory({"max_memory": 7})
        limit.assert_called_once_with(resource.RLIMIT_AS, (7, 7))

    def test_every_reason_has_words(self):
        words = json.loads((ROOT / "config" / "words.json").read_text())
        self.assertEqual(set(words["refused"]), set(self.p.REASONS))
        self.assertLessEqual({"blurred", "dark", "tilted", "small", "faint"}, set(words["poor"]))

    def test_a_file_that_asks_no_password_opens(self):
        self.assertIn("Total 319.00", self.page(pdf(text("Total 319.00"), password=""))["visible"])

    def test_a_blank_page_among_others_is_kept(self):
        self.assertEqual([p["number"] for p in self.p.prepare(pdf(text("Total"), "", text("Page 3")))["pages"]], [1, 2, 3])

    def test_a_file_that_takes_too_long_is_stopped(self):
        slow = "".join(f"0 0 {n % 600} 800 re 0 0 m 500 {n % 800} 90 {n % 77} {n % 500} 9 c f*\n" for n in range(250_000))
        start = time.monotonic()
        self.assertEqual(self.refused(pdf(slow), max_seconds=1), "too_slow")
        self.assertLess(time.monotonic() - start, 5)

    def test_a_huge_page_gives_an_ordinary_picture(self):
        for box in ((0, 0, 14400, 14400), (0, 0, 14400, 20)):
            page = self.page(pdf("0 0 200 15 re f", box=box))
            self.assertLessEqual(max(page["width"], page["height"]), self.p.settings()["long_side"])

    def test_a_script_in_the_file_does_not_run_and_no_link_is_followed(self):
        raw = pdf(text("Total 319.00"), page_extra="/AA << /O << /S /JavaScript /JS (app.alert\\(1\\)) >> >> ")
        self.assertIn("Total 319.00", self.page(raw)["visible"])
        self.assertIsNone(importlib.import_module("pypdfium2").PDFIUM_INFO.flags or None)  # built without the script engine

    def test_the_same_file_gives_the_same_pages(self):
        raw = pdf(text("Total 319.00"))
        self.assertEqual(self.p.prepare(raw), self.p.prepare(raw))


class Handwriting(Pages):
    def test_a_swash_letter_that_reaches_back_over_the_space_does_not_glue_two_words(self):
        # Chrome writes no space letter here, and the J of this handwriting face starts before the e ends.
        prepared = self.p.prepare((ROOT / "examples" / "files" / "joinery" / "application-form.pdf").read_bytes())
        self.assertIn("Business name Oakenledge Joinery", prepared["pages"][0]["visible"])


class Placeholders(unittest.TestCase):
    def test_a_placeholder_is_a_blank(self):
        kind = CHECKS.load_type(ROOT / "config" / "types" / "invoice.toml")
        for shown in ("N/A", "N / A", "NA", "___", "n/a", "n.a.", "Not applicable", "-", "--", "\u2014", "- -", "..", "...", "-/-", "- / -"):
            read = changed(INVOICE, invoice_number=shown)
            with self.subTest(shown=shown):
                self.assertEqual(CHECKS.check_document(kind, read, read)["values"]["invoice_number"]["state"], "Blank")
        for column in ("tax", "total"):  # on accounts a dash often says zero, so a person looks
            read = changed(INVOICE, **{column: "-"})
            self.assertEqual(CHECKS.check_document(kind, read, read)["values"][column]["state"], "Needs a check")
        read = changed(INVOICE, tax="N/A")
        self.assertIsNone(CHECKS.check_document(kind, read, read)["values"]["tax"]["first"])
        for column in ("tax", "due_date"):
            read = changed(INVOICE, **{column: "TBC"})
            self.assertIsNone(CHECKS.check_document(kind, read, read)["values"][column]["first"])
        read = changed(INVOICE, due_date="-")
        self.assertEqual(CHECKS.check_document(kind, read, read)["values"]["due_date"]["state"], "Blank")
        for name in ("Na", "TBC", "TBA"):  # they are names as well, and a name must not vanish without a word
            read = changed(INVOICE, supplier=name)
            self.assertEqual(CHECKS.check_document(kind, read, read)["values"]["supplier"]["first"], name)
        read = changed(INVOICE, supplier="N/A Traders")
        self.assertEqual(CHECKS.check_document(kind, read, read)["values"]["supplier"]["state"], "Sure")


class Lines(unittest.TestCase):
    def test_what_is_level_is_one_line_and_hidden_words_are_left_out(self):
        word = lambda text, x, y, hidden=None: {"text": text, "hidden": hidden, "box": [x, y, x + 0.05, y + 0.02]}
        page = {"words": [word("12", 0.6, 0.101), word("Flour", 0.1, 0.10), word("170.40", 0.8, 0.102),
                          word("secret", 0.3, 0.10, "white"), word("Total", 0.1, 0.14), word("due", 0.158, 0.14)], "width": 1000, "height": 1000}
        # words a space apart stay a space apart; a wider gap, a column, stays wide
        self.assertEqual(importlib.import_module("doc_extract.pages").rows_of(page), "Flour   12   170.40\nTotal due")

if __name__ == "__main__":
    unittest.main()
