"""testset/run.py: reads a set's documents with the models and keeps what they said, as they said it.

  run(folder, name, models=(first, second), ids=None, runs=1, release=False, say=print) -> the number of readings saved
  folder holds <name>/key.json and the files; readings go to folder/runs/<name>/<id>-<n>.json
The models here are stand-ins: nothing is sent anywhere.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from samples import ROOT

from doc_extract.model import QuotaExceeded, Timeout

sys.path.insert(0, str(ROOT / "testset"))
USED = {"inputTokens": 100, "outputTokens": 20}
OTHER = json.dumps({"type": "other", "values": {}, "rows": []})


class Fake:
    def __init__(self, says, name):
        self.id, self.says, self.asked = name, says, 0

    def chat(self, **ask):
        self.asked += 1
        said = self.says[min(self.asked, len(self.says)) - 1]
        if isinstance(said, Exception):
            raise said
        return {"text": said, "usage": USED, "latencyMs": 5}


def pair(first=(OTHER,), second=(OTHER,)):
    return Fake(list(first), "fake:one"), Fake(list(second), "fake:two")


class Running(unittest.TestCase):
    def setUp(self):
        import run
        self.run = run.run
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        for name in ("dev", "heldout"):
            (self.folder / name).mkdir()
            documents = []
            for n in (1, 2):
                shutil.copy(ROOT / "examples" / "files" / "cycles" / "invoice-october.pdf", self.folder / name / f"{n}.pdf")
                documents.append({"id": f"{name}-{n}", "file": f"{n}.pdf"})
            (self.folder / name / "key.json").write_text(json.dumps({"documents": documents}))

    def saved(self, name="dev"):
        return sorted(path.name for path in (self.folder / "runs" / name).glob("*.json"))

    def go(self, name="dev", **more):
        said = []
        more.setdefault("models", pair())
        return self.run(self.folder, name, say=said.append, **more), "\n".join(said)

    def test_one_file_for_each_document_and_run_holding_what_was_said(self):
        saved, said = self.go(runs=2)
        self.assertEqual(saved, 4)
        self.assertEqual(self.saved(), ["dev-1-1.json", "dev-1-2.json", "dev-2-1.json", "dev-2-2.json"])
        record = json.loads((self.folder / "runs" / "dev" / "dev-1-1.json").read_text())
        self.assertEqual((record["id"], record["run"]), ("dev-1", 1))
        self.assertEqual(record["found"]["problem"], "type_unknown")
        self.assertEqual([call["usage"] for call in record["found"]["calls"]], [USED, USED])
        self.assertGreaterEqual(record["seconds"], 0)
        self.assertIn("dev-1", said)

    def test_readings_by_other_models_can_be_kept_apart(self):
        saved, _ = self.go(ids=["dev-1"], into="dev-other")
        self.assertEqual((saved, self.saved(), self.saved("dev-other")), (1, [], ["dev-1-1.json", "dev-1-2.json", "dev-1-3.json"][:1]))

    def test_what_is_already_read_is_not_read_again(self):
        self.go(ids=["dev-2"])
        models = pair()
        self.assertEqual(self.go(models=models)[0], 1)
        self.assertEqual((models[0].asked, self.saved()), (1, ["dev-1-1.json", "dev-2-1.json"]))

    def test_the_held_out_set_is_read_only_for_a_release(self):
        with self.assertRaises(SystemExit):
            self.go("heldout")
        self.assertFalse((self.folder / "runs").exists())
        self.assertEqual(self.go("heldout", release=True, runs=3)[0], 6)

    def test_an_id_that_is_not_there_is_refused(self):
        with self.assertRaises(SystemExit):
            self.go(ids=["dev-9"])

    def test_a_used_up_allowance_stops_the_run_and_saves_nothing_for_that_document(self):
        """A failure of the plan is not a result of the reader: kept, it would count against the figures."""
        for which in (dict(first=[OTHER, QuotaExceeded("limit reached")]), dict(second=[OTHER, QuotaExceeded("limit reached")])):
            with self.subTest(which=list(which)):
                shutil.rmtree(self.folder / "runs", ignore_errors=True)
                saved, said = self.go(models=pair(**which))
                self.assertEqual((saved, self.saved()), (1, ["dev-1-1.json"]))
                self.assertIn("stopped", said)

    def test_a_reading_that_timed_out_is_not_kept_and_the_run_goes_on(self):
        late = Timeout("no answer")
        for which in (dict(first=[late, late, OTHER]), dict(second=[late, late, OTHER])):
            with self.subTest(which=list(which)):
                shutil.rmtree(self.folder / "runs", ignore_errors=True)
                saved, said = self.go(models=pair(**which))
                self.assertEqual((saved, self.saved()), (1, ["dev-2-1.json"]))
                self.assertIn("not saved: dev-1", said)
                thrown = [json.loads(line) for line in (self.folder / "runs" / "dev" / "timeouts.jsonl").read_text().splitlines()]
                self.assertEqual([(t["id"], t["run"], sorted(t)) for t in thrown], [("dev-1", 1, ["id", "run", "seconds"])])

    def test_a_record_says_what_it_was_made_with(self):
        self.go()
        made = [json.loads((self.folder / "runs" / "dev" / f"dev-{n}-1.json").read_text())["made_with"] for n in (1, 2)]
        self.assertEqual(made[0], made[1])
        self.assertEqual(sorted(made[0]), ["code", "file"])
        self.assertEqual(len(made[0]["code"]), 64)

    def test_no_half_written_record_is_left_to_be_taken_as_read(self):
        self.go()
        self.assertEqual(sorted(path.name for path in (self.folder / "runs" / "dev").iterdir()),
                         ["dev-1-1.json", "dev-2-1.json"])


class Rewriting(unittest.TestCase):
    def test_a_set_that_has_been_read_is_not_written_again(self):
        import make_sets
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            make_sets.may_write(folder, "heldout")
            (folder / "runs" / "heldout").mkdir(parents=True)
            make_sets.may_write(folder, "heldout")
            (folder / "runs" / "heldout" / "h001-1.json").write_text("{}")
            with self.assertRaises(SystemExit):
                make_sets.may_write(folder, "heldout")


if __name__ == "__main__":
    unittest.main()
