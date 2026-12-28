"""The spoiling of a page under Try a hard page (SPEC section 7, "The four spoiling tools")."""
import json
import unittest
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:  # python3 without the packages in .venv
    Image = None
else:
    from doc_extract import pages, quality, spoil

PAGES = Path(__file__).resolve().parent.parent / "examples" / "files" / "hard"


@unittest.skipIf(Image is None, "needs the packages in .venv")
class Blur(unittest.TestCase):
    def found(self, name, step):
        with Image.open(PAGES / f"{name}.jpg") as page:
            image = page.convert("RGB")
        return quality.poor(quality.measure(spoil.blur(image, step)), pages.settings())

    def test_the_clean_pages_and_the_first_two_steps_pass_for_quality(self):
        for name in ("h-inv", "h-pay", "h-st", "h-form"):
            for step in (0, 1, 2):
                self.assertEqual(self.found(name, step), [], f"{name} step {step}")

    def test_the_strongest_step_flags_every_page(self):
        for name in ("h-inv", "h-pay", "h-st", "h-form"):
            self.assertIn("blurred", self.found(name, 3), name)

    def test_a_step_that_is_not_offered_is_refused(self):
        image = Image.new("RGB", (80, 80), "white")
        for step in (4, -1, 1.5, "2", True, None):
            with self.assertRaises(ValueError, msg=repr(step)):
                spoil.blur(image, step)

@unittest.skipIf(Image is None, "needs the packages in .venv")
class Smudge(unittest.TestCase):
    BOX = [0.4, 0.4, 0.6, 0.43]  # as shares of the page

    def setUp(self):
        self.page = Image.new("RGB", (800, 1131), "white")
        self.out = spoil.smudge(self.page, self.BOX)

    def test_nothing_of_the_number_is_left_to_read(self):
        inside = self.out.crop((320, 453, 480, 486)).convert("L")
        self.assertLess(inside.getextrema()[1], 90, "every dot of the number's place is covered")

    def test_the_rest_of_the_page_is_left_as_it_was(self):
        for area in ((0, 0, 800, 420), (0, 520, 800, 1131), (0, 0, 290, 1131), (510, 0, 800, 1131)):
            self.assertEqual(self.out.crop(area).getextrema(), ((255, 255),) * 3, area)
        self.assertEqual(self.page.getextrema(), ((255, 255),) * 3, "the clean picture is not changed")


@unittest.skipIf(Image is None, "needs the packages in .venv")
class Tilt(unittest.TestCase):
    def setUp(self):
        self.page = Image.new("RGB", (800, 1131), "white")
        self.page.paste((0, 0, 0), (100, 100, 700, 110))  # a level rule near the top

    def test_a_positive_tilt_turns_to_the_right_as_the_preview_does(self):
        out = spoil.tilt(self.page, 8).convert("L")
        dark = lambda x: min(y for y in range(out.height) if out.getpixel((x, y)) < 128)
        self.assertGreater(dark(out.width * 3 // 4), dark(out.width // 3), "clockwise: the right end goes down")

    def test_no_corner_is_cut_off_and_the_new_corners_are_paper(self):
        out = spoil.tilt(self.page, -10)
        self.assertGreater(out.width, 800)
        self.assertGreater(out.height, 1131)
        self.assertEqual(out.getpixel((1, 1)), (255, 255, 255))

    def test_no_tilt_leaves_the_page_as_it_is(self):
        self.assertIs(spoil.tilt(self.page, 0), self.page)

    def test_a_tilt_that_is_not_offered_is_refused(self):
        for degrees in (11, -11, 2.5, "3", True, None):
            with self.assertRaises(ValueError, msg=repr(degrees)):
                spoil.tilt(self.page, degrees)


@unittest.skipIf(Image is None, "needs the packages in .venv")
class Change(unittest.TestCase):
    """The glyphs are printed by examples/make.py in the same face and size as the amount they replace."""

    def amounts(self):
        for name, columns in spoil.glyphs().items():
            with Image.open(PAGES / f"{name}.jpg") as page:
                image = page.convert("RGB")
            for column, at in columns.items():
                yield name, column, at, image

    def test_every_amount_that_can_be_changed_has_its_glyphs(self):
        self.assertEqual({(name, column) for name, column, _, _ in self.amounts()},
                         {(one["id"], column) for one in json.loads((PAGES.parents[1] / "hard.json").read_text()) for column in one["change"]})

    def test_the_printed_amount_put_back_looks_as_it_did(self):
        printed = {one["id"]: one["values"] for one in json.loads((PAGES.parents[1] / "hard.json").read_text())}
        for name, column, at, image in self.amounts():
            out = spoil.change(image, at, printed[name][column])
            box = tuple(int(n) for n in (at["left"] - 20, at["top"] - 4, at["right"] + 8, at["bottom"] + 4))
            mean = ImageStat.Stat(ImageChops.difference(out.crop(box), image.crop(box)).convert("L")).mean[0]
            self.assertLess(mean, 12, f"{name} {column}")

    def test_another_amount_ends_where_the_old_one_did_and_nothing_else_changes(self):
        for name, column, at, image in self.amounts():
            out = spoil.change(image, at, "987,654.32")
            changed = ImageChops.difference(out, image).getbbox()
            self.assertIsNotNone(changed, f"{name} {column}")
            left, top, right, bottom = changed
            self.assertGreaterEqual(left, min(at["left"], at["right"] - spoil.width(at, "987,654.32")) - 3, f"{name} {column}")
            self.assertLessEqual(right, at["right"] + 3, f"{name} {column}")
            self.assertGreaterEqual(top, at["top"] - 3, f"{name} {column}")
            self.assertLessEqual(bottom, at["bottom"] + 3, f"{name} {column}")

    def test_only_digits_commas_and_a_point_can_be_written(self):
        name, column, at, image = next(self.amounts())
        for text in ("-5", "1e9", "١٢", "5 000", "", "<b>"):
            with self.assertRaises(ValueError, msg=repr(text)):
                spoil.change(image, at, text)


if __name__ == "__main__":
    unittest.main()
