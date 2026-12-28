"""The accuracy test on the demo's own two models (SPEC section 6): the same documents, harness and checks as the
published run; only the models differ. No model is called here."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "testset"))
sys.path.insert(0, str(ROOT))
from doc_extract import adapters  # noqa: E402
from doc_extract.model import QuotaExceeded, Timeout  # noqa: E402


class Gemma:
    id = f"workers-ai:@cf/google/gemma-4-26b-a4b-it"

    def __init__(self, says):
        self.says, self.asked = says, 0

    def chat(self, **ask):
        self.asked += 1
        if isinstance(self.says, Exception):
            raise self.says
        return self.says


class ThePair(unittest.TestCase):
    def test_the_first_reader_goes_through_the_forwarder_on_this_machine_with_no_key(self):
        import demo_run
        sent = []

        def send(url, headers, body, timeout):
            sent.append((url, headers, json.loads(body)))
            return 200, json.dumps({"success": True, "result": {"response": "{}", "usage": {
                "prompt_tokens": 1000, "completion_tokens": 100}}}).encode()

        first, second = demo_run.pair(Path("unused"), send=send)
        first.model.chat("system", [{"role": "user", "content": "read"}], 2500)
        url, headers, body = sent[0]
        self.assertEqual(url, "http://127.0.0.1:8799/")
        self.assertEqual(headers, {"content-type": "application/json"})
        self.assertEqual(body["model"], "@cf/google/gemma-4-26b-a4b-it")
        self.assertEqual(body["input"]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual([first.id, second.id], demo_run.READERS)
        self.assertIsInstance(second, adapters.ClaudeCode)

    def test_the_forwarder_it_names_is_in_this_folder(self):
        folder = ROOT / "testset" / "demo_forwarder"
        self.assertIn("env.AI.run", (folder / "worker.js").read_text(encoding="utf-8"))
        self.assertIn('"ai"', (folder / "wrangler.jsonc").read_text(encoding="utf-8"))


class TheNeurons(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.log = Path(temporary.name) / "deep" / "neurons.jsonl"

    def counted(self, model, **more):
        import demo_run
        return demo_run.Counted(model, self.log, day=lambda: "2026-01-01", **more)

    def test_each_call_is_written_down_at_the_listed_price(self):
        reply = {"text": "x", "usage": {"inputTokens": 1000, "outputTokens": 1000}, "latencyMs": 1}
        counted = self.counted(Gemma(reply))
        self.assertEqual(counted.chat(), reply)
        self.assertEqual(json.loads(self.log.read_text())["neurons"], 37)  # 9.091 in and 27.273 out, rounded up

    def test_a_call_with_no_answer_is_counted_at_its_most(self):
        with self.assertRaises(Timeout):
            self.counted(Gemma(Timeout("late"))).chat()
        self.assertEqual(json.loads(self.log.read_text())["neurons"], 123)

    def test_it_stops_before_the_day_would_pass_its_stop(self):
        model = Gemma({"text": "x", "usage": {"inputTokens": 1000, "outputTokens": 1000}, "latencyMs": 1})
        counted = self.counted(model, stop=150)
        counted.chat()
        with self.assertRaises(QuotaExceeded):
            counted.chat()
        self.assertEqual(model.asked, 1)

    def test_another_day_starts_again(self):
        import demo_run
        self.log.parent.mkdir(parents=True)
        self.log.write_text(json.dumps({"day": "2025-12-31", "neurons": 5000}) + "\n")
        self.assertEqual(demo_run.spent(self.log, "2026-01-01"), 0)


class CountingIt(unittest.TestCase):
    def test_the_demo_run_is_counted_apart_from_the_published_one(self):
        import demo_run
        import report
        published = report.which("heldout", demo=False, runs=None)
        demo = report.which("heldout", demo=True, runs=None)
        self.assertEqual(published[0].name, "heldout")
        self.assertEqual(published[1], ["claude-code:claude-sonnet-5-6", "claude-code:claude-haiku-5-5"])
        self.assertEqual(published[2], 3)
        self.assertEqual(demo[0].name, "heldout-demo")
        self.assertEqual(demo[1], demo_run.READERS)
        self.assertEqual(demo[2], 1)


if __name__ == "__main__":
    unittest.main()
