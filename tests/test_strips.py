"""The strip of a page shown on the review screen (DESIGN.md, Strip of the page): cut around the marked value, with
print that an edge would cut covered in the page's own paper, and a table's column names held at the top.

cut(picture, box, head=None, narrow=False) -> [{"picture": PNG, "width", "height", "box": the value in the strip, or None}]
head_above(picture, top) -> [left, top, right, bottom] of the line of print just above, or None.
"""
import importlib
import io
import unittest

from PIL import Image, ImageDraw

STRIPS = importlib.import_module("doc_extract.strips")
W, H, PAPER = 1000, 1400, (244, 243, 241)
BLACK = (20, 20, 20)


def picture(*blocks):
    """blocks are [left, top, right, bottom] in dots, each a piece of print."""
    image = Image.new("RGB", (W, H), PAPER)
    draw = ImageDraw.Draw(image)
    for block in blocks:
        draw.rectangle([block[0], block[1], block[2] - 1, block[3] - 1], fill=BLACK)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def share(block):
    return [block[0] / W, block[1] / H, block[2] / W, block[3] / H]


def opened(strip):
    return Image.open(io.BytesIO(strip["picture"])).convert("L")


def dark(image):
    return sum(1 for value in image.tobytes() if value < 128)


def dark_in(strip, box):
    image = opened(strip)
    w, h = image.size
    return dark(image.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h))))


LABEL, VALUE = [60, 700, 260, 724], [800, 700, 900, 724]


