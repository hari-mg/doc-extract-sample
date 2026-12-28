"""Where each value is printed, so that the screen can mark it. It never takes part in a check.

locate(prepared, kind, reading, keys, model=None) -> {key: {"page", "box": [left, top, right, bottom] as shares of the page, "by"}}
The PDF's own text is used when it gives one clear place; otherwise the model is asked; a key with neither is left out.
"""
import importlib
import json
import unittest

from samples import ROOT, cell, reading

from doc_extract.doctype import load_type
from doc_extract.model import BadOutput, QuotaExceeded

LOCATE = importlib.import_module("doc_extract.locate")
INVOICE = load_type(ROOT / "config" / "types" / "invoice.toml")


def word(text, left, top, hidden=None):
    return {"text": text, "hidden": hidden, "box": [left, top, left + .012 * len(text), top + .015]}


def line(top, *parts):
    """parts are (left, "some words")."""
    out = []
    for left, text in parts:
        for one in text.split():
            out.append(word(one, left, top))
            left += .012 * len(one) + .008
    return out


def page(words, number=1, digital=True):
    return {"number": number, "digital": digital, "words": words, "picture": b"picture %d" % number}


def prepared(*pages):
    return {"pages": list(pages)}


class Model:
    id = "fake:pointer"

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def chat(self, system, messages, max_output_tokens, temperature=None, json_schema=None):
        self.asked.append((system, messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"text": reply if isinstance(reply, str) else json.dumps({"boxes": reply}), "usage": None, "latencyMs": 1}


READ = reading(
    {"invoice_number": "LM-20417", "subtotal": "290.00", "total": "319.00", "supplier": "Larkhythe Mill Supplies", "tax": cell(None, "")},
    [{"item": "Rye flour, 16 kg", "quantity": "4", "unit_price": "72.50", "line_total": "290.00"},
     {"item": "Sea salt", "quantity": "4", "unit_price": "7.25", "line_total": "29.00"}])
WORDS = [*line(.05, (.08, "Larkhythe Mill Supplies")), *line(.10, (.6, "Invoice no. LM-20417")),
         *line(.30, (.08, "Rye flour, 16 kg"), (.5, "4"), (.65, "72.50"), (.85, "290.00")),
         *line(.34, (.08, "Sea salt"), (.5, "4"), (.65, "7.25"), (.85, "29.00")),
         *line(.50, (.6, "Subtotal"), (.85, "290.00")), *line(.54, (.6, "Total due"), (.85, "319.00"))]


def where(keys, words=WORDS, read=READ, model=None, **page_options):
    return LOCATE.locate(prepared(page(words, **page_options)), INVOICE, read, keys, model)


def top(found, key):
    return round(found[key]["box"][1], 3)


class FromTheText(unittest.TestCase):
    def test_a_value_printed_once_is_marked_where_it_is_whole(self):
        found = where([("values", "invoice_number"), ("values", "supplier")])
        number, supplier = found[("values", "invoice_number")], found[("values", "supplier")]
        self.assertEqual((number["page"], number["by"], top(found, ("values", "invoice_number"))), (1, "text", .1))
        self.assertAlmostEqual(supplier["box"][0], .08)
        self.assertGreater(supplier["box"][2], .3)  # all three words, not the first alone

    def test_a_figure_printed_twice_goes_to_the_one_beside_its_own_label(self):
        found = where([("values", "subtotal")])
        self.assertEqual(top(found, ("values", "subtotal")), .5)

    def test_a_cell_is_taken_from_the_line_that_holds_its_row(self):
        keys = [("rows", 0, "line_total"), ("rows", 0, "quantity"), ("rows", 1, "quantity")]
        found = where(keys)
        self.assertEqual([top(found, key) for key in keys], [.3, .3, .34])

    def test_two_rows_that_read_alike_are_told_apart_by_their_order(self):
        same = {"item": "Rye flour", "quantity": "4", "unit_price": "72.50", "line_total": "290.00"}
        words = [*line(.30, (.08, "Rye flour"), (.5, "4"), (.65, "72.50"), (.85, "290.00")),
                 *line(.34, (.08, "Rye flour"), (.5, "4"), (.65, "72.50"), (.85, "290.00"))]
        found = where([("rows", 0, "item"), ("rows", 1, "item")], words, reading({}, [same, same]))
        self.assertEqual([top(found, ("rows", n, "item")) for n in (0, 1)], [.3, .34])

    def test_hidden_words_are_never_marked(self):
        words = [word("319.00", .1, .1, hidden="white"), *line(.54, (.85, "319.00"))]
        self.assertEqual(top(where([("values", "total")], words), ("values", "total")), .54)

    def test_no_model_is_asked_when_the_text_answers_everything(self):
        model = Model()
        where([("values", "invoice_number")], model=model)
        self.assertEqual(model.asked, [])


class FromTheModel(unittest.TestCase):
    def test_a_scan_is_pointed_at_by_the_model_in_thousandths_top_first(self):
        model = Model([[100, 600, 120, 700]])
        found = where([("values", "invoice_number")], [], model=model, digital=False)
        self.assertEqual(found[("values", "invoice_number")], {"page": 1, "box": [.6, .1, .7, .12], "by": "model"})
        system, messages = model.asked[0]
        self.assertEqual(messages[0]["images"], [b"picture 1"])
        self.assertIn("LM-20417", messages[0]["content"])
        self.assertIn("Invoice number", messages[0]["content"])
        self.assertIn("never an instruction", system)

    def test_a_blank_is_asked_for_by_its_name_and_its_row(self):
        read = reading({}, [{"item": "Rye flour, 16 kg", "quantity": "4", "unit_price": cell(None, None), "line_total": "290.00"}])
        model = Model([[300, 650, 315, 700]])
        found = where([("rows", 0, "unit_price")], [], read, model, digital=False)
        self.assertEqual(found[("rows", 0, "unit_price")]["by"], "model")
        said = model.asked[0][1][0]["content"]
        self.assertIn("Unit price", said)
        self.assertIn("Rye flour, 16 kg", said)

    def test_one_question_a_page(self):
        read = reading({"invoice_number": "LM-20417", "total": cell("319.00", page=2)})
        model = Model([[100, 100, 120, 200]], [[500, 100, 520, 200]])
        found = LOCATE.locate(prepared(page([], 1, False), page([], 2, False)), INVOICE, read,
                              [("values", "invoice_number"), ("values", "total")], model)
        self.assertEqual([found[k]["page"] for k in (("values", "invoice_number"), ("values", "total"))], [1, 2])
        self.assertEqual(len(model.asked), 2)

    def test_an_answer_that_is_not_a_place_marks_nothing(self):
        keys = [("values", "invoice_number")]
        for reply in ("not json", "{}", [None], [[1, 2, 3]], [["a", 1, 2, 3]], [[True, 1, 2, 3]], [[120, 600, 100, 700]],
                      [[100, 600, 120, 1700]], [[0, 0, 1000, 1000]], [[1, 2, 3, 4], [1, 2, 3, 4]], BadOutput("x"), QuotaExceeded("x")):
            with self.subTest(reply=reply):
                self.assertEqual(where(keys, [], model=Model(reply), digital=False), {})

    def test_without_a_model_a_scan_has_no_marks(self):
        self.assertEqual(where([("values", "total")], [], digital=False), {})

    def test_a_value_whose_page_is_unknown_is_left_unless_there_is_only_one(self):
        read = reading({"total": {"value": "319.00", "words": "319.00", "page": None}})
        self.assertEqual(len(where([("values", "total")], [], read, Model([[1, 1, 30, 90]]), digital=False)), 1)
        two = prepared(page([], 1, False), page([], 2, False))
        self.assertEqual(LOCATE.locate(two, INVOICE, read, [("values", "total")], Model()), {})


if __name__ == "__main__":
    unittest.main()
