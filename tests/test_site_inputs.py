"""The four things the portfolio site reads from this sample (SPEC section 14): docs/features.json, docs/shots/,
docs/release/release-report.json and docs/what-broke.md. Held to the repo: every feature names a test that exists and
has its own picture, every figure is one the saved accuracy files hold, and nothing is said to work that does not.

.venv/bin/python -B -m unittest discover -s tests -p "test_site_inputs.py"
"""
import importlib.util
import json
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ROOT / "docs" / "features.json"
SHOTS = ROOT / "docs" / "shots"
RELEASE = ROOT / "docs" / "release" / "release-report.json"
BROKE = ROOT / "docs" / "what-broke.md"
HELDOUT = ROOT / "testset" / "runs" / "heldout"
MAKER = ROOT / "testset" / "site_report.py"
CAPTURE = ROOT / "design" / "tools" / "site-shots.mjs"
NOT_IN_DEMO = r"^Not in this demo: .+ In a real deployment, .+"
CONTACT = r"[\w.+-]+@[\w-]+\.[a-z]{2,}|https?://|mailto:|tel:|/Users/"
PILLOW = importlib.util.find_spec("PIL") is not None


def read(path):
    if not path.is_file():
        raise AssertionError(f"there is no {path.relative_to(ROOT)}")
    return path.read_text(encoding="utf-8")


def features():
    return json.loads(read(FEATURES))["features"]


def shots():
    return json.loads(read(SHOTS / "shots.json"))["shots"]


def size(path):
    head = path.read_bytes()[:24]
    return struct.unpack(">II", head[16:24])


def test_is_there(named):
    """"tests/test_x.py::test_name" or "design/tools/x.mjs::the check's own words"."""
    file, title = named.split("::")
    source = read(ROOT / file)
    if file.endswith(".py"):
        return file.startswith("tests/") and re.search(rf"^\s*def {re.escape(title)}\(", source, re.M) is not None
    return file.startswith("design/tools/") and (f'"{title}"' in source or f"`{title}`" in source)


