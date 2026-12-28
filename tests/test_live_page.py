"""The live screens under Try a hard page (SPEC sections 7 and 9).

The screen checks use answers in the server's real shape, kept in design/tools/live-states.json. This test makes them
again from a recorded reading and fails if the file has drifted:  .venv/bin/python -B tests/test_live_page.py write
"""
import copy
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATES = ROOT / "design" / "tools" / "live-states.json"
TOOL = ROOT / "design" / "tools" / "live.mjs"
BROWSER = Path("playwright-core")

try:
    import PIL  # noqa: F401
    import pypdfium2  # noqa: F401
except ImportError:  # python3 without the packages in .venv
    pages = None
else:
    sys.path.insert(0, str(ROOT))
    from doc_extract import hard, pages


READERS = ["workers-ai:@cf/google/gemma-4-26b-a4b-it", "anthropic:claude-haiku-5-5"]


def states():
    recorded = json.loads((ROOT / "examples" / "readings" / "hard.json").read_text(encoding="utf-8"))["pages"]["h-inv"]
    as_read = lambda text: {"value": text, "words": text, "page": 1}

    def one(asked, first=None, second=None, alone=False):
        picture = hard.picture(hard.choice(asked))
        found = copy.deepcopy(recorded)
        for reading, changed in (("first", first or {}), ("second", second or {})):
            found[reading]["values"].update({column: as_read(text) for column, text in changed.items()})
        if alone:
            found.update(second=None, second_failed="Timeout")
        return {"asked": asked, "result": hard.answer("h-inv", picture, found, pages.prepare(picture), READERS)}

    spoiled = {"page": "h-inv", "blur": 2, "smudge": "values.total"}
    whole = {"total": "358.49"}
    return {
        "saved": one(spoiled),
        "half": one(spoiled, alone=True),
        "poor": one({**spoiled, "blur": 3}),
        "clean": one({"page": "h-inv"}, whole, whole),
        "sum": one({"page": "h-inv"}, {"total": "359.00"}, {"total": "359.00"}),
        "two": one({"page": "h-inv", "blur": 2}, whole, {**whole, "invoice_number": "LM-2O391"}),
        "unknown": {"asked": {"page": "h-inv", "blur": 3}, "result": {"problem": "type_unknown", "readers": READERS}},
        "many": {"asked": {"page": "h-inv", "blur": 3}, "result": {"problem": "more_than_one", "readers": READERS}},
    }


@unittest.skipIf(pages is None, "needs the packages in .venv")
class Answers(unittest.TestCase):
    def test_the_kept_answers_are_what_the_server_gives(self):
        self.assertEqual(json.loads(STATES.read_text(encoding="utf-8")), states())

    def test_each_is_the_case_it_is_named_for(self):
        found = {name: case["result"] for name, case in json.loads(STATES.read_text(encoding="utf-8")).items()}
        count = {name: len(result.get("flagged", [])) for name, result in found.items()}
        self.assertEqual((count["saved"], count["clean"], count["sum"], count["poor"]), (1, 0, 3, 24))
        self.assertEqual([one["kind"] for one in found["two"]["flagged"]], ["two"])
        self.assertTrue(found["half"]["second_failed"])


class Rows(unittest.TestCase):
    """A row only one reader found is a question of its own: it must be counted, and nothing on this screen answers it."""

    @unittest.skipIf(pages is None, "needs the packages in .venv")
    def test_never_more_to_check_than_there_are_values_and_nothing_promised(self):
        recorded = json.loads((ROOT / "examples" / "readings" / "hard.json").read_text(encoding="utf-8"))["pages"]
        words = json.loads((ROOT / "config" / "words.json").read_text(encoding="utf-8"))
        promises = [words["row_recheck"], words["reasons"]["row_open"]]
        asked_rows = 0
        for name, reading in recorded.items():
            if not reading["first"]["rows"]:
                continue
            for blur in (0, 3):
                asked = {"page": name, "blur": blur}
                picture = hard.picture(hard.choice(asked))
                prepared = pages.prepare(picture)
                for change in (lambda rows: rows[:-1], lambda rows: [*rows, rows[-1]]):
                    found = copy.deepcopy(reading)
                    found["second"]["rows"] = change(found["second"]["rows"])
                    result = hard.answer(name, picture, found, prepared)
                    with self.subTest(page=name, blur=blur, rows=len(found["second"]["rows"])):
                        self.assertLessEqual(len(result["flagged"]), result["total"])
                        for promise in promises:
                            self.assertNotIn(promise, " ".join(one["why"] for one in result["flagged"]))
                    asked_rows += sum(one["kind"] == "row" for one in result["flagged"])
        self.assertGreater(asked_rows, 0, "no case raised a row question")


class Screens(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and BROWSER.exists(), "needs Node and the browser driver on this Mac")
    def test_the_live_screens_do_what_was_agreed(self):
        run = subprocess.run(["node", str(TOOL)], capture_output=True, text=True, timeout=300)
        self.assertIn("all passed", run.stdout, run.stdout + run.stderr)


if __name__ == "__main__":
    if sys.argv[1:] == ["write"]:
        STATES.write_text(json.dumps(states(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        unittest.main()
