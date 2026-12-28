"""What an accessibility checker can read of the built screens (SPEC section 12 J). Every state: node design/tools/axe.mjs"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "design" / "tools" / "axe.mjs"
BORROWED = [Path(path) for path in re.findall(r'(?:from |readFile\()"(/.+?)"', TOOL.read_text())]


class Access(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and BORROWED and all(p.exists() for p in BORROWED),
                         "needs Node, and the browser driver and axe on this Mac")
    def test_the_main_screens_have_no_fault_the_checker_can_find(self):
        run = subprocess.run(["node", TOOL, "quick"], capture_output=True, text=True, timeout=300)
        self.assertIn("0 kinds of fault, 0 not looked at", run.stdout, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
