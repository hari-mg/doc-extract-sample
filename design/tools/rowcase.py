"""The demo's data with table rows that the two readings do not agree on, for design/tools/rows.mjs. None of the
example files has such a row, so these are the recorded readings with a row taken out or doubled. Test data only:
it is never part of the demo.

.venv/bin/python -B design/tools/rowcase.py <folder to write> [blanks|pieces]
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "examples"))
import build  # noqa: E402

# file, document, which reading loses or repeats a row, the row, how often it then appears, and what a reading says
# differently in that row
# All are PDFs with their own text: on a scan a model has to point at each value, and none is called here.
CASES = [("cycles", "invoice-october.pdf", "second", -1, 0, {}),    # the second reader missed the last line
         # the first reader read a line twice, and the two readers differ on its item
         ("joinery", "invoice-timber.pdf", "first", -1, 2, {"second": {"item": "Brass screws"}}),
         ("cycles", "statement-october.pdf", "second", 1, 0, {}),  # a statement row one reader missed: balances, not a total
         ("joinery", "statement-october.pdf", "first", 3, 0, {}),  # the first reader missed the only loan payment
         ("bakery", "invoice-october.pdf", "second", -1, 0, {}),   # two lines missed by the second reader,
         ("bakery", "invoice-october.pdf", "second", 0, 0, {"first": {"quantity": "21"}})]  # one of them misread by the first
BOTH = {"first": {"line_total": None}, "second": {"line_total": None}}, {"first": {"unit_price": None}, "second": {"unit_price": None}}
BLANKS = [("joinery", "invoice-timber.pdf", "first", -1, 2, BOTH[0]),    # a line read twice, with no line total
          ("cycles", "invoice-october.pdf", "first", -1, 2, BOTH[1]),    # the same with no unit price, which no sum covers
          ("cycles", "statement-october.pdf", "second", 1, 0, {"first": {"description": None}})]  # a missed row, part blank


# the two screens a person can only set aside, and a page with hidden words: for design/tools/pieces.mjs
SET_ASIDE = {("joinery", "scan-0042.jpg"): "more_than_one", ("joinery", "invoice-fixings.pdf"): "unreadable"}
HIDDEN = {("bakery", "application-form.pdf"): [1], ("bakery", "payslip-october.jpg"): [1],  # the two sides of a disagreement
          ("bakery", "statement-october.pdf"): [1], ("bakery", "invoice-october.pdf"): [1, 2]}


def pieces(out):
    """The demo's data with a file that holds two documents, one that could not be read, and pages with hidden words."""
    shutil.copytree(build.WEB / "data", out, dirs_exist_ok=True)
    data = json.loads((out / "files.json").read_text(encoding="utf-8"))
    for n, file in enumerate(build.files()):
        record = build.recorded(file)
        for d, listed in enumerate(file["documents"]):
            if problem := SET_ASIDE.get((file["id"], listed["name"])):
                record["documents"][d] = {**record["documents"][d], "as": {},
                                          "found": {**record["documents"][d]["found"], "type": None, "problem": problem}}
        built = json.loads(json.dumps(build.build_file(out, file, record)))
        for d, listed in enumerate(file["documents"]):
            if numbers := HIDDEN.get((file["id"], listed["name"])):
                built["documents"][d]["hidden_pages"] = numbers
        data["files"][n] = built
    (out / "files.json").write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")


def main(out, listed_cases=CASES):
    shutil.copytree(build.WEB / "data", out, dirs_exist_ok=True)
    data = json.loads((out / "files.json").read_text(encoding="utf-8"))
    for n, file in enumerate(build.files()):
        cases = [case for case in listed_cases if case[0] == file["id"]]
        if not cases:
            continue
        record = build.recorded(file)
        for _, name, reading, at, times, changes in cases:
            document = next(d for d, listed in zip(record["documents"], file["documents"], strict=True) if listed["name"] == name)
            for who, said in changes.items():
                for column, value in said.items():
                    cell = document["found"][who]["rows"][at][column]
                    cell.update(value=value, **({"words": None} if value is None else {}))
            rows = document["found"][reading]["rows"]
            rows[at:at + 1 or None] = [rows[at]] * times
        data["files"][n] = json.loads(json.dumps(build.build_file(out, file, record)))
    (out / "files.json").write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[2:] == ["pieces"]:
        pieces(Path(sys.argv[1]))
    else:
        main(Path(sys.argv[1]), BLANKS if sys.argv[2:] == ["blanks"] else CASES)
