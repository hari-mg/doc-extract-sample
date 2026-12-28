"""A phone's large-text setting grows the words and the screen stays as wide as the phone (Android, imitated in
Chrome). The full run over every screen: node design/tools/app.mjs big"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "design" / "tools" / "app.mjs"
BROWSER = Path(re.search(r'from "([^"]*playwright[^"]*)"', TOOL.read_text())[1])


class LargeText(unittest.TestCase):
    def test_both_pages_ask_android_to_scale_their_text(self):
        for name in ("index.html", "404.html"):
            self.assertIn('<meta name="text-scale" content="scale">', (ROOT / "web" / name).read_text(), name)

    def test_only_iphones_are_told_to_leave_the_text_size_alone(self):
        css = (ROOT / "web" / "app.css").read_text()
        self.assertEqual(css.count("-webkit-text-size-adjust"), 1)
        self.assertIn("@supports (-webkit-touch-callout:none){html{-webkit-text-size-adjust:100%}}", css)

    def test_the_reader_rows_wrap_and_size_no_column_from_their_words(self):
        # Android's Chrome 133 enlarges text after it has sized a column to the words, so the status was cut off
        # ("Read", "Don") at its largest text (seen on the emulator, 2026-12-27). A desktop browser does not do this,
        # so this guards the rule; the proof is the phone.
        css = (ROOT / "web" / "app.css").read_text()
        rules = re.findall(r"\.who li[^{}]*\{([^{}]*)\}", css)
        self.assertIn("flex-wrap:wrap", "".join(rules))
        self.assertNotIn("grid", "".join(rules))

    def test_a_narrow_old_phone_stacks_its_tables(self):
        # Android's Chrome 133 enlarges text but not rem, so a switch counted in rem comes too late there: tables were
        # cut at 320 wide, and the Files preview at 360 (seen on the emulator, 2026-12-27). The proof is the phone.
        css = (ROOT / "web" / "app.css").read_text()
        self.assertIn("@container (max-width:18rem){", css)
        self.assertIn("@media(max-width:20em){.axis", css)
        self.assertIn("@media(max-width:479px){.cols .sheet tr:not(:first-child){display:flex;flex-wrap:wrap}", css)

    @unittest.skipUnless(shutil.which("node") and BROWSER.exists(), "needs Node and the browser driver on this Mac")
    def test_the_main_screens_hold_at_twice_the_text_size(self):
        run = subprocess.run(["node", TOOL, "big", "quick"], capture_output=True, text=True, timeout=300)
        self.assertIn(", 0 to fix", run.stdout, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
