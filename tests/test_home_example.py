"""The first screen shows two readings of one date. They must be what the saved test run read, not a made-up pair."""
import json
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Example(unittest.TestCase):
    def test_the_two_readings_are_the_saved_ones(self):
        app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        runs = sorted((ROOT / "testset" / "runs" / "heldout").glob("h064-*.json"))
        self.assertEqual(len(runs), 3)
        for run in runs:
            found = json.loads(run.read_text(encoding="utf-8"))["found"]
            first, second = (found[who]["values"]["invoice_date"] for who in ("first", "second"))
            self.assertEqual(first["words"], second["words"])
            self.assertIn(f"a page says {first['words']}", app)
            shown = [f"{day.day} {day:%b %Y}" for day in map(date.fromisoformat, (first["value"], second["value"]))]
            self.assertNotEqual(*shown)
            self.assertIn(f'op("{shown[0]}", "{shown[1]}"', app)
            self.assertIn(f'[["First reading", "{shown[0]}"], ["Second reading", "{shown[1]}"]]', app)


if __name__ == "__main__":
    unittest.main()
