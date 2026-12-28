"""The three example loan files the demo shows: made from recorded readings of the real models, never written by hand."""
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

from samples import ROOT

EXAMPLES = ROOT / "examples"
DATA = ROOT / "web" / "data"
sys.path.insert(0, str(EXAMPLES))


class Lines(HTMLParser):
    """The text of a drawn document, and of each row of its tables."""

    def __init__(self, html):
        super().__init__()
        self.text, self.rows, self.cells, self._row = [], [], [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "tr":  # a row may be left open: the next one, or the end of the table, closes it
            self._close()
            self._row = []
        self.text.append(" ")
        if tag in ("td", "th") and self._row is not None:
            self._row.append("\n")

    def handle_endtag(self, tag):
        if tag in ("tr", "table"):
            self._close()
        self.text.append(" ")

    def _close(self):
        if self._row is not None:
            self.rows.append(squash(" ".join(self._row)))
            self.cells.append([cell for cell in map(squash, " ".join(self._row).split("\n")) if cell])
            self._row = None

    def handle_data(self, data):
        self.text.append(data)
        if self._row is not None:
            self._row.append(data)


def squash(text):
    return re.sub(r"[\s☒☐]+", "", text).casefold()


UNREAD = "[cannot be read]"


def words(text):
    """The words of a page, in no order. A mark that could not be read stays inside its word; tick boxes are left out."""
    return re.sub(r"[☐☒⊠□]", " ", text).replace(UNREAD, "\0").split()


def like(read):
    """A read word or line with a mark that could not be read: anything may stand in its place."""
    return re.compile(".+".join(map(re.escape, read.split("\0"))))


@unittest.skipUnless(shutil.which("node"), "needs Node to run the documents' script")
class Examples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import build
        cls.build = build
        cls.files = json.loads((EXAMPLES / "files.json").read_text(encoding="utf-8"))
        cls.temporary = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temporary.name)
        cls.data = build.build(cls.out)
        script = (EXAMPLES / "documents.js").read_text(encoding="utf-8")
        cls.drawn = json.loads(subprocess.run(["node", "-e", script + ";process.stdout.write(JSON.stringify(DOCS))"],
                                              check=True, capture_output=True, text=True).stdout)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_every_sure_value_is_what_the_page_says(self):
        for file, built in zip(self.files, self.data["files"]):
            record = json.loads((EXAMPLES / "readings" / f"{file['id']}.json").read_text(encoding="utf-8"))
            for wanted, document, read in zip(file["documents"], built["documents"], record["documents"]):
                if document["type"] is None:
                    continue
                page = Lines(self.drawn[wanted["page"]]["html"])
                whole = squash("".join(page.text))
                for column, cell in document["values"].items():
                    words = read["found"]["first"]["values"][column]["words"]
                    if cell["state"] == "Sure" and column != "signed":
                        with self.subTest(file=file["id"], document=wanted["name"], column=column):
                            self.assertIn(squash(words), whole)
                lines = [line for line in page.rows[1:]]
                for n, row in enumerate(document["rows"]):
                    for column, cell in row.items():
                        words = read["found"]["first"]["rows"][n][column]["words"]
                        if cell["state"] == "Sure":
                            with self.subTest(file=file["id"], document=wanted["name"], row=n, column=column):
                                self.assertTrue(any(squash(words) in line for line in lines), words)

    def pages(self):
        """Each example document: the html it was printed from, and the words the demo shows for it."""
        for file, built in zip(self.files, self.data["files"]):
            for wanted, document in zip(file["documents"], built["documents"]):
                text = "\n".join(page.get("text", "") for page in document["pages"])
                scan = any(page["scan"] for page in document["pages"])
                html = re.sub(r'<p class="hid">[^<]*</p>', "", self.drawn[wanted["page"]]["html"])  # a person cannot see it
                yield f"{file['id']} {wanted['name']}", html, text, scan

    def test_the_words_shown_for_a_page_are_the_words_it_was_printed_from(self):
        """All of them and no others (W3C PDF7: recognised text is checked). Only a smudged place may be unread."""
        scans = 0
        for name, html, text, scan in self.pages():
            with self.subTest(name):
                scans += scan
                smudged = len(re.findall(r'class="(?:smudge|worn)"', html))
                self.assertEqual(text.count(UNREAD), smudged)
                left = Counter(words(unescape(re.sub(r"<[^>]*>", " ", html))))
                for word in sorted(words(text), key=lambda word: "\0" in word):  # whole words are matched first
                    found = next((w for w in left if left[w] and (like(word).fullmatch(w) if "\0" in word else w == word)), None)
                    self.assertIsNotNone(found, f"read but not on the page: {word!r}")
                    left[found] -= 1
                self.assertEqual(+left, Counter(), "on the page but not read")
        self.assertEqual(scans, 6)

    def test_the_words_keep_each_table_row_together_in_order(self):
        """On one line; where a cell wraps onto a second line, on three neighbouring lines and nothing else in them."""
        for name, html, text, _ in self.pages():
            with self.subTest(name):
                lines = [squash(line.replace(UNREAD, "\0")) for line in text.split("\n") if line.strip()]
                at = 0
                for row in filter(None, Lines(html).rows):
                    found = next((n + size for n in range(at, len(lines)) for size in (1, 3)
                                  if (like(lines[n]).fullmatch(row) if size == 1 else Counter("".join(lines[n:n + 3])) == Counter(row))), None)
                    self.assertIsNotNone(found, f"no line, in order, for the row {row!r}")
                    at = found

    def test_the_columns_of_a_table_row_are_set_apart(self):
        """So that 6 boxes at 9.50 does not read as 2006 boxes. A wrapped row is left to the test above."""
        for name, html, text, _ in self.pages():
            lines = {squash(line.replace(UNREAD, "\0")): line.replace(UNREAD, "\0") for line in text.split("\n") if line.strip()}
            for cells in Lines(html).cells:
                row = "".join(cells)
                line = next((line for key, line in lines.items() if like(key).fullmatch(row)), None)
                if line is None or len(cells) < 2:
                    continue
                with self.subTest(file=name, row=row):
                    apart = [squash(part) for part in re.split(r" {2,}", line.strip())]
                    self.assertEqual(len(apart), len(cells), line)
                    for part, cell in zip(apart, cells):
                        self.assertRegex(cell, like(part))

    def test_what_the_demo_loads_is_what_the_code_builds_today(self):
        saved = json.loads((DATA / "files.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, self.data)
        for path in self.out.rglob("*.*"):
            with self.subTest(picture=path.name):
                self.assertEqual((DATA / path.relative_to(self.out)).read_bytes(), path.read_bytes())

    def test_every_value_asked_about_has_a_strip_with_the_value_marked_at_both_widths(self):
        for built in self.data["files"]:
            queues = [built["queue"], *[choice["queue"] for entry in built["queue"] for choice in entry.get("as", {}).values()]]
            for entry in (entry for queue in queues for entry in queue if entry["key"]):
                if entry["kind"] == "blank" and "strips" not in entry:
                    continue  # a value that is nowhere on the page has no place; the screen shows the whole page
                with self.subTest(file=built["id"], label=entry["label"], doc=entry["doc"]):
                    for place in [entry, *([entry["other"]] if entry["other"] else [])]:
                        self.assertTrue(place.get("strips"), "no strip")
                        for strip in [*place["strips"], *place["narrow"]]:
                            self.assertTrue((self.out / strip["src"]).is_file())
                        self.assertTrue(any(strip["box"] for strip in place["strips"]))
                        self.assertTrue(any(strip["box"] for strip in place["narrow"]))

    def test_the_bakery_file_shows_each_kind_of_doubt_the_screens_are_for(self):
        kinds = {entry["kind"] for entry in self.data["files"][0]["queue"]}
        self.assertLessEqual({"cross", "blank", "two", "random"}, kinds)

    def test_one_file_has_nothing_left_but_spot_checks_and_one_a_document_to_name(self):
        _, joinery, cycles = self.data["files"]
        self.assertEqual({entry["kind"] for entry in cycles["queue"]}, {"random"})
        named = [entry for entry in joinery["queue"] if entry["kind"] == "type"]
        self.assertEqual(len(named), 1)
        self.assertEqual(named[0]["as"]["invoice"]["document"]["type"], "invoice")

    def test_one_page_holds_a_line_hidden_on_purpose(self):
        """So that a visitor sees the line about hidden words. It is white on white and says what it is."""
        from doc_extract import pages
        told = {(built["id"], d["name"]): d["hidden_pages"] for built in self.data["files"] for d in built["documents"] if "hidden_pages" in d}
        self.assertEqual(told, {("cycles", "invoice-october.pdf"): [1]})
        said = "This line is hidden on purpose, to show that a page is checked for hidden words."
        [page] = pages.prepare((EXAMPLES / "files" / "cycles" / "invoice-october.pdf").read_bytes())["pages"]
        self.assertEqual(page["hidden"], said)
        self.assertIn(f'<p class="hid">{said}</p>', self.drawn["cycinv"]["html"])
        self.assertNotIn(said, json.dumps(self.data))  # not in the words shown for the page, nor anywhere the demo loads
        self.assertEqual(self.data["files"][2]["documents"][3]["flags"], [])  # and it is no instruction

    def test_every_picture_of_a_page_is_there(self):
        for built in self.data["files"]:
            for document in built["documents"]:
                for page in document["pages"]:
                    self.assertTrue((self.out / page["src"]).is_file())


class RowsInQuestion(unittest.TestCase):
    def test_a_table_the_first_reading_found_no_rows_in_still_builds(self):
        sys.path.insert(0, str(ROOT / "examples"))
        import build
        loan = {"documents": [{"rows": []}]}
        asked = [{"doc": 0, "key": ["ask", 0], "other": None, "follow": [{"doc": 0, "key": ["ask", 0, "amount"], "other": None}]}]
        self.assertEqual(build.wanted(loan, asked), {(0, None): [("ask", 0)]})  # a figure of it takes the row's picture

    def test_a_document_a_person_had_to_name_can_have_a_row_in_question(self):
        sys.path.insert(0, str(ROOT / "examples"))
        import build
        file = next(f for f in build.files() if f["id"] == "joinery")
        record = copy.deepcopy(build.recorded(file))
        unknown = next(n for n, document in enumerate(record["documents"]) if document.get("as"))
        del record["documents"][unknown]["as"]["invoice"]["second"]["rows"][0]
        prepared = build.prepare(file)
        loan, asked = build.composed(file, record, prepared)
        named = next(e for e in asked if e["doc"] == unknown and e["kind"] == "type")["as"]["invoice"]
        self.assertIn("row", [e["kind"] for e in named["queue"]])
        build.places(loan, asked, record, prepared)  # places its picture from the readings made under that name


if __name__ == "__main__":
    unittest.main()
