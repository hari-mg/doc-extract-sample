"""The two documents a client's engineer reads, README.md and docs/running.md (SPEC sections 2, 9 and 14), held to the
repo: what they name is there, the figures they quote are the accuracy report's, and nothing private is in them.

.venv/bin/python -B -m unittest discover -s tests -p "test_docs.py"
"""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ("README.md", "docs/running.md")
REPORT = ROOT / "testset" / "runs" / "heldout" / "report.json"
# The one place our own address may stand: the README's link to the demo. Everywhere else a reader could copy it as a
# value of their own (the daily check would then send their key to our site).
DEMO_LINK = "**Try the demo:** https://doc-extract.hariharanmohan.com"
# What a command in the documents makes, or a reader is told to make: none of these is in the repo.
MADE_BY_THE_READER = ("results", "results/", "results.xlsx", "results-csv.zip", "results.json", "reading.json",
                      "labels.json", "purchase_order.toml", "live.db", "/data/live.db", ".venv/bin/python",
                      "results/results.json", "linux/amd64")
FILE_ENDS = (".py", ".toml", ".json", ".md", ".js", ".jsonc", ".sh", ".yml", ".txt", ".pdf", ".html")
# Modules with no --help of their own: asked for it, the server would start and serve, and the webhook would take it for
# a file name. For these the file is looked for.
NO_HELP = ("doc_extract.serve", "doc_extract.webhook")
PACKAGES = importlib.util.find_spec("pypdfium2") is not None  # the command line stops without them


def text(name):
    path = ROOT / name
    if not path.is_file():
        raise AssertionError(f"there is no {name}")
    return path.read_text(encoding="utf-8")


def code(source):
    """What is set as code: the fenced blocks, and the words in backticks outside them."""
    blocks = re.findall(r"^```[^\n]*\n(.*?)^```", source, re.M | re.S)
    outside = re.sub(r"^```[^\n]*\n.*?^```", "", source, flags=re.M | re.S)
    return blocks, re.findall(r"`([^`\n]+)`", outside)


def paths(name):
    """Every file or folder of the repo the document names, as code or as a link."""
    source = text(name)
    blocks, spans = code(source)
    words = [word for piece in blocks + spans for word in piece.split()]
    found = set()
    for word in words:
        word = word.strip("\"'(),;:")
        word = word.split("=", 1)[-1].rstrip(".")
        if (not word or word.startswith(("-", "/", "$", "http", "@")) or any(c in word for c in "<>{}$:")
                or word in MADE_BY_THE_READER):
            continue
        if re.fullmatch(r"test_\w+\.py", word):  # given to unittest, which looks in tests/
            word = f"tests/{word}"
        if re.fullmatch(r"[A-Za-z0-9_.*/-]+", word) and (word.endswith(FILE_ENDS) or word.endswith("/")
                                                         or re.match(r"(\.venv|[a-z_]+)/[A-Za-z0-9_.*]", word)):
            found.add((word, ROOT))
    for link in re.findall(r"\]\(([^)\s]+)\)", source):
        if not link.startswith(("http", "#", "mailto:")):
            found.add((link.split("#")[0], (ROOT / name).parent))
    return found


def demo_report():
    return json.loads((REPORT.parent.parent / "heldout-demo" / "report.json").read_text(encoding="utf-8"))


def demo_figures():
    return json.loads((REPORT.parent.parent / "heldout-demo" / "figures.json").read_text(encoding="utf-8"))


def figures():
    """The accuracy figures as they may be written, from the report itself."""
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    values, whole, rows = report["values"], report["whole"], report["rows"]
    percent = lambda part: f"{part * 100:.1f}%"
    counts = [(values["right"], values["total"]), (whole["all_right"], whole["documents"]),
              (whole["no_person"], whole["documents"]), (report["planted_blank"]["kept"], report["planted_blank"]["total"]),
              (report["set_aside"]["done"], report["set_aside"]["due"]),
              (report["instructions"]["flagged"], report["instructions"]["documents"]), (rows["found"], rows["in_key"]),
              (values["need_person"], values["total"])]
    demo = demo_report()
    counts += [(demo["values"]["right"], demo["values"]["total"]),
               (demo_figures()["no_second_reader"]["need_person"], demo["values"]["total"]),
               (demo["planted_blank"]["kept"], demo["planted_blank"]["total"]),
               (493, 495)]  # with today's date rule: counted by tests/test_recount.py
    return {"counts": {f"{right} of {total}" for right, total in counts},
            "shares": {percent(values["right"] / values["total"]), percent(values["range"][0]),
                       percent(values["range"][1]), percent(values["most_missed"])},
            "report": report}