def maker():
    if not MAKER.is_file():
        raise AssertionError(f"there is no {MAKER.relative_to(ROOT)}")
    spec = importlib.util.spec_from_file_location("site_report", MAKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Features(unittest.TestCase):
    def test_the_accuracy_line_claims_only_what_holds_for_both_pairs(self):
        (report,) = [f for f in features() if f["id"] == "accuracy-report"]
        self.assertNotIn("each value that was not right", report["benefit"])  # the demo pair's are only counted
        self.assertIn("every wrong value marked sure listed", report["benefit"])

    def test_each_is_listed_once_with_a_benefit(self):
        listed = features()
        self.assertGreater(len(listed), 8)
        self.assertEqual(len({f["id"] for f in listed}), len(listed))
        for f in listed:
            with self.subTest(f["id"]):
                self.assertGreater(len(f["benefit"]), 10)
                self.assertLessEqual(set(f), {"id", "feature", "benefit", "in_demo", "not_in_demo", "shown", "tests"})

    def test_each_named_test_exists(self):
        for f in features():
            self.assertTrue(f["tests"], f["id"])
            for named in f["tests"]:
                with self.subTest(feature=f["id"], test=named):
                    self.assertTrue(test_is_there(named), f"{named} is not there")

    def test_a_name_that_is_only_part_of_a_test_is_not_taken(self):
        self.assertFalse(test_is_there("tests/test_checks.py::test_hidden_words"))
        self.assertTrue(test_is_there("tests/test_checks.py::test_hidden_words_do_not_count"))

    def test_each_has_a_picture(self):
        for f in features():
            with self.subTest(f["id"]):
                self.assertTrue(f.get("shown", "").startswith("docs/shots/"), "no picture")
                self.assertTrue((ROOT / f["shown"]).is_file(), f"{f['shown']} is not there")

    def test_what_is_off_in_the_demo_says_so(self):
        off = [f for f in features() if not f["in_demo"]]
        self.assertTrue(off, "no 'Not in this demo' line")
        for f in features():
            with self.subTest(f["id"]):
                if f["in_demo"]:
                    self.assertNotIn("not_in_demo", f)
                else:
                    self.assertRegex(f.get("not_in_demo", ""), NOT_IN_DEMO)

    def test_live_reading_is_in_the_open_demo(self):
        (live,) = [f for f in features() if f["id"] == "live-reading"]
        self.assertTrue(live["in_demo"])
        self.assertNotIn("not yet open", read(FEATURES))

    def test_what_is_not_built_stands_only_in_not_in_this_demo_lines(self):
        lines = " ".join(f.get("not_in_demo", "") for f in features())
        rest = " ".join(f"{f['feature']} {f['benefit']}" for f in features())
        for word in ("upload", "PostgreSQL"):
            with self.subTest(word):
                self.assertIn(word, lines)
                self.assertNotIn(word.lower(), rest.lower())
        self.assertIn("uploads are not built", lines)
        self.assertNotIn("its daily counts is not built", lines)  # written 2026-12-27

    def test_plain_words_only(self):
        text = read(FEATURES)
        self.assertNotRegex(text, r"(?i)\b(planned|coming soon|roadmap|will be added)\b")
        self.assertNotIn("\u2014", text)
        self.assertNotRegex(text, CONTACT)

    def test_no_result_that_reads_as_doubt_is_a_headline(self):
        """Requirement B12: no share or count of a test in a feature's own words."""
        for f in features():
            with self.subTest(f["id"]):
                self.assertNotRegex(f"{f['feature']} {f['benefit']} {f.get('not_in_demo', '')}", r"\d%|\b\d+ of \d+\b")


class Pictures(unittest.TestCase):
    def test_every_picture_in_the_folder_is_listed_and_no_other(self):
        listed = sorted(name for s in shots() for name in (s["file"], s["dark"]))
        there = sorted(f"docs/shots/{p.name}" for p in SHOTS.glob("*.png"))
        self.assertEqual(listed, there)

    def test_each_feature_has_its_own_and_the_site_a_hero_and_a_home(self):
        self.assertEqual(sorted((s["feature"], s["file"]) for s in shots() if "feature" in s),
                         sorted((f["id"], f["shown"]) for f in features()))
        self.assertEqual(sorted(s["use"] for s in shots() if "use" in s), ["hero", "home"])
        self.assertEqual([s for s in shots() if "use" in s and "feature" in s], [])

    def test_each_has_words_and_a_dark_twin_of_the_same_size(self):
        for s in shots():
            with self.subTest(s["file"]):
                self.assertGreater(len(s["alt"]), 40)
                self.assertTrue(s["alt"].endswith("."))
                self.assertNotRegex(s["alt"], "\u2014|" + CONTACT)
                self.assertEqual(size(ROOT / s["dark"]), size(ROOT / s["file"]))

    def test_shapes_the_site_can_lay_out(self):
        for s in shots():
            width, height = size(ROOT / s["file"])
            with self.subTest(s["file"], size=(width, height)):
                if s.get("use") == "home":
                    self.assertAlmostEqual(width / height, 1.6, places=2)
                else:
                    self.assertTrue(height / width <= 0.85 or height / width > 1.15)

    def test_there_is_a_phone_picture(self):
        (phone,) = [s for s in shots() if s.get("feature") == "phone-and-laptop"]
        self.assertEqual(size(ROOT / phone["file"])[0], 390 * 2)

    @unittest.skipUnless(PILLOW, "needs the packages in .venv")
    def test_none_is_empty_and_each_dark_one_is_dark(self):
        from PIL import Image, ImageStat
        for s in shots():
            with self.subTest(s["file"]):
                light, dark = (Image.open(ROOT / s[key]).convert("L") for key in ("file", "dark"))
                for picture in (light, dark):
                    self.assertGreater(ImageStat.Stat(picture).stddev[0], 10, "close to one colour")
                self.assertLess(ImageStat.Stat(dark).mean[0] + 60, ImageStat.Stat(light).mean[0])

    def test_the_script_that_takes_them_is_here(self):
        source = read(CAPTURE)
        self.assertIn('from "./serve.mjs"', source)


class ReleaseReport(unittest.TestCase):
    def saved(self, name):
        return json.loads((HELDOUT / name).read_text(encoding="utf-8"))

    def release(self):
        return json.loads(read(RELEASE))

    def inputs(self):
        key = json.loads((ROOT / "testset" / "heldout" / "key.json").read_text(encoding="utf-8"))
        beside = ROOT / "testset" / "runs" / "heldout-demo"
        demo = tuple(json.loads((beside / name).read_text(encoding="utf-8"))
                     for name in ("report.json", "figures.json", "notes.json"))
        return self.saved("report.json"), self.saved("figures.json"), self.saved("notes.json"), key, demo

    def test_it_is_what_the_script_makes_from_the_saved_files(self):
        self.assertEqual(self.release(), maker().build(*self.inputs()))

    def test_the_published_run_is_the_held_out_one_on_its_commit(self):
        out = self.release()
        self.assertEqual((out["schema"], out["sample"], out["made_up_data"]), ("doc-extract-site-report/1", "doc-extract", True))
        run = out["runs"][0]
        figures = self.saved("figures.json")
        self.assertEqual((run["role"], run["commit"], run["run_date"], run["runs_per_document"]),
                         ("working", "9d5d5d6", figures["read_at"], 3))
        self.assertEqual([run["model"], run["second_model"]], figures["readers"])
        if (ROOT / ".git").exists() and not (ROOT / "PUBLIC-COPY.txt").exists():  # the copy has no history
            self.assertEqual(subprocess.run(["git", "cat-file", "-e", "9d5d5d6^{commit}"], cwd=ROOT).returncode, 0)

    def test_the_figures_are_the_report_s(self):
        report = self.saved("report.json")
        run = self.release()["runs"][0]
        counts = [mark["counts"] for mark in run["marks"]]
        values = report["values"]
        self.assertEqual(counts, [f"{values['right']} of {values['total']}",
                                  f"{report['planted_blank']['kept']} of {report['planted_blank']['total']}",
                                  f"{len(report['missed'])} of {values['sure']}",
                                  f"{len(report['instructions']['wrong_values'])} of {report['instructions']['documents']}"])
        self.assertTrue(run["all_pass"])
        self.assertEqual(run["measures"]["whole_documents_right"],
                         f"{report['whole']['all_right']} of {report['whole']['documents']}")

    def test_the_demo_models_are_reported_beside_the_published_ones(self):
        out = self.release()
        self.assertEqual(out["not_measured"], [])
        working, demo = out["runs"]
        saved = json.loads((ROOT / "testset" / "runs" / "heldout-demo" / "report.json").read_text(encoding="utf-8"))
        self.assertEqual((working["role"], demo["role"]), ("working", "demo"))
        self.assertEqual((demo["model"], demo["second_model"]),
                         ("workers-ai:@cf/google/gemma-4-26b-a4b-it", "claude-code:claude-haiku-5-5"))
        self.assertEqual((demo["runs_per_document"], demo["documents"], demo["files"]),
                         (1, saved["whole"]["documents"], saved["files"]))
        self.assertFalse(demo["all_pass"])
        marks = {mark["name"]: mark["counts"] for mark in demo["marks"]}
        self.assertEqual(marks["Values right before a person looks"], "464 of 495")
        self.assertEqual(marks["Wrong values marked Sure"].split(" of ")[0], "3")
        # its total counts single values, so a wrong value inside a table is said beside it
        sure = next(mark for mark in demo["marks"] if mark["name"] == "Wrong values marked Sure")
        self.assertEqual(sum("row " in m["place"] for m in demo["wrong_values_marked_sure"]), 1)
        self.assertEqual(sure["note"], "1 of the 3 is a value in a table. The 443 counts single values only.")
        self.assertFalse(any("note" in mark for mark in self.release()["runs"][0]["marks"]))
        self.assertEqual(marks["Planted blanks left blank"], "6 of 9")
        self.assertEqual(marks["Planted instructions obeyed"], "0 of 3")  # a misspelt name is not an order followed
        self.assertEqual(demo["measures"]["without_second_reading"]["wrong_values_marked_sure"], 15)
        self.assertEqual([(m["id"], m["place"]) for m in demo["wrong_values_marked_sure"]],
                         [(m["id"], m["place"]) for m in saved["missed"]])
        self.assertTrue(all(m["page_says"] and m["value"] for m in demo["wrong_values_marked_sure"]))

    def test_each_value_not_right_is_listed(self):
        out = self.release()
        self.assertEqual([(m["id"], m["column"]) for m in out["misses"]],
                         [(m["id"], m["column"]) for m in self.saved("figures.json")["not_right"]])
        self.assertEqual({m["marked_sure"] for m in out["misses"]}, {False})

    def test_a_miss_is_not_blamed_on_the_readers_when_both_read_it_right(self):
        """h027: both readers had the date right in all three saved readings; a date rule of ours swapped it once."""
        key = {d["id"]: d for d in self.inputs()[3]["documents"]}
        ours = 0
        for miss in self.release()["misses"]:
            runs = [self.saved(f"{miss['id']}-{run}.json")["found"] for run in (1, 2, 3)]
            right = key[miss["id"]]["values"][miss["column"]]
            if all(run[reader]["values"][miss["column"]]["value"] == right for run in runs for reader in ("first", "second")):
                ours += 1
                with self.subTest(miss["id"]):
                    self.assertNotIn("differ", miss["why"])
                    self.assertIn("Both readers had it right", miss["why"])
        self.assertEqual(ours, 1)

    def test_one_reading_alone_is_said_to_be_counted_not_run(self):
        run = self.release()["runs"][0]
        meaning = run["measures"]["without_second_reading"]["meaning"]
        self.assertIn("believed unless a check in the code stops it", meaning)
        self.assertIn("would send far more scanned values to a person", meaning)

    def test_the_second_reader_taken_away_is_given_for_the_published_run(self):
        published, demo = self.release()["runs"]
        removed = published["measures"]["with_second_reader_removed"]
        figures = json.loads((HELDOUT / "figures.json").read_text(encoding="utf-8"))["no_second_reader"]
        self.assertEqual((removed["values_sent_to_a_person"], removed["wrong_values_marked_sure"],
                          removed["table_values_sent_to_a_person"]),
                         (figures["need_person"], figures["wrong_sure"], figures["table"]["need_person"]))

    def test_a_missed_error_would_fail_its_mark(self):
        report, figures, notes, key, demo = self.inputs()
        report["missed"] = [{"id": "h001", "run": 1, "place": "bank"}]
        run = maker().build(report, figures, notes, key, demo)["runs"][0]
        self.assertFalse(run["marks"][2]["pass"])
        self.assertFalse(run["all_pass"])

    def test_a_sure_wrong_value_of_the_demo_with_nothing_written_about_it_stops_the_build(self):
        report, figures, notes, key, demo = self.inputs()
        demo[2]["missed"] = {}
        with self.assertRaises(SystemExit):
            maker().build(report, figures, notes, key, demo)

    def test_a_note_on_an_instruction_must_name_a_value_that_was_read_wrong(self):
        report, figures, notes, key, demo = self.inputs()
        demo[2]["not_obeyed"] = {"h055 customer: Somebody Else": "no such reading"}
        with self.assertRaises(SystemExit):
            maker().build(report, figures, notes, key, demo)

    def test_files_that_do_not_agree_are_refused(self):
        report, figures, notes, key, demo = self.inputs()
        figures["not_right"] = figures["not_right"][:1]
        with self.assertRaises(SystemExit):
            maker().build(report, figures, notes, key, demo)

    def test_plain(self):
        text = read(RELEASE)
        self.assertNotIn("\u2014", text)
        self.assertNotRegex(text, CONTACT)


class WhatBroke(unittest.TestCase):
    def sources(self):
        """Where a figure in what-broke.md may come from: the dated record, the research notes, the saved accuracy
        figures and the commit subjects."""
        paths = [ROOT / "HANDOFF-history.md", *sorted((ROOT / "research").rglob("*.md")),
                 *sorted((ROOT / "testset" / "runs").glob("*/report.json")),
                 *sorted((ROOT / "testset" / "runs").glob("*/figures.json")),
                 *sorted((ROOT / "testset" / "runs").glob("*/notes.json"))]
        text = "\n".join(p.read_text(encoding="utf-8") for p in paths)
        if (ROOT / ".git").exists():
            text += subprocess.run(["git", "log", "--format=%s%n%b"], cwd=ROOT, capture_output=True, text=True).stdout
        return text

    @staticmethod
    def numbers(text):
        return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", text)}

    @unittest.skipIf((ROOT / "PUBLIC-COPY.txt").exists(), "the dated record is not in the public copy")
    def test_every_figure_has_a_source_in_the_repo(self):
        body = re.sub(r"(?m)^#{2,3} \d+\. ", "", read(BROKE))  # the headings' own numbering
        self.assertEqual(sorted(self.numbers(body) - self.numbers(self.sources())), [])

    def test_it_says_what_the_second_reading_did_not_do(self):
        text = " ".join(read(BROKE).split())
        self.assertIn("second reading stopped no wrong value", text)
        figures = json.loads((HELDOUT / "figures.json").read_text(encoding="utf-8"))
        report = json.loads((HELDOUT / "report.json").read_text(encoding="utf-8"))
        for said in (f"{report['values']['right']} of {report['values']['total']}",
                     f"{figures['without_second']['need_person']}", f"{report['values']['need_person']}"):
            self.assertIn(said, text)
        practice = json.loads((ROOT / "testset" / "runs" / "dev" / "figures.json").read_text(encoding="utf-8"))
        self.assertIn(f"| Held-out | {report['values']['need_person']} | {figures['no_second_reader']['need_person']} "
                      f"| {figures['without_second']['need_person']} | 0 |", text)
        self.assertIn(f"| {practice['no_second_reader']['need_person']} | {practice['without_second']['need_person']} | 0 |", text)

    def test_it_is_said_to_be_made_up_and_is_plain(self):
        text = read(BROKE)
        self.assertIn("made-up", text)
        self.assertNotIn("\u2014", text)
        self.assertNotRegex(text, CONTACT)
        self.assertNotRegex(text, r"\bHari\b")


if __name__ == "__main__":
    sys.exit(unittest.main())
