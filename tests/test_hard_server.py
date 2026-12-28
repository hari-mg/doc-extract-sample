"""A page read live under Try a hard page (SPEC sections 7 and 10): the server takes a page's number and the settings,
never a picture, makes the spoiled page itself and answers in the shape the screen already draws.

What the code must offer, in doc_extract/hard.py:
  choice(request) -> the settings, checked, or Refused
  picture(choice) -> the spoiled page as JPEG bytes
  answer(page, picture, found) -> {"total", "flagged", "sure", "rows_sure", "second_failed", "instructions"},
                                  or {"problem": ...}
"""
import io
import json
import unittest

from samples import ROOT

try:
    from PIL import Image
except ImportError:  # python3 without the packages in .venv
    Image = None
else:
    from doc_extract import hard, spoil
    from doc_extract.reading import clean

SAVED = {"page": "h-inv", "blur": 2, "smudge": "values.total"}


@unittest.skipIf(Image is None, "needs the packages in .venv")
class Asked(unittest.TestCase):
    def test_the_settings_left_out_are_none(self):
        self.assertEqual(hard.choice({"page": "h-pay"}),
                         {"page": "h-pay", "blur": 0, "tilt": 0, "smudge": "", "change": "", "to": ""})

    def test_anything_else_is_refused(self):
        bad = [None, [], "h-inv", {}, {"page": "h-none"}, {"page": ["h-inv"]},
               {"page": "h-inv", "picture": "data:image/png;base64,AAAA"}, {"page": "h-inv", "file": "../x.pdf"},
               {"page": "h-inv", "blur": 4}, {"page": "h-inv", "blur": True}, {"page": "h-inv", "blur": "2"},
               {"page": "h-inv", "tilt": 11}, {"page": "h-inv", "tilt": 1.5}, {"page": "h-inv", "tilt": False},
               {"page": "h-inv", "smudge": "values.supplier"}, {"page": "h-inv", "smudge": None},
               {"page": "h-inv", "change": "values.total"},                       # no new amount
               {"page": "h-inv", "change": "values.total", "to": "358.49"},       # the amount already printed
               {"page": "h-inv", "change": "values.total", "to": "0,358.49"},
               {"page": "h-inv", "to": "5.00"},                                   # no amount named
               {"page": "h-pay", "change": "values.total", "to": "5.00"},         # not on this page
               {"page": "h-form", "change": "values.amount_asked", "to": "5"},    # a loan form has no sum
               {"page": "h-inv", "change": "values.total", "to": "1234567890123"},
               {"page": "h-inv", "change": "values.total", "to": "-5.00"},
               {"page": "h-inv", "change": "values.total", "to": "5.00\n"},
               {"page": "h-inv", "change": "values.total", "to": "١٢"},
               {"page": "h-inv", "change": "values.total", "to": 5}]
        for request in bad:
            with self.assertRaises(hard.Refused, msg=repr(request)):
                hard.choice(request)

    def test_a_good_request_keeps_what_was_asked(self):
        asked = {"page": "h-st", "blur": 3, "tilt": -10, "smudge": "values.account_last4", "change": "values.closing_balance",
                 "to": "12,345.60"}
        self.assertEqual(hard.choice(asked), asked)