class TheDocuments(unittest.TestCase):
    def test_both_are_there(self):
        for name in DOCS:
            with self.subTest(name):
                self.assertGreater(len(text(name)), 500)

    def test_near_the_top_it_is_said_to_be_a_sample_on_made_up_documents(self):
        top = " ".join(text("README.md").splitlines()[:8]).lower()
        for words in ("sample project", "made-up", "not client work"):
            self.assertIn(words, top)

    def test_no_em_dash(self):
        for name in DOCS:
            with self.subTest(name):
                self.assertNotIn("\u2014", text(name))
                self.assertNotIn(" -- ", text(name))

    def test_every_path_named_is_in_the_repo(self):
        for name in DOCS:
            found = paths(name)
            self.assertTrue(found, f"{name} names no file of the repo")
            for path, base in sorted(found, key=str):
                with self.subTest(document=name, path=path):
                    there = list(base.glob(path)) if "*" in path else (base / path).exists()
                    self.assertTrue(there, f"{name} names {path}, which is not there")

    @unittest.skipUnless(PACKAGES, "needs the packages in .venv")
    def test_every_python_module_named_is_there_and_takes_help(self):
        asked = set()
        for name in DOCS:
            blocks, spans = code(text(name))
            for piece in blocks + spans:
                for module, command in re.findall(r"-m\s+([A-Za-z_][\w.]*)(?:[ \t]+([a-z]+)\b)?", piece):
                    asked.add((module, command if module == "doc_extract" else ""))
        self.assertTrue({("doc_extract", "read"), ("doc_extract", "score"), ("doc_extract.serve", "")} <= asked, asked)
        for module, command in sorted(asked):
            with self.subTest(module=module, command=command):
                if module in NO_HELP:
                    self.assertTrue((ROOT / (module.replace(".", "/") + ".py")).is_file())
                    continue
                run = subprocess.run([sys.executable, "-B", "-m", module, *([command] if command else []), "--help"],
                                     cwd=ROOT, capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 0, run.stderr[-800:])

    @unittest.skipUnless(PACKAGES, "needs the packages in .venv")
    def test_every_option_of_read_and_score_that_is_named_is_in_the_help(self):
        for name in DOCS:
            blocks, _ = code(text(name))
            for line in "\n".join(blocks).replace("\\\n", " ").splitlines():
                found = re.search(r"-m doc_extract (read|score)\b(.*)", line)
                if not found:
                    continue
                help_text = subprocess.run([sys.executable, "-B", "-m", "doc_extract", found[1], "--help"], cwd=ROOT,
                                           capture_output=True, text=True, timeout=60).stdout
                for option in re.findall(r"--[a-z-]+", found[2]):
                    self.assertIn(option, help_text)

    def test_every_setting_named_is_one_the_code_reads(self):
        source = "".join(path.read_text(encoding="utf-8") for folder in ("doc_extract", "deploy", "edge", "tests")
                         for path in (ROOT / folder).iterdir()
                         if path.suffix in (".py", ".js", ".sh") and path.name != Path(__file__).name)
        source += (ROOT / "wrangler.jsonc").read_text(encoding="utf-8")
        for name in DOCS:
            for setting in sorted(set(re.findall(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b", text(name)))):
                with self.subTest(document=name, setting=setting):
                    self.assertTrue(setting in source or setting.startswith(("LIVE_FIRST_", "LIVE_SECOND_",
                                                                             "SECOND_CHAT_")), setting)

    def test_the_guide_names_every_setting_the_server_names(self):
        docstring = text("doc_extract/serve.py").split('"""')[1]
        settings = set(re.findall(r"\b(?:[A-Z]+(?:_[A-Z]+)+|PORT|HOST)\b", docstring))
        guide = text("docs/running.md")
        self.assertEqual(sorted(name for name in settings if name not in guide), [])

    def test_a_document_type_shown_in_the_readme_loads(self):
        from_here = str(ROOT) not in sys.path
        if from_here:
            sys.path.insert(0, str(ROOT))
        from doc_extract.doctype import load_type
        shown = [block for block in code(text("README.md"))[0] if "[values]" in block]
        self.assertEqual(len(shown), 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "purchase_order.toml"
            path.write_text(shown[0], encoding="utf-8")
            self.assertTrue(load_type(path)["values"])


class TheFigures(unittest.TestCase):
    def test_the_readme_quotes_the_held_out_report_and_names_the_models(self):
        readme, wanted = text("README.md"), figures()
        values = wanted["report"]["values"]
        for said in (f"{values['right']} of {values['total']}", *wanted["shares"], "made-up",
                     "Claude Sonnet 5.6", "Claude Haiku 5.5"):
            with self.subTest(said):
                self.assertIn(said, readme)
        self.assertEqual({model.split(":")[1] for model in wanted["report"]["per_100"]["models"]},
                         {"claude-sonnet-5-6", "claude-haiku-5-5"})
        self.assertEqual(wanted["report"]["missed"], [])  # "no wrong value marked Sure" is only true while this is
        self.assertEqual((wanted["report"]["values"]["invented"], wanted["report"]["rows"]["cells_wrong"]), (0, 0))

    def test_the_readme_gives_the_demo_models_own_figures(self):
        readme, saved = text("README.md"), demo_report()
        values = saved["values"]
        for said in (f"{values['right']} of {values['total']}",
                     f"{saved['planted_blank']['kept']} of {saved['planted_blank']['total']}", "Gemma 4",
                     f"{len(saved['missed'])} wrong values marked Sure",
                     f"{demo_figures()['no_second_reader']['need_person']} of the {values['total']} values would go to a person instead of {values['need_person']}",
                     f"{demo_figures()['no_second_reader']['wrong_sure']} wrong values would be marked Sure, as many as with it"):
            with self.subTest(said):
                self.assertIn(said, readme)
        self.assertNotIn("these figures are not about it", readme)

    def test_it_says_what_the_second_reader_taken_away_would_do(self):
        folder = "testset/runs/heldout"
        removed = json.loads(text(f"{folder}/figures.json"))["no_second_reader"]["need_person"]
        values = json.loads(text(f"{folder}/report.json"))["values"]
        self.assertIn(f"{removed} of the {values['total']} single values would go to a person instead of {values['need_person']}",
                      " ".join(text("README.md").split()))

    def test_no_other_count_or_share_is_written(self):
        wanted = figures()
        for name in DOCS:
            source = text(name)
            with self.subTest(name):
                self.assertEqual(sorted(set(re.findall(r"\b\d+ of \d+\b", source)) - wanted["counts"]), [])
                self.assertEqual(sorted(set(re.findall(r"\d+(?:\.\d+)?%", source)) - wanted["shares"] - {"95%"}), [])

    def test_it_says_how_to_count_the_figures_again_and_which_date_rule_is_used(self):
        readme = text("README.md")
        for said in ("testset/report.py heldout\n", "testset/figures.py heldout\n", "--todays-rule",
                     "made_with_the_code_here", "with today's rule the same readings count 493 of 495"):
            with self.subTest(said):
                self.assertIn(said, readme)
        self.assertNotIn("will not reproduce", readme)


class NothingPrivate(unittest.TestCase):
    """Patterns only: this file is public too, so it names nobody and holds no value it is looking for."""
    PATTERNS = {"an email address": r"[\w.+-]+@[\w-]+\.[\w.-]+",
                "a path on somebody's computer": r"/Users/|/home/[a-z]|[A-Z]:\\",
                "an account id": r"\b[0-9a-f]{32}\b",
                "a Google project id": r"\bdoc-extract-\d{3,}",
                "a Console id": r"\b(?:fdrl|svac|wrkspc)_\w+",
                "an organization id": r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
                "a site key": r"0x4[A-Za-z0-9_-]{15,}",
                "a key": r"\b(?:sk-|whsec_[A-Za-z0-9+/]{8})",
                "a value given to a secret": r"\b\w*(?:SECRET|KEY|TOKEN)\w*=(?![\"']?\$|\s|<)\S+"}

    def test_nothing_private_is_in_them(self):
        for name in DOCS:
            for what, pattern in self.PATTERNS.items():
                with self.subTest(document=name, what=what):
                    self.assertEqual(re.findall(pattern, text(name)), [])

    def test_the_owner_s_own_address_is_not_in_them(self):
        with open(ROOT / "config" / "settings.toml", "rb") as handle:
            origins = tomllib.load(handle)["live"]["origins"]
        owners = [urlsplit(origin).hostname.split(".")[-2] for origin in origins]
        for name in DOCS:
            for owner in owners:
                with self.subTest(document=name):
                    body = text(name).replace(DEMO_LINK, "") if name == "README.md" else text(name)
                    self.assertNotIn(owner, body.lower().replace("-", "").replace(" ", ""))

    def test_the_demo_is_said_to_be_open_and_nothing_else_deployed(self):
        for name in DOCS:
            with self.subTest(name):
                self.assertEqual(re.findall(r"(?i)(?<!nothing )\b(?:is|are|now) (?:deployed|live)\b|\b(?:deployed|live) at\b",
                                            text(name)), [])
                self.assertNotRegex(text(name).lower(), r"not (?:yet )?open to the public")  # opened 2026-12-28

    def test_the_demo_s_address_is_given(self):
        self.assertEqual(text("README.md").count(DEMO_LINK), 1)


class WhatTheDemoRunsIsNotCalledUntried(unittest.TestCase):
    def test_the_guide_is_not_behind_the_demo(self):
        """The demo's server has run on Cloud Run behind the forwarder, signed in without a key and passed Cloudflare's
        real check (2026-12-27); the guide said none of that had been tried."""
        guide = " ".join(text("docs/running.md").split())
        for stale in ("Never tried for real", "On Cloud Run** (not tried)", "only in Cloudflare's local runtime",
                      "real check has not been tried", "has run only on one Mac"):
            with self.subTest(stale):
                self.assertNotIn(stale, guide)


@unittest.skipIf((ROOT / "PUBLIC-COPY.txt").exists(), "the drafts are not in the public copy")
class TheListingDrafts(unittest.TestCase):
    """The Upwork and Contra drafts (SPEC section 14): every picture labelled, nothing claimed that the rules forbid."""
    def test_the_drafts_keep_the_rules(self):
        drafts = text("docs/upwork-captions.md")
        self.assertNotIn("\u2014", drafts)
        self.assertIn("Not posted", drafts)
        self.assertIn("built with Claude Code", drafts)
        self.assertNotRegex(drafts, r"(?i)\bI (?:wrote|coded)\b|hands-on")
        self.assertNotRegex(drafts, r"\b(?:[0-8]?\d|9[0-8])(?:\.\d+)?%|\b99\.[0-4]\d*%")  # requirement B12: no share under 99.5
        captions = re.findall(r"^\d+\. `([\w-]+\.png)` (.*)$", drafts, re.M)
        self.assertGreaterEqual(len(captions), 8)
        for picture, said in captions:
            with self.subTest(picture):
                self.assertTrue((ROOT / "docs" / "shots" / picture).is_file())
                self.assertTrue(said.endswith("(Sample project, made-up data.)"), said)

    def test_the_upwork_entry_fits_upworks_limits(self):
        """A title of 70, a description of 600 and five skills (Upwork's help article, 2026-12-28). A text of 935
        characters was agreed before anyone counted. A line end is counted as two, to leave room."""
        upwork = text("docs/upwork-captions.md").split("## Upwork portfolio item")[1].split("## Contra project")[0]
        described = upwork.split("**Description:**")[1].split("**Skills**")[0].strip()
        self.assertLessEqual(len(re.search(r"\*\*Title:\*\* (.+)", upwork).group(1)), 70)
        self.assertLessEqual(len(described) + described.count("\n"), 600)
        self.assertLessEqual(len(re.search(r"\*\*Skills\*\*[^:\n]*:\*?\*?\s*(.+)", upwork).group(1).split(", ")), 5)


class TheScreenPromisesWhatIsBuilt(unittest.TestCase):
    def test_on_your_own_systems_says_the_agreed_words(self):
        """The packaged server reads only the demo's pages, so no "one package"."""
        screen = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        (said,) = re.findall(r"<h2>On your own systems</h2><p>(.*?)</p>", screen)
        self.assertEqual(said, "A command-line tool reads your own files, and is designed to run on a laptop, Google "
                               "Cloud, AWS or Azure. You choose the two AI models: Claude, OpenAI, Azure, or models on "
                               "your own machine, so documents need not leave it. OpenAI and Azure have not been tried "
                               "yet.")


class NoLicence(unittest.TestCase):
    """The choice for this public code: no licence
    file, all rights reserved in the README. The fonts keep their own."""

    def test_no_licence_file_is_in_the_repo(self):
        found = [p.name for p in ROOT.iterdir() if p.name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))]
        self.assertEqual(found, [])

    def test_the_readme_says_what_a_reader_may_do_and_names_the_fonts_licences(self):
        said = text("README.md").partition("\n## Licence\n")[2].partition("\n## ")[0]
        for words in ("All rights reserved", "read the code", "view it and fork it on GitHub"):
            self.assertIn(words, said)
        for font in ("HostGrotesk", "AtkinsonHyperlegibleNext"):
            self.assertIn(f"web/fonts/OFL-{font}.txt", said)
            self.assertTrue((ROOT / "web" / "fonts" / f"OFL-{font}.txt").is_file())
        self.assertNotRegex(said, r"\bMIT\b|Apache")


class WhatAnOperatorMustBeTold(unittest.TestCase):
    def test_a_lender_has_a_person_review_and_says_ai_was_used(self):
        guide = " ".join(text("docs/running.md").split())
        for words in ("lend", "person review", "AI was used"):
            self.assertIn(words, guide)

    def test_the_other_hosts_are_said_to_be_untried(self):
        guide = " ".join(text("docs/running.md").split())
        self.assertRegex(guide, r"AWS, Azure (and|or) a plain server[^.]*(not been tried|not tried)|"
                                r"[Nn]one of[^.]*AWS[^.]*Azure[^.]*plain server[^.]*tried")


if __name__ == "__main__":
    unittest.main()
