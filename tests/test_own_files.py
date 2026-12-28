"""SPEC section 2, the client's engineer: read the files of one loan file of their own, then score what was read.

What the code must offer, in doc_extract/__main__.py:
  python -m doc_extract read FILE [FILE ...] --out FOLDER [--yes]
  python -m doc_extract score FOLDER LABELS.json
  main(args, env=None, models=None, ask=input, say=print, warn=...) -> 0 done; 1 sending had begun and something
      went wrong (a model, a reader, writing the results); 2 nothing was sent, or nothing was scored.
      models is (first, second) in place of the ones the settings name.
The models here are stand-ins and no file is sent anywhere: nothing calls a model, a command or the network.
"""
import copy
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
import unicodedata
import venv
import zipfile
from pathlib import Path
from unittest import mock

from pdf import pdf, text
from samples import INVOICE, PAYSLIP, ROOT, changed

from doc_extract import checks, export, pages, reader
from doc_extract.__main__ import main
from doc_extract.model import ModelGone, QuotaExceeded, Timeout

SCAN = ROOT / "examples" / "files" / "joinery" / "scan-0042.jpg"
SLIP = ROOT / "examples" / "files" / "bakery" / "payslip-october.jpg"
RESULTS = ["reading.json", "results-csv.zip", "results.json", "results.xlsx"]
OTHER = json.dumps({"type": "other", "values": {}, "rows": []})


def reply(kind, read):
    return json.dumps({"type": kind, "instructions": None, "values": read["values"], "rows": read["rows"]})


INVOICE_SAID, SLIP_SAID = reply("invoice", INVOICE), reply("payslip", PAYSLIP)


def said_again(found, who):
    """What a model would say to give a saved reading of an example file once more."""
    if found["problem"] == "type_unknown":
        return OTHER
    if who == "second" and found["second_failed"]:
        return Timeout("no reply")
    read = found[who]
    kind = "other" if who == "second" and found.get("type_doubt") else found["type"]
    if kind == "other":
        return OTHER
    return json.dumps({"type": kind, "instructions": "do this" if found["instructions"] else None,
                       "values": read["values"], "rows": read["rows"]})


class Fake:
    def __init__(self, name, says, log, url=None):
        self.id, self.says, self.log, self.asked = name, says, log, 0
        if url:
            self.url = url

    def chat(self, **ask):
        self.asked += 1
        self.log.append(f"asked {self.id}")
        said = self.says[min(self.asked, len(self.says)) - 1]
        if isinstance(said, BaseException):
            raise said
        return {"text": said, "usage": {"inputTokens": 1000, "outputTokens": 100}, "latencyMs": 5}


def labels_invoice():
    return {"type": "invoice",
            "values": {"supplier": "Larkhythe Mill Supplies", "customer": "Barrowquay Bakery", "invoice_number": "LM-20417",
                       "invoice_date": "2026-10-14", "due_date": "2026-11-13", "subtotal": "290.00", "tax": "29.00",
                       "total": "319.00"},
            "rows": [{"item": "Strong white flour, 25 kg", "quantity": "8", "unit_price": "24.50", "line_total": "196.00"},
                     {"item": "Rye flour, 25 kg", "quantity": "4", "unit_price": "23.50", "line_total": "94.00"}]}


def labels_slip():
    return {"type": "payslip",
            "values": {"employer": "Barrowquay Bakery", "employee": "Odile Tennick", "pay_date": "2026-10-30",
                       "period_start": "2026-10-01", "period_end": "2026-10-31", "gross_pay": "2850.00",
                       "total_deductions": "512.40", "net_pay": "2337.60"}}


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.invoice, self.slip = self.folder / "invoice.jpg", self.folder / "payslip.jpg"
        shutil.copy(SCAN, self.invoice)
        shutil.copy(SLIP, self.slip)
        self.out = self.folder / "results"
        self.said, self.warned, self.log = [], [], []

    def models(self, first=(INVOICE_SAID,), second=None):
        second = first if second is None else second
        return (Fake("fake:one", list(first), self.log, "https://one.example.test/v1/chat/completions"),
                Fake("fake:two", list(second), self.log, "https://two.example.test/v1/messages"))

    def say(self, line=""):
        self.said.append(str(line))
        self.log.append(str(line))

    def run_(self, *args, models=None, env=None, answer="y"):
        def ask(question):
            self.log.append("asked the person")
            if isinstance(answer, BaseException):
                raise answer
            return answer
        self.said, self.warned = [], []
        return main([str(a) for a in args], env={} if env is None else env, models=models, ask=ask, say=self.say,
                    warn=self.warned.append)

    def read(self, *files, models=None, **more):
        return self.run_("read", *(files or (self.invoice,)), "--out", self.out, models=models or self.models(), **more)

    def listing(self):
        return sorted(str(p.relative_to(self.folder)) for p in self.folder.rglob("*"))

    def screen(self):
        return "\n".join(self.said)

    def refused(self, code, *words):
        """One plain line, the exit code of nothing done, and nothing sent."""
        self.assertEqual(code, 2, self.warned)
        self.assertEqual(len(self.warned), 1, self.warned)
        self.assertNotIn("\n", self.warned[0])
        self.assertNotIn("Traceback", self.warned[0])
        for word in words:
            self.assertIn(word, self.warned[0])
        self.assertFalse([line for line in self.log if line.startswith("asked fake")])