@unittest.skipIf(Image is None, "needs the packages in .venv")
class Made(unittest.TestCase):
    def open(self, **asked):
        return Image.open(io.BytesIO(hard.picture(hard.choice(asked)))).convert("RGB")

    def test_the_same_settings_give_the_same_picture(self):
        asked = hard.choice({**SAVED, "tilt": 3, "change": "values.tax", "to": "99.00"})
        self.assertEqual(hard.picture(asked), hard.picture(asked))

    def test_each_tool_changes_the_picture(self):
        clean = hard.picture(hard.choice({"page": "h-inv"}))
        for more in ({"blur": 1}, {"tilt": 2}, {"smudge": "values.total"}, {"change": "values.total", "to": "1.00"}):
            self.assertNotEqual(hard.picture(hard.choice({"page": "h-inv", **more})), clean, more)

    def test_a_number_smudged_after_being_made_longer_is_covered_whole(self):
        both = {"page": "h-inv", "change": "values.total", "to": "9,999,999.99", "smudge": "values.total"}
        covered = self.open(**both)
        at = spoil.glyphs()["h-inv"]["total"]
        start = at["right"] - spoil.width(at, "9,999,999.99")
        middle = (at["top"] + at["bottom"]) // 2
        for x in (start + 2, (start + at["left"]) / 2, at["left"] - 2):
            strip = covered.crop((int(x) - 2, middle - 2, int(x) + 3, middle + 3)).convert("L")
            self.assertLess(strip.getextrema()[1], 90, f"covered at {x:.0f}")

    def test_a_tilted_page_is_larger(self):
        self.assertGreater(self.open(page="h-pay", tilt=6).width, self.open(page="h-pay").width)


@unittest.skipIf(Image is None, "needs the packages in .venv")
class Answered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((ROOT / "examples" / "readings" / "hard.json").read_text(encoding="utf-8"))
        cls.shown = json.loads((ROOT / "web" / "data" / "files.json").read_text(encoding="utf-8"))["hard"]["pages"]

    def test_a_reading_answers_as_the_saved_one_is_drawn(self):
        for page in self.shown:
            asked = hard.choice({"page": page["id"], "blur": 2, "smudge": page["reading"]["smudged"]})
            out = hard.answer(page["id"], hard.picture(asked), self.record["pages"][page["id"]])
            self.assertEqual(out.pop("second_failed"), False)
            self.assertEqual(out.pop("instructions"), False)
            saved = {name: value for name, value in page["reading"].items() if name != "smudged"}
            self.assertEqual(json.loads(json.dumps(out)), saved, page["id"])

    def read_as_printed(self, asked, **changed):
        """What is flagged when both readers report exactly what the spoiled page prints."""
        truth = next(p for p in json.loads((ROOT / "examples" / "hard.json").read_text(encoding="utf-8")) if p["id"] == asked["page"])
        cell = lambda value: {"value": value, "words": value, "page": 1}
        reading = {"values": {c: cell(changed.get(c, v)) for c, v in truth["values"].items()},
                   "rows": [{c: cell(v) for c, v in row.items()} for row in truth["rows"]]}
        kind = hard.types()[truth["type"]]
        found = {"type": truth["type"], "problem": None, "first": clean(reading, kind), "second": clean(reading, kind),
                 "second_failed": None, "instructions": False, "type_doubt": False}
        return hard.answer(asked["page"], hard.picture(hard.choice(asked)), found)

    def test_a_changed_amount_fails_its_sum_on_every_page_that_offers_it(self):
        for page, column in (("h-inv", "total"), ("h-pay", "net_pay"), ("h-st", "closing_balance")):
            asked = {"page": page, "change": f"values.{column}", "to": "9,999.99"}
            out = self.read_as_printed(asked, **{column: "9,999.99"})
            self.assertIn(f"values.{column}", [f["key"] for f in out["flagged"]], page)

    def test_a_page_tilted_far_or_blurred_hard_is_flagged_whole(self):
        for more in ({"tilt": 8}, {"tilt": -8}, {"blur": 3}):
            out = self.read_as_printed({"page": "h-inv", **more})
            self.assertEqual((len(out["flagged"]), out["sure"]), (out["total"], []), more)
        out = self.read_as_printed({"page": "h-inv"})
        self.assertLess(len(out["flagged"]), out["total"], "the clean page is not")

    def test_a_page_the_readers_cannot_name_or_read_says_so(self):
        picture = hard.picture(hard.choice({"page": "h-inv"}))
        for problem in ("unreadable", "type_unknown", "more_than_one"):
            found = {**self.record["pages"]["h-inv"], "problem": problem, "type": None, "first": None, "second": None}
            self.assertEqual(hard.answer("h-inv", picture, found), {"problem": problem})


if __name__ == "__main__":
    unittest.main()
