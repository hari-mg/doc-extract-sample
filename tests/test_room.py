"""Room inside every control. The full run: node design/tools/room.mjs"""
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOOKS = Path(os.environ.get("LOOKS", ROOT / "design" / "looks"))
TOOL = ROOT / "design" / "tools" / "room.mjs"
BROWSER = Path(re.search(r'from "(.+?)"', TOOL.read_text())[1])


class Room(unittest.TestCase):
    def test_no_dropdown_uses_the_browsers_arrow(self):
        places = [p for folder in (LOOKS, ROOT / "web") for p in folder.glob("**/*") if p.suffix in (".html", ".js")]
        with_select = {p.parent for p in places if "<select" in p.read_text()}
        self.assertTrue(with_select)
        for folder in with_select:
            css = "".join(p.read_text() for p in folder.glob("*") if p.suffix in (".css", ".html"))
            rules = [body for names, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if re.search(r"\bselect\b", names)]
            self.assertTrue(any(re.search(r"(?<!-)appearance:\s*none", body) for body in rules), folder)

    @unittest.skipUnless(shutil.which("node") and BROWSER.exists(), "needs Node and the browser driver on this Mac")
    def test_words_and_arrows_keep_clear_of_the_edges(self):
        run = subprocess.run(["node", TOOL, "quick"], capture_output=True, text=True, timeout=300, env={**os.environ, "LOOKS": str(LOOKS)})
        self.assertIn("all have room", run.stdout, run.stdout + run.stderr)

    @unittest.skipUnless(shutil.which("node") and BROWSER.exists(), "needs Node and the browser driver on this Mac")
    def test_buttons_stay_readable_when_pressed_and_the_whole_document_is_not_empty(self):
        run = subprocess.run(["node", TOOL.with_name("press.mjs"), "quick"], capture_output=True, text=True, timeout=300, env={**os.environ, "LOOKS": str(LOOKS)})
        self.assertIn(", 0 to fix", run.stdout, run.stdout + run.stderr)

    @unittest.skipUnless(shutil.which("node") and BROWSER.exists(), "needs Node and the browser driver on this Mac")
    def test_the_message_after_an_answer_covers_nothing_a_person_needs_on_a_phone(self):
        run = subprocess.run(["node", TOOL.with_name("message.mjs"), "quick"], capture_output=True, text=True, timeout=300, env={**os.environ, "LOOKS": str(LOOKS)})
        self.assertIn(", 0 to fix", run.stdout, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