class Telling(Base):
    def test_it_says_where_the_files_go_before_anything_is_sent(self):
        self.assertEqual(self.read(), 0, self.warned)
        first_call = next(n for n, line in enumerate(self.log) if line.startswith("asked fake"))
        before = "\n".join(self.log[:first_call])
        for word in ("fake", "one", "two", "one.example.test", "two.example.test", "asked the person", "1 file"):
            self.assertIn(word, before)

    def test_nothing_is_sent_without_a_yes(self):
        for answer in ("", "n", "no thanks", EOFError(), KeyboardInterrupt()):
            self.log = []
            self.assertEqual(self.read(answer=answer), 2, answer)
            self.assertFalse([line for line in self.log if line.startswith("asked fake")])
            self.assertFalse(self.out.exists())
            self.assertIn("Nothing was sent", "\n".join(self.warned))

    def test_yes_on_the_command_line_asks_nothing_and_still_tells(self):
        self.assertEqual(self.run_("read", self.invoice, "--out", self.out, "--yes", models=self.models()), 0, self.warned)
        self.assertNotIn("asked the person", self.log)
        self.assertIn("one.example.test", self.screen())

    def test_the_models_are_the_ones_the_settings_name(self):
        env = {"CHAT_PROVIDER": "openai-compatible", "CHAT_MODEL": "model-a", "OPENAI_BASE_URL": "https://user:pw@gw.example.test/v1",
               "OPENAI_API_KEY": "sk-secret", "SECOND_CHAT_PROVIDER": "anthropic", "SECOND_CHAT_MODEL": "model-b",
               "ANTHROPIC_API_KEY": "k-secret"}
        self.assertEqual(self.run_("read", self.invoice, "--out", self.out, env=env, answer="n"), 2)
        shown = self.screen()
        for word in ("openai-compatible", "model-a", "gw.example.test", "anthropic", "model-b", "api.anthropic.com"):
            self.assertIn(word, shown)
        for word in ("sk-secret", "k-secret", "pw@"):
            self.assertNotIn(word, shown + "".join(self.warned))

    def test_claude_code_says_what_else_it_sends(self):
        env = {"CHAT_PROVIDER": "claude-code", "CHAT_MODEL": "model-a", "SECOND_CHAT_PROVIDER": "claude-code",
               "SECOND_CHAT_MODEL": "model-b"}
        self.assertEqual(self.run_("read", self.invoice, "--out", self.out, env=env, answer="n"), 2)
        self.assertIn("email address", self.screen())

    def test_with_the_second_reading_off_only_one_model_is_named(self):
        settings = {**reader.model_settings(), "second_reading": "off"}
        env = {"CHAT_PROVIDER": "claude-code", "CHAT_MODEL": "model-a"}
        with mock.patch.object(reader, "model_settings", lambda: settings):
            self.assertEqual(self.run_("read", self.invoice, "--out", self.out, env=env, answer="n"), 2)
        self.assertIn("model-a", self.screen())
        self.assertNotIn("Second reader", self.screen())


class Writing(Base):
    def test_it_writes_the_results_in_the_named_folder_and_nothing_else(self):
        before = self.listing()
        models = self.models(first=(INVOICE_SAID, SLIP_SAID))
        self.assertEqual(self.read(self.invoice, self.slip, models=models), 0, self.warned)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), RESULTS)
        self.assertEqual(self.listing(), sorted(before + ["results"] + [f"results/{name}" for name in RESULTS]))
        results = json.loads((self.out / "results.json").read_bytes())
        self.assertEqual([d["document"] for d in results["documents"]], ["invoice.jpg", "payslip.jpg"])
        self.assertEqual(results["documents"][0]["values"]["total"], {"value": "319.00", "state": "Sure", "reasons": []})
        for word in ("invoice.jpg", "Invoice", "payslip.jpg", "Payslip", "sure", str(self.out), "results.xlsx"):
            self.assertIn(word, self.screen())

    def test_the_three_downloads_are_the_exporter_s(self):
        self.assertEqual(self.read(), 0, self.warned)
        kept = json.loads((self.out / "reading.json").read_text(encoding="utf-8"))
        loan = {"name": kept["file"], "documents": [d["document"] for d in kept["documents"]]}
        types = {p.stem: checks.load_type(p) for p in (ROOT / "config" / "types").glob("*.toml")}
        for name, make in (("results.json", export.json), ("results-csv.zip", export.csv), ("results.xlsx", export.excel)):
            self.assertEqual((self.out / name).read_bytes(), make(loan, types, kept["made"]), name)

    def test_no_value_is_held_back_as_a_spot_check(self):
        """There is no review screen here, so a value held back for one would never come out."""
        with mock.patch.object(checks, "_settings", lambda: {"spot_check_one_in": 1, "file_tolerance": 0.05}):
            self.assertEqual(self.read(), 0, self.warned)
        self.assertNotIn("Spot check", (self.out / "results.json").read_text(encoding="utf-8"))
        self.assertNotIn('"spot"', (self.out / "reading.json").read_text(encoding="utf-8"))

    def test_a_document_of_no_known_type_keeps_its_place(self):
        self.assertEqual(self.read(models=self.models(first=(OTHER,))), 0, self.warned)
        self.assertIn("not clearly any type", self.screen())
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), RESULTS)

    def test_an_empty_folder_may_be_used(self):
        self.out.mkdir()
        self.assertEqual(self.read(), 0, self.warned)

    def test_nothing_already_there_is_written_over(self):
        self.out.mkdir()
        for name in ("results.json", "notes.txt"):
            (self.out / name).write_text("mine")
            self.refused(self.read(), "already")
            self.assertEqual((self.out / name).read_text(), "mine")
            self.assertEqual([p.name for p in self.out.iterdir()], [name])
            (self.out / name).unlink()

    def test_a_second_run_does_not_replace_the_first(self):
        self.assertEqual(self.read(), 0)
        kept = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.log = []
        self.refused(self.read(), "already")
        self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, kept)

    def test_the_folder_must_be_a_folder_that_can_be_made_there(self):
        self.out.write_text("a file")
        self.refused(self.read(), "not a folder")
        self.out.unlink()
        self.out = self.folder / "no" / "such"
        self.refused(self.read(), "does not exist")
        self.assertFalse((self.folder / "no").exists())