class Cut(unittest.TestCase):
    def test_the_value_is_in_the_strip_where_the_box_says(self):
        strip, = STRIPS.cut(picture(LABEL, VALUE), share(VALUE))
        self.assertEqual((opened(strip).size), (strip["width"], strip["height"]))
        self.assertGreater(dark_in(strip, strip["box"]), 0.9 * 100 * 24)
        self.assertGreater(strip["width"], 4 * strip["height"])
        self.assertEqual(dark(opened(strip)), 200 * 24 + 100 * 24)  # with its row's label

    def test_a_line_the_edge_would_cut_is_covered_with_paper(self):
        # Print above and below, set so that an edge of the strip falls inside it.
        tall, = STRIPS.cut(picture(VALUE), share(VALUE))
        half = tall["height"] // 2
        above, below = [100, 712 - half - 12, 500, 712 - half + 12], [100, 712 + half - 12, 500, 712 + half + 12]
        strip, = STRIPS.cut(picture(VALUE, above, below), share(VALUE))
        self.assertEqual(dark(opened(strip)), 100 * 24)
        self.assertEqual(opened(strip).getpixel((2, 2)), opened(strip).getpixel((2, strip["height"] - 3)))

    def test_a_whole_line_inside_the_strip_stays(self):
        near = [100, 660, 500, 684]
        strip, = STRIPS.cut(picture(VALUE, near), share(VALUE))
        self.assertEqual(dark(opened(strip)), 100 * 24 + 400 * 24)

    def test_the_marked_value_is_never_covered_even_when_it_is_very_tall(self):
        big = [800, 400, 900, 1000]
        strip, = STRIPS.cut(picture(LABEL, big), share(big))
        self.assertGreaterEqual(dark(opened(strip)), 100 * 600)

    def test_column_names_out_of_sight_are_held_at_the_top(self):
        head, row = [60, 100, 900, 124], [60, 700, 900, 724]
        value = [800, 700, 900, 724]
        with_head, = STRIPS.cut(picture(head, row), share(value), head=share(head))
        without, = STRIPS.cut(picture(head, row), share(value))
        self.assertGreater(with_head["height"], without["height"])
        self.assertEqual(dark(opened(with_head)) - dark(opened(without)), 840 * 24)
        self.assertGreater(dark_in(with_head, with_head["box"]), 0.9 * 100 * 24)

    def test_on_a_phone_a_wide_row_is_cut_in_two_so_no_figure_is_off_the_edge(self):
        name, figure = [60, 700, 300, 724], [800, 700, 900, 724]
        parts = STRIPS.cut(picture(name, figure), share(figure), head=share([60, 660, 900, 684]), narrow=True)
        self.assertEqual(len(parts), 2)
        self.assertEqual([dark(opened(p)) for p in parts], [240 * 24, 100 * 24])
        self.assertEqual([p["box"] is None for p in parts], [True, False])
        self.assertTrue(all(p["width"] < 0.7 * W for p in parts))

    def test_on_a_phone_a_whole_row_is_marked_on_each_of_its_two_cuts(self):
        name, figure = [60, 700, 300, 724], [800, 700, 900, 724]
        parts = STRIPS.cut(picture(name, figure), share([60, 700, 900, 724]), head=share([60, 660, 900, 684]), narrow=True)
        self.assertEqual(len(parts), 2)
        self.assertTrue(all(p["box"] and 0 <= p["box"][0] < p["box"][2] <= 1 for p in parts), [p["box"] for p in parts])
        drawn = [[p["box"][0] - 9 / 358, p["box"][1], p["box"][2] + 9 / 358, p["box"][3]] for p in parts]
        self.assertEqual([dark_in(p, b) for p, b in zip(parts, drawn)], [240 * 24, 100 * 24])
        room = [min(p["box"][0], 1 - p["box"][2]) * 358 for p in parts]  # a phone shows a cut about 358 wide
        self.assertGreaterEqual(min(room), 12, room)  # and the drawn mark reaches about 12 past its box

    def test_on_a_phone_a_mark_that_fills_the_one_cut_stays_inside_it(self):
        name, figure = [78, 700, 285, 724], [700, 700, 785, 724]  # a row on a scan, with no column names found
        strip, = STRIPS.cut(picture(name, figure), share([78, 700, 785, 724]), narrow=True)
        room = min(strip["box"][0], 1 - strip["box"][2]) * 358
        self.assertGreaterEqual(room, 12, strip["box"])

    def test_on_a_phone_a_single_value_keeps_its_label(self):
        label, value = [500, 700, 640, 724], [700, 700, 800, 724]
        strip, = STRIPS.cut(picture(label, value), share(value), narrow=True)
        self.assertEqual(dark(opened(strip)), 140 * 24 + 100 * 24)
        self.assertLess(strip["width"], 0.7 * W)

    def test_on_a_phone_a_label_too_far_to_fit_is_joined_to_its_value_with_the_blank_taken_out(self):
        label, value = [40, 700, 240, 724], [840, 700, 940, 724]
        strip, = STRIPS.cut(picture(label, value), share(value), narrow=True)
        self.assertEqual(dark(opened(strip)), 200 * 24 + 100 * 24)
        self.assertEqual(dark_in(strip, strip["box"]), 100 * 24)
        self.assertLess(strip["width"], 0.7 * W)

    def test_a_label_of_two_words_with_a_wide_space_stays_whole(self):
        first, second, value = [40, 700, 140, 724], [165, 700, 240, 724], [840, 700, 940, 724]
        strip, = STRIPS.cut(picture(first, second, value), share(value), narrow=True)
        self.assertEqual(dark(opened(strip)), 175 * 24 + 100 * 24)

    def test_a_longer_line_above_the_label_stays_whole_when_the_blank_is_taken_out(self):
        above, figure = [40, 650, 340, 674], [840, 650, 940, 674]
        label, value = [40, 700, 240, 724], [840, 700, 940, 724]
        strip, = STRIPS.cut(picture(above, figure, label, value), share(value), narrow=True)
        self.assertEqual(dark(opened(strip)), (300 + 100 + 200 + 100) * 24)

    def test_the_close_cut_is_shorter_so_that_the_answers_stay_in_view(self):
        value = [700, 700, 800, 724]
        wide, = STRIPS.cut(picture(value), share(value))
        close, = STRIPS.cut(picture(value), share(value), narrow=True)
        self.assertEqual((wide["height"], close["height"]), (170, 130))

    def test_a_line_under_words_the_strip_cuts_off_goes_with_them(self):
        above, rule = [40, 625, 300, 649], [40, 660, 940, 662]  # the close cut starts at 647
        value = [700, 700, 800, 724]
        close, = STRIPS.cut(picture(above, rule, value), share(value), narrow=True)
        self.assertEqual(dark(opened(close)), 100 * 24)

    def test_a_rule_far_below_the_top_edge_of_a_strip_stays(self):
        rule, value = [40, 690, 940, 692], [700, 700, 800, 724]
        strip, = STRIPS.cut(picture(rule, value), share(value))  # its top is at 627, the rule well below it
        self.assertGreater(dark(opened(strip)), 100 * 24 + 800)

    def test_a_drawn_line_runs_on_across_the_join(self):
        label, value, rule = [40, 700, 240, 724], [840, 700, 940, 724], [40, 740, 960, 742]
        strip, = STRIPS.cut(picture(label, value, rule), share(value), narrow=True)
        image = opened(strip)
        rows = [y for y in range(image.height) if all(image.getpixel((x, y)) < 128 for x in range(150, image.width - 60))]
        self.assertEqual(len(rows), 2)

    def test_a_line_a_side_edge_would_cut_is_covered_with_paper(self):
        label, value = [500, 700, 640, 724], [700, 700, 800, 724]
        long_line = [100, 650, 600, 674]  # runs out past the left edge of the phone's strip
        strip, = STRIPS.cut(picture(label, value, long_line), share(value), narrow=True)
        self.assertEqual(dark(opened(strip)), 140 * 24 + 100 * 24)

    def test_a_drawn_line_across_the_page_is_not_covered(self):
        label, value, rule = [500, 700, 640, 724], [700, 700, 800, 724], [40, 740, 960, 742]
        strip, = STRIPS.cut(picture(label, value, rule), share(value), narrow=True)
        self.assertGreater(dark(opened(strip)), 140 * 24 + 100 * 24)

    def test_the_line_of_print_above_is_found_and_a_thin_rule_is_passed_over(self):
        head, rule, row = [60, 600, 900, 624], [60, 660, 940, 662], [60, 700, 900, 724]
        found = STRIPS.head_above(picture(head, rule, row), 700 / H)
        self.assertAlmostEqual(found[1] * H, 600, delta=2)
        self.assertAlmostEqual(found[3] * H, 624, delta=2)
        self.assertIsNone(STRIPS.head_above(picture(row), 700 / H))


if __name__ == "__main__":
    unittest.main()
