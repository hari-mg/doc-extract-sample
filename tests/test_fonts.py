"""The fonts ship with the page, licence beside them (DESIGN.md). Run: python3 -m unittest discover -s tests -v"""
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
# one file for each family, holding every weight between the two numbers
FACES = {"Host Grotesk": (400, 800), "Atkinson Hyperlegible Next": (500, 800)}

# the outside addresses on the page, each written out: links a visitor may press, which load nothing by themselves
LINKS = ('<a href="https://hariharanmohan.com/samples/doc-extract/">', '<a href="https://github.com/hari-mg/doc-extract-sample">')


def faces():
    out = {}
    for block in re.findall(r"@font-face\s*\{(.*?)\}", (WEB / "app.css").read_text(), re.S):
        family = re.search(r"font-family:\s*\"([^\"]+)\"", block)[1]
        low, high = re.search(r"font-weight:\s*(\d+) (\d+)", block).groups()
        out[family] = ((int(low), int(high)), re.search(r"src:\s*url\(\"?([^\")]+)\"?\)", block)[1])
    return out


class Fonts(unittest.TestCase):
    def test_the_page_asks_no_other_host_for_anything(self):
        for name in ("index.html", "app.css", "app.js", "export.js"):
            text = (WEB / name).read_text()
            for link in LINKS:
                text = text.replace(link, "<a>")
            with self.subTest(file=name):
                self.assertEqual(re.findall(r"fonts\.g\w+\.com", text), [])
                self.assertEqual(re.findall(r"""(?:src|href)=["']https?://|url\(["']?https?://|@import""", text), [])

    def test_every_weight_the_look_uses_is_in_the_folder(self):
        have = faces()
        self.assertEqual({family: span for family, (span, _) in have.items()}, FACES)
        for family, (_, source) in have.items():
            with self.subTest(family=family):
                self.assertTrue(source.startswith("fonts/"), source)
                self.assertEqual((WEB / source).read_bytes()[:4], b"wOF2")
        self.assertEqual(len({source for _, source in have.values()}), len(FACES))
        used = [int(w) for w in re.findall(r"font-weight:\s*(\d+)[;}!]", (WEB / "app.css").read_text())]
        self.assertTrue(used and all(400 <= w <= 800 for w in used), used)

    def test_the_page_does_not_still_say_the_fonts_come_from_google(self):
        self.assertNotIn("fonts load from Google", (WEB / "app.js").read_text())

    def test_each_family_has_its_licence_beside_it(self):
        for name in ("OFL-HostGrotesk.txt", "OFL-AtkinsonHyperlegibleNext.txt"):
            with self.subTest(file=name):
                self.assertIn("SIL OPEN FONT LICENSE Version 1.1", (WEB / "fonts" / name).read_text())


if __name__ == "__main__":
    unittest.main()