class BadInput(Base):
    def file(self, name, data):
        path = self.folder / name
        path.write_bytes(data)
        return path

    def test_a_file_that_cannot_be_read_stops_it_before_anything_is_sent(self):
        cases = [(self.folder / "nothing.pdf", "no such file"),
                 (self.folder, "not a file"),
                 (self.file("locked.pdf", pdf(text("Total"), password="secret")), "password"),
                 (self.file("broken.pdf", b"%PDF-1.7\n" + b"nonsense " * 50), "damaged"),
                 (self.file("notes.txt", b"hello"), "not a PDF, PNG or JPG"),
                 (self.file("empty.pdf", b""), "nothing on it")]
        for path, word in cases:
            self.log = []
            self.refused(self.read(self.invoice, path), path.name, word)
            self.assertNotIn("asked the person", self.log)
            self.assertFalse(self.out.exists(), path.name)

    def test_two_files_of_one_name_cannot_be_told_apart(self):
        (self.folder / "more").mkdir()
        twin = self.folder / "more" / "invoice.jpg"
        shutil.copy(SCAN, twin)
        self.refused(self.read(self.invoice, twin), "invoice.jpg")

    def test_a_model_or_key_that_is_not_set(self):
        first = {"CHAT_PROVIDER": "anthropic", "CHAT_MODEL": "m"}
        for env, word in (({}, "CHAT_PROVIDER"),
                          (first, "ANTHROPIC_API_KEY"),
                          ({**first, "ANTHROPIC_API_KEY": "k"}, "SECOND_CHAT_PROVIDER"),
                          ({**first, "ANTHROPIC_API_KEY": "k", "SECOND_CHAT_PROVIDER": "workers-ai",
                            "SECOND_CHAT_MODEL": "m"}, "CLOUDFLARE_ACCOUNT_ID"),
                          ({"CHAT_PROVIDER": "nobody", "CHAT_MODEL": "m"}, "nobody")):
            self.refused(self.run_("read", self.invoice, "--out", self.out, env=env), word)
            self.assertFalse(self.out.exists())

    def test_an_address_that_cannot_be_used_is_one_line(self):
        for address in ("https://[abc]/v1", "http://[", "https://[::1/v1", "https://gw.example.test:port/v1",
                        "localhost:11434/v1", "ftp://gw.example.test/v1", "https:///v1", "gw.example.test/v1"):
            for prefix, other in (("CHAT", "SECOND_CHAT"), ("SECOND_CHAT", "CHAT")):
                env = {f"{prefix}_PROVIDER": "openai-compatible", f"{prefix}_MODEL": "model-a", "OPENAI_BASE_URL": address,
                       f"{other}_PROVIDER": "claude-code", f"{other}_MODEL": "model-b"}
                with self.subTest(address, reader=prefix):
                    self.log = []
                    self.refused(self.run_("read", self.invoice, "--out", self.out, env=env), "OPENAI_BASE_URL")
                    self.assertNotIn("asked the person", self.log)
                    self.assertEqual(self.said, [])

    def test_one_model_cannot_be_its_own_second_reader(self):
        models = (Fake("fake:one", [INVOICE_SAID], self.log), Fake("other:one", [INVOICE_SAID], self.log))
        self.refused(self.read(models=models), "different")
        self.assertNotIn("asked the person", self.log)
        self.assertFalse(self.out.exists())
        settings = {**reader.model_settings(), "second_reading": "sometimes"}
        with mock.patch.object(reader, "model_settings", lambda: settings):
            self.refused(self.read(), "second_reading")
        self.assertNotIn("asked the person", self.log)

    def test_a_model_that_is_gone_or_used_up_stops_in_one_line(self):
        for error in (ModelGone('HTTP 401: {\n "error": "bad key"}'), QuotaExceeded("the allowance is used up")):
            self.log = []
            self.assertEqual(self.read(models=self.models(first=(error,), second=(INVOICE_SAID,))), 1)
            (line,) = self.warned
            self.assertIn(type(error).__name__, line)
            self.assertIn("Nothing was written", line)
            self.assertNotIn("\n", line)
            self.assertFalse(self.out.exists())

    def test_a_folder_that_was_there_is_left_there_when_a_model_stops_it(self):
        self.out.mkdir()
        self.assertEqual(self.read(models=self.models(first=(ModelGone("gone"),))), 1)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_a_document_that_could_not_be_read_is_said(self):
        self.assertEqual(self.read(models=self.models(first=(Timeout("no reply"),), second=(INVOICE_SAID,))), 1)
        self.assertIn("could not be read", self.screen())
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), RESULTS)

    def test_a_second_reader_that_failed_is_said_and_is_not_a_success(self):
        for error in (Timeout("no reply"), ModelGone("no such model"), QuotaExceeded("used up")):
            self.assertEqual(self.read(models=self.models(second=(error,))), 1, error)
            self.assertIn("second reader failed", self.screen())
            self.assertEqual(sorted(p.name for p in self.out.iterdir()), RESULTS)
            shutil.rmtree(self.out)

    def test_a_second_reader_that_failed_on_one_file_only(self):
        models = self.models(first=(INVOICE_SAID, SLIP_SAID), second=(INVOICE_SAID, ModelGone("gone")))
        self.assertEqual(self.read(self.invoice, self.slip, models=models), 1)

    # 4: whatever stops the reading partway, what was read is kept
    def test_what_was_read_is_written_when_a_later_file_stops_it(self):
        third = self.folder / "third.jpg"
        shutil.copy(SLIP, third)
        for error in (QuotaExceeded("the allowance is used up"), ModelGone("gone"), ValueError("could not be made"),
                      KeyboardInterrupt()):
            with self.subTest(type(error).__name__):
                models = self.models(first=(INVOICE_SAID, error), second=(INVOICE_SAID, SLIP_SAID))
                self.assertEqual(self.read(self.invoice, self.slip, third, models=models), 1, self.warned)
                self.assertEqual(sorted(p.name for p in self.out.iterdir()), RESULTS)
                results = json.loads((self.out / "results.json").read_bytes())
                self.assertEqual([d["document"] for d in results["documents"]], ["invoice.jpg"])
                self.assertIn("Not read: payslip.jpg, third.jpg", self.screen())
                self.assertIn("stopped at payslip.jpg", self.screen())
                if str(error):
                    self.assertIn(str(error), self.screen())
                shutil.rmtree(self.out)

    # 3
    def test_half_characters_in_a_reply_are_dropped_and_the_reading_is_kept(self):
        odd = changed(changed(INVOICE, supplier="Larkhythe\ud800 Mill Supplies"), row=0, item="Flour\udfff")
        other = changed(odd, supplier="Another\udc00 Mill")
        models = self.models(first=(reply("invoice", odd),), second=(reply("invoice", other),))
        self.assertEqual(self.read(models=models), 0, self.warned)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), RESULTS)
        kept = (self.out / "reading.json").read_text(encoding="utf-8")
        self.assertIsNone(re.search("[\ud800-\udfff]|\\\\ud[89a-f]", kept, re.IGNORECASE))
        document = json.loads(kept)["documents"][0]["document"]
        self.assertEqual(document["values"]["supplier"]["first"], "Larkhythe Mill Supplies")
        self.assertEqual(document["values"]["supplier"]["second"], "Another Mill")
        self.assertEqual(document["rows"][0]["item"]["first"], "Flour")

    # 11: once the files are sent, no way of failing says that nothing was
    def test_a_failure_after_sending_is_not_called_nothing_sent(self):
        class Meddling(Fake):
            def chat(fake, **ask):
                (self.out / "results.json").write_text("someone else's")
                return super().chat(**ask)

        models = (Meddling("fake:one", [INVOICE_SAID], self.log), Fake("fake:two", [INVOICE_SAID], self.log))
        self.assertEqual(self.read(models=models), 1)
        self.assertIn("had been sent", "".join(self.warned))
        self.assertEqual((self.out / "results.json").read_text(), "someone else's")
        shutil.rmtree(self.out)
        for error in (OSError(28, "No space left on device"), KeyboardInterrupt()):
            with mock.patch("doc_extract.__main__._write", side_effect=error):
                self.assertEqual(self.read(), 1, error)
            self.assertIn("had been sent", "".join(self.warned))
            self.assertFalse(self.out.exists())

    def test_a_screen_that_closes_after_the_results_are_written(self):
        def say(line=""):
            if line.startswith("Written to"):
                raise BrokenPipeError(32, "Broken pipe")

        self.assertEqual(main(["read", str(self.invoice), "--out", str(self.out), "--yes"], models=self.models(), say=say,
                              warn=self.warned.append), 1)
        self.assertIn("had been sent", "".join(self.warned))

    def test_stopped_before_anything_is_sent(self):
        with mock.patch.object(pages, "prepare", side_effect=KeyboardInterrupt):
            self.refused(self.read(), "Nothing was sent")

    def test_a_mistake_in_a_type_file_is_one_line(self):
        """A client can add a type with a settings file alone, so can also get one wrong."""
        def broken():
            raise ValueError("config/types/receipt.toml: a type needs a name")

        with mock.patch("doc_extract.__main__.types", broken):
            for args in (("read", self.invoice, "--out", self.out), ("score", self.out, self.invoice)):
                self.refused(self.run_(*args, models=self.models()), "receipt.toml")
        self.assertFalse(self.out.exists())

    def test_the_command_itself_answers_in_one_line(self):
        clean = {name: value for name, value in os.environ.items() if name in ("PATH", "HOME", "LANG")}
        run = subprocess.run([sys.executable, "-B", "-m", "doc_extract", "read", str(self.folder / "nothing.pdf"),
                              "--out", str(self.out)], cwd=ROOT, env=clean, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertEqual(len(run.stderr.strip().splitlines()), 1, run.stderr)
        self.assertIn("no such file", run.stderr)


class Scoring(Base):
    def setUp(self):
        super().setUp()
        models = self.models(first=(INVOICE_SAID, SLIP_SAID))
        self.assertEqual(self.read(self.invoice, self.slip, models=models), 0, self.warned)
        self.log = []

    def labels(self, data):
        path = self.folder / "labels.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def score(self, data, folder=None):
        return self.run_("score", folder or self.out, self.labels(data))

    def test_all_right(self):
        self.assertEqual(self.score({"invoice.jpg": labels_invoice(), "payslip.jpg": labels_slip()}), 0, self.warned)
        shown = self.screen()
        self.assertIn("Single values right before any person looks (table cells are counted apart): 16 of 16", shown)
        self.assertIn("95% range", shown)
        self.assertIn("Missed errors (a wrong value marked Sure): none", shown)
        self.assertIn("Single values that need a person (table cells apart): 0 of 16", shown)
        self.assertIn("Table cells that need a person: 0 of 8", shown)
        self.assertIn("Table cells wrong: 0 of 8", shown)
        self.assertIn("By type (single values):", shown)
        self.assertIn("16 Sure single values", shown)
        self.assertIn("Documents with every value right: 2 of 2", shown)
        self.assertIn("Documents that need no person: 2 of 2", shown)
        self.assertIn("2 in your labels, 2 found, 0 missed, 0 invented", shown)
        self.assertIn("Per 100 documents", shown)
        self.assertIn("read once", shown)
        self.assertEqual(self.log, self.said)  # no model is asked and nothing is asked of the person

    def test_each_wrong_value_marked_sure_is_listed(self):
        invoice = labels_invoice()
        invoice["values"].update(total="320.00", customer="Someone Else")
        self.assertEqual(self.score({"invoice.jpg": invoice}), 0, self.warned)
        shown = self.screen()
        self.assertIn("6 of 8", shown)
        self.assertIn("Missed errors (a wrong value marked Sure): 2", shown)
        self.assertIn("invoice.jpg, total: read 319.00, your label says 320.00", shown)
        self.assertIn("invoice.jpg, customer: read Barrowquay Bakery, your label says Someone Else", shown)
        self.assertIn("payslip.jpg", shown)  # said: it has no label, so it is not counted

    def test_a_value_your_labels_leave_blank(self):
        invoice = labels_invoice()
        invoice["values"]["tax"] = None
        self.assertEqual(self.score({"invoice.jpg": invoice}), 0, self.warned)
        self.assertIn("Single values your labels leave blank, left blank and flagged: 0 of 1", self.screen())
        self.assertIn("invoice.jpg tax", self.screen())
        self.assertIn("invented 1", self.screen())

    def test_rows_found_missed_and_invented(self):
        invoice = labels_invoice()
        invoice["rows"] = [invoice["rows"][0],
                           {"item": "Yeast", "quantity": "1", "unit_price": "2.00", "line_total": "2.00"}]
        self.assertEqual(self.score({"invoice.jpg": invoice}), 0, self.warned)
        self.assertIn("2 in your labels, 1 found, 1 missed, 1 invented", self.screen())

    def test_table_cells_that_are_wrong_or_need_a_check_are_said(self):
        other = reply("invoice", changed(INVOICE, row=0, item="Other flour"))
        self.out = self.folder / "cells"
        self.assertEqual(self.read(models=self.models(first=(INVOICE_SAID,), second=(other,))), 0, self.warned)
        invoice = labels_invoice()
        invoice["rows"][1]["line_total"] = "95.00"
        self.assertEqual(self.score({"invoice.jpg": invoice}), 0, self.warned)
        self.assertIn("Table cells that need a person: 1 of 8", self.screen())
        self.assertIn("Table cells wrong: 1 of 8", self.screen())

    def test_amounts_may_be_written_as_numbers(self):
        invoice = labels_invoice()
        invoice["values"].update(total=319, subtotal=290.0)
        self.assertEqual(self.score({"invoice.jpg": invoice}), 0, self.warned)
        self.assertIn("8 of 8", self.screen())

    def test_a_document_of_no_known_type(self):
        self.assertEqual(self.score({"invoice.jpg": {"type": "other"}, "payslip.jpg": labels_slip()}), 0, self.warned)
        self.assertIn("Set aside as your labels say: 0 of 1", self.screen())
        # Read with sure values though it should have been set aside: every one of them is a missed error.
        self.assertIn("Missed errors (a wrong value marked Sure): 16", self.screen())
        self.assertIn("invoice.jpg, total, read as invoice: read 319.00, your label says set aside", self.screen())
        self.assertNotIn("Missed errors (a wrong value marked Sure): none", self.screen())
        self.out = self.folder / "aside"
        self.assertEqual(self.read(models=self.models(first=(OTHER,))), 0, self.warned)
        self.log = []
        self.assertEqual(self.score({"invoice.jpg": {"type": "other"}}), 0, self.warned)
        self.assertIn("Set aside as your labels say: 1 of 1", self.screen())
        self.assertIn("no single values to count", self.screen())

    def test_it_writes_nothing(self):
        before = self.listing()
        labels = self.labels({"invoice.jpg": labels_invoice()})
        self.assertEqual(self.run_("score", self.out, labels), 0, self.warned)
        self.assertEqual(self.listing(), sorted(before + ["labels.json"]))

    def test_a_model_with_no_list_price_is_said(self):
        self.assertEqual(self.score({"invoice.jpg": labels_invoice()}), 0, self.warned)
        self.assertIn("no list price", self.screen())

    def test_wrong_labels_are_one_line_each(self):
        def changed_to(change):
            document = labels_invoice()
            change(document)
            return {"invoice.jpg": document}

        cases = [("{not json", "not JSON"),
                 ("[1]", "one object"),
                 ({}, "one object"),
                 ('{"invoice.jpg": {"type": "other"}, "invoice.jpg": {"type": "other"}}', "twice"),
                 ({"other.pdf": labels_invoice()}, "other.pdf"),
                 ({"invoice.jpg": "319.00"}, "invoice.jpg"),
                 (changed_to(lambda d: d.update(type="receipt")), "receipt"),
                 (changed_to(lambda d: d.update(note="x")), "note"),
                 (changed_to(lambda d: d.pop("values")), "values"),
                 (changed_to(lambda d: d["values"].pop("tax")), "tax"),
                 (changed_to(lambda d: d["values"].update(vat="1")), "vat"),
                 (changed_to(lambda d: d["values"].update(invoice_date="14 Octember")), "YYYY-MM-DD"),
                 (changed_to(lambda d: d["values"].update(total="about 300")), "total"),
                 (changed_to(lambda d: d["values"].update(total=True)), "total"),
                 (changed_to(lambda d: d["values"].update(supplier=["a"])), "supplier"),
                 (changed_to(lambda d: d.pop("rows")), "rows"),
                 (changed_to(lambda d: d["rows"][1].pop("item")), "item"),
                 (changed_to(lambda d: d.update(rows=["Flour"])), "rows"),
                 ({"payslip.jpg": {**labels_slip(), "rows": [{}]}}, "rows")]
        for data, word in cases:
            self.refused(self.score(data), "labels.json", word)
            self.assertEqual(self.said, [], data)

    def test_no_labels_file_or_no_reading(self):
        self.refused(self.run_("score", self.out, self.folder / "none.json"), "none.json", "no such file")
        self.refused(self.score({"invoice.jpg": labels_invoice()}, folder=self.folder), "reading.json")
        for bad in ("{", "[]", '{"documents": [{"name": "invoice.jpg"}]}'):
            (self.out / "reading.json").write_text(bad)
            self.refused(self.score({"invoice.jpg": labels_invoice()}), "reading.json")

    def test_the_labels_shown_in_the_help_are_right(self):
        """The example in --help is taken as it stands."""
        from doc_extract.__main__ import EXAMPLE
        self.out = self.folder / "named"
        for name in ("invoice.pdf", "letter.pdf"):
            (self.folder / name).write_bytes(pdf(text(name)))
        models = self.models(first=(INVOICE_SAID, OTHER))
        self.assertEqual(self.read(self.folder / "invoice.pdf", self.folder / "letter.pdf", models=models), 0, self.warned)
        self.assertEqual(self.score(EXAMPLE), 0, self.warned)
        self.assertIn("Set aside as your labels say: 1 of 1", self.screen())

    # 8
    def test_an_accented_name_matches_however_it_is_stored(self):
        composed, apart = "caf\u00e9.jpg", "cafe\u0301.jpg"
        for n, (on_disk, in_labels) in enumerate(((apart, composed), (composed, apart))):
            (self.folder / f"d{n}").mkdir()
            path = self.folder / f"d{n}" / on_disk
            shutil.copy(SCAN, path)
            self.out = self.folder / f"named{n}"
            self.assertEqual(self.read(path), 0, self.warned)
            self.assertEqual(self.score({in_labels: labels_invoice()}), 0, self.warned)
            self.assertIn("8 of 8", self.screen())
        kept = json.loads((self.out / "reading.json").read_text(encoding="utf-8"))
        self.assertEqual(kept["documents"][0]["name"], composed)
        self.log = []
        self.refused(self.score(json.dumps({composed: labels_invoice(), apart: labels_invoice()})), "twice")
        self.log = []
        self.out = self.folder / "both"
        self.refused(self.read(self.folder / "d0" / apart, self.folder / "d1" / composed), "two files")

    # 7
    def test_a_screen_that_cannot_print_a_letter(self):
        invoice = labels_invoice()
        invoice["values"]["customer"] = "\u0141ukasz \u82b1"
        env = {name: value for name, value in os.environ.items() if name in ("PATH", "HOME", "LANG")}
        run = subprocess.run([sys.executable, "-B", "-m", "doc_extract", "score", str(self.out),
                              str(self.labels({"invoice.jpg": invoice}))], cwd=ROOT, capture_output=True, timeout=60,
                             env={**env, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(rb"your label says \u0141ukasz \u82b1", run.stdout)
        path = self.folder / "\u0141.jpg"
        shutil.copy(SCAN, path)
        screen = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with mock.patch.object(sys, "stdout", screen):
            code = main(["read", str(path), "--out", str(self.folder / "cp"), "--yes"], models=self.models(),
                        warn=self.warned.append)
        screen.flush()
        self.assertEqual(code, 0, self.warned)
        self.assertIn(rb"\u0141.jpg", screen.buffer.getvalue())


class Help(Base):
    def help(self, command):
        screen = io.StringIO()
        with mock.patch.object(sys, "stdout", screen), self.assertRaises(SystemExit) as stop:
            main([command, "--help"])
        self.assertEqual(stop.exception.code, 0)
        return screen.getvalue()

    def test_one_command_can_be_copied_as_it_stands(self):
        (line,) = [line.strip() for line in self.help("read").splitlines() if "CHAT_PROVIDER=" in line]
        words = shlex.split(line)
        env = dict(word.split("=", 1) for word in words[:words.index(".venv/bin/python")])
        args = words[words.index("doc_extract") + 1:]
        files = [str(p) for p in sorted(ROOT.glob(args[1]))]
        self.assertTrue(files, args[1])
        self.assertEqual(args[2], "--out")
        self.assertRegex(args[3], "^results")
        self.assertEqual(len(args), 4)
        self.refused(self.run_("read", *files, "--out", self.out, env=env, answer="n"), "Nothing was sent")

    def test_how_to_install_and_run_it(self):
        (install,) = [line.split("Install:", 1)[1].strip() for line in
                      (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if "Install:" in line]
        shown = self.help("read")
        for words in (install, "from the repo folder", "Python 3.15", "exact"):
            self.assertIn(words, shown)

    def test_the_exit_codes_and_what_to_keep_private(self):
        shown = " ".join(self.help("read").split())
        for words in ("0 ", "1 sending had begun", "2 nothing was sent", "public copy"):
            self.assertIn(words, shown)

    def test_the_label_rules_come_from_the_type_files(self):
        shown = self.help("score")
        for path in (ROOT / "config" / "types").glob("*.toml"):
            for hint in checks.load_type(path)["hints"].values():
                self.assertIn(hint, shown, path.name)
        self.assertRegex(shown, "signed.*yes or no.*lower case")
        self.assertIn("money out is negative", shown)
        made_up = {"receipt": {"name": "Receipt", "values": {"paid_by": "text"}, "rows": {}, "judged": [],
                               "hints": {"paid_by": "cash or card"}}}
        with mock.patch("doc_extract.__main__.types", lambda: made_up):
            self.assertIn("cash or card", self.help("score"))


class NoPackages(unittest.TestCase):
    """An environment with nothing installed in it: made here, with no install."""

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        venv.create(temporary.name, with_pip=False, symlinks=True)
        cls.python = str(Path(temporary.name) / "bin" / "python")
        cls.folder = Path(temporary.name)

    def test_help_and_a_run_say_it_in_one_line(self):
        env = {name: value for name, value in os.environ.items() if name in ("PATH", "HOME", "LANG")}
        # The second: the packages are where this Python finds them and the child that pages.py starts (-I) does not.
        ways = (env, {**env, "PYTHONPATH": sysconfig.get_paths()["purelib"]})
        commands = (["--help"], ["read", "--help"], ["score", "--help"],
                    ["read", "examples/files/cycles/invoice-october.pdf", "--out", str(self.folder / "results")])
        for way in ways:
            for command in commands:
                with self.subTest(command=command[:2], path="PYTHONPATH" in way):
                    run = subprocess.run([self.python, "-B", "-m", "doc_extract", *command], cwd=ROOT, env=way,
                                         capture_output=True, text=True, timeout=60)
                    self.assertEqual(run.returncode, 2, run.stderr)
                    self.assertEqual(run.stdout, "")
                    self.assertEqual(len(run.stderr.strip().splitlines()), 1, run.stderr)
                    self.assertIn("packages", run.stderr)
                    self.assertIn("pip install", run.stderr)


class KeptOutOfGit(unittest.TestCase):
    def test_a_results_folder_in_the_repo_is_not_committed(self):
        if not (ROOT / ".git").exists():
            self.skipTest("a downloaded copy has no history for git to answer from")

        def git(*args):
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=60)

        for path in ("results/results.json", "results-october/reading.json", "examples/results2/results.xlsx"):
            self.assertEqual(git("check-ignore", "-q", path).returncode, 0, path)
        self.assertEqual(git("ls-files", "-ci", "--exclude-standard").stdout, "")


class StoppedPartway(Base):
    """A run that stops has not compared what it read with what it did not."""

    def test_nothing_is_sure_that_the_whole_file_would_hold_for_a_person(self):
        sys.path.insert(0, str(ROOT / "examples"))
        import build

        held_back = 0
        for file in build.files():
            record = build.recorded(file)
            first, second = ([said_again(d["found"], who) for d in record["documents"]] for who in ("first", "second"))
            files = [build.HERE / "files" / file["id"] / d["name"] for d in file["documents"]]

            def results(name, first):
                self.out, self.log = self.folder / name, []
                code = self.read(*files, models=self.models(first=first, second=second))
                return code, json.loads((self.out / "results.json").read_bytes())

            code, whole = results(file["id"], first)
            self.assertEqual(code, 0, self.warned)
            for stop in range(1, len(files)):
                with self.subTest(file["id"], stopped_at=files[stop].name):
                    code, part = results(f"{file['id']}-{stop}", [*first[:stop], QuotaExceeded("used up")])
                    self.assertEqual(code, 1, self.warned)
                    unread = [path.name for path in files[stop:]]
                    for name in unread:
                        self.assertIn(name, part["file"])
                    kept = json.loads((self.out / "reading.json").read_text(encoding="utf-8"))
                    self.assertEqual(kept["not_read"], unread)
                    if any("file_not_read" in cell["reasons"] for d in part["documents"] for cell in d["values"].values()):
                        with zipfile.ZipFile(self.out / "results-csv.zip") as sheets:
                            listed = sheets.read("exceptions.csv").decode("utf-8-sig")
                        self.assertIn("A file of this loan was not read", listed)
                    for full, cut in zip(whole["documents"], part["documents"]):
                        for column, cell in cut["values"].items():
                            if full["values"][column]["state"] != "Sure":
                                self.assertNotEqual(cell["state"], "Sure", f"{cut['document']} {column}")
                                held_back += "file_not_read" in cell["reasons"]
                        if cut["type"] == "application_form":
                            for column in ("business_name", "owner_yearly_pay", "monthly_loan_payments"):
                                self.assertNotEqual(cut["values"][column]["state"], "Sure", column)
        self.assertGreater(held_back, 0, "no case here has a value that an unread file disputes")

    def test_the_downloads_say_why_and_a_whole_run_says_nothing_of_it(self):
        models = self.models(first=(INVOICE_SAID, ModelGone("gone")))
        self.assertEqual(self.read(self.invoice, self.slip, models=models), 1)
        self.assertEqual(json.loads((self.out / "reading.json").read_text(encoding="utf-8"))["not_read"], ["payslip.jpg"])
        shutil.rmtree(self.out)
        self.assertEqual(self.read(), 0, self.warned)
        self.assertNotIn("not_read", (self.out / "reading.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.out / "results.json").read_bytes())["file"], "results")

    def test_labels_that_name_an_unread_file_say_what_to_do(self):
        models = self.models(first=(INVOICE_SAID, ModelGone("gone")))
        self.assertEqual(self.read(self.invoice, self.slip, models=models), 1)
        labels = self.folder / "labels.json"
        labels.write_text(json.dumps({"invoice.jpg": labels_invoice(), "payslip.jpg": labels_slip()}), encoding="utf-8")
        self.log = []
        self.refused(self.run_("score", self.out, labels), "payslip.jpg", "not read", "take it out")


class TheSameAsTheExamples(Base):
    """The saved readings of the example loan files, given again by stand-ins: the command must check them as
    examples/build.py does, across the documents, row by row, and set aside what it sets aside."""

    def test_every_example_file(self):
        sys.path.insert(0, str(ROOT / "examples"))
        import build

        reasons, rows, aside = set(), 0, 0
        for file in build.files():
            with self.subTest(file["id"]):
                record = build.recorded(file)
                loan, _ = build.composed(file, record, build.prepare(file))
                first, second = ([said_again(d["found"], who) for d in record["documents"]] for who in ("first", "second"))
                self.out = self.folder / file["id"]
                self.log = []
                files = [build.HERE / "files" / file["id"] / d["name"] for d in file["documents"]]
                self.assertEqual(self.read(*files, models=self.models(first=first, second=second)), 0, self.warned)
                kept = json.loads((self.out / "reading.json").read_text(encoding="utf-8"))
                theirs = json.loads(json.dumps(loan["documents"]))
                for document in theirs:  # the pages pick spot checks; the command has no screen to answer them
                    for cells in (document["values"], *document["rows"]):
                        for cell in cells.values():
                            cell.pop("spot", None)
                self.assertEqual([d["document"] for d in kept["documents"]], theirs)
                for document in theirs:
                    aside += document["type"] is None
                    rows += len(document["rows"])
                    reasons.update(why for cell in document["values"].values() for why in cell["reasons"])
        self.assertIn("file_differs", reasons)
        self.assertGreater(rows, 0)
        self.assertGreater(aside, 0)


if __name__ == "__main__":
    unittest.main()
