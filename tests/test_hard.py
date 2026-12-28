"""The pages under Try a hard page and their saved readings, as the demo loads them (SPEC sections 5 and 7)."""
import json
import sys
import unittest

from samples import ROOT

sys.path.insert(0, str(ROOT / "examples"))
DATA = ROOT / "web" / "data"

try:
    import build
except ImportError:  # python3 without the packages in .venv
    build = None


@unittest.skipIf(build is None, "needs the packages in .venv")
class Hard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hard = json.loads((DATA / "files.json").read_text(encoding="utf-8"))["hard"]
        cls.truth = build.hard_pages()

    def test_there_are_the_four_pages_with_their_pictures(self):
        self.assertEqual([p["name"] for p in self.hard["pages"]], ["Invoice", "Payslip", "Bank statement", "Loan application form"])
        for page in self.hard["pages"]:
            self.assertTrue((DATA / page["picture"]).is_file(), page["id"])
            self.assertGreater(page["height"], page["width"])

    def test_every_number_that_can_be_spoiled_has_its_place_on_the_page(self):
        for page, truth in zip(self.hard["pages"], self.truth):
            for kind in ("smudge", "change"):
                self.assertEqual([one["key"] for one in page[kind]], [f"values.{column}" for column in truth[kind]], page["id"])
                for one in page[kind]:
                    self.assertEqual(one["printed"], truth["values"][one["key"].split(".")[1]])
                    left, top, right, bottom = one["box"]
                    self.assertTrue(0 < left < right < 1 and 0 < top < bottom < 1, one)

    def test_two_places_that_print_the_same_figure_are_told_apart(self):
        boxes = {one["key"]: one["box"] for one in self.hard["pages"][1]["smudge"]}
        self.assertGreater(boxes["values.gross_pay"][1], 0.3, "the gross pay line, not a heading")
        self.assertGreater(boxes["values.net_pay"][1], boxes["values.total_deductions"][1])

    def test_a_saved_reading_accounts_for_every_value_of_its_page(self):
        for page, truth in zip(self.hard["pages"], self.truth):
            reading = page["reading"]
            cells = len(truth["values"]) + sum(len(row) for row in truth["rows"])
            self.assertEqual(reading["total"], cells, page["id"])
            self.assertEqual(len(reading["flagged"]) + len(reading["sure"]) + reading["rows_sure"], cells, page["id"])
            self.assertNotIn("random", [one["kind"] for one in reading["flagged"]], "a page read here has no spot check")

    def test_no_value_shown_as_sure_differs_from_what_the_page_prints(self):
        for page, truth in zip(self.hard["pages"], self.truth):
            printed = {build.label_of(build.types()[truth["type"]], column): value for column, value in truth["values"].items()}
            for label, value in page["reading"]["sure"]:
                self.assertEqual(value.casefold(), printed[label].casefold(), f"{page['id']} {label}")


if __name__ == "__main__":
    unittest.main()
