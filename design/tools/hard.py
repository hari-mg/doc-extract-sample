"""python3 design/tools/hard.py -> the mock-up's outcomes against the real rules in doc_extract/checks.py."""
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
from doc_extract.checks import check_document, compare_file, load_type  # noqa: E402

TYPES = {"inv": "invoice", "pay": "payslip", "st": "bank_statement", "form": "application_form"}
KIND = {short: load_type(ROOT / "config" / "types" / f"{name}.toml") for short, name in TYPES.items()}
ROW = {"inv": "iqul", "st": "dtab"}
SINGLE = {"inv": "sup cus number date due sub tax total", "pay": "er ee date from to gross ded net",
          "st": "bank who acc from to open close", "form": "biz who date ask term purpose sales loan pay sig"}


def cell(value):
    return {"value": value, "words": value, "page": 1}


def reading(kind, values, rows):
    return {"values": dict(zip(kind["values"], map(cell, values))),
            "rows": [dict(zip(kind["rows"], map(cell, row))) for row in rows]}


def from_page(short, got):
    letters, rows = ROW.get(short, ""), []
    while letters and f"{short}.{letters[0]}{len(rows)}" in got:
        rows.append([got[f"{short}.{letter}{len(rows)}"] for letter in letters])
    return reading(KIND[short], [got[f"{short}.{name}"] for name in SINGLE[short].split()], rows)


def places(short, checked, states):
    out = {f"{short}.{name}" for name, found in zip(SINGLE[short].split(), checked["values"].values())
           if found["state"] in states}
    return out | {f"{short}.{letter}{i}" for i, row in enumerate(checked["rows"])
                  for letter, found in zip(ROW[short], row.values()) if found["state"] in states}


def not_sure(short, checked):
    return places(short, checked, {"Needs a check", "Blank"})


def amounts(text):
    return [round(float(n.replace(",", "")) * 100) for n in re.findall(r"-?\d[\d,]*\.\d\d", text)]


def said_right(keys, why, one):
    """A reason names the figures on the page and the total they really come to."""
    v = [round(float(one[k].replace(",", "")) * 100) for k in keys]
    got = amounts(why)
    if keys[-1] == "inv.sub":
        return got == [sum(v[:-1]), v[-1]]
    if keys[-1] == "st.close":
        return got == v
    return got == [v[0], v[1], v[0] - v[1] if keys[0] == "pay.gross" else v[0] + v[1], v[2]]


FORM_WORDS = {"form.purpose": "☒ Stock", "form.sig": "O. Tennick", "form.biz": "Barrowquay Bakery"}
problems = []


def expect(name, got, want):
    if got != want:
        problems.append(name)
        print("DIFFERS", name, "got", got, "expected", want)


data = json.loads(subprocess.run(["node", str(Path(__file__).with_name("hard-dump.mjs"))], check=True,
                                 capture_output=True, text=True).stdout)
wrong = 0
for case in data["hard"]:
    short = case["doc"]
    second = case["two"] and from_page(short, case["two"])
    poor = case["blur"] == 3 or abs(case["tilt"]) == 10
    checked = check_document(KIND[short], from_page(short, case["one"]), second, poor_pages={1} if poor else ())
    real = not_sure(short, checked)
    if (real != set(case["bad"]) or places(short, checked, {"Blank"}) != set(case["blank"])
            or poor != case["poor"] or not all(said_right(k, why, case["one"]) for k, why in case["why"])):
        wrong += 1
        if wrong < 6:
            print("DIFFERS", {k: case[k] for k in ("doc", "blur", "tilt", "smudge", "chg", "to", "mode")},
                  "page only:", sorted(set(case["bad"]) - real), "code only:", sorted(real - set(case["bad"])))
print(f"Try a hard page: {len(data['hard']) - wrong} of {len(data['hard'])} outcomes match checks.py")

clean = {c["doc"]: c["one"] for c in data["hard"] if not (c["blur"] or c["tilt"] or c["smudge"] or c["chg"])}
for short, one in clean.items():
    for key, value in one.items():
        expect(f"drawn page {key}", data["drawn"][short].get(key), FORM_WORDS.get(key, value))

first, second = data["file"]
states, docs = Counter(), {}
for i, short in enumerate(["form", "st", "pay", "inv"]):
    one, two = (reading(KIND[short], got["docs"][i], got.get(short, []) if short in ROW else []) for got in (first, second))
    docs[short] = one
    checked = check_document(KIND[short], one, None if two is None else two)
    for place, found in [(short, checked["values"])] + [(f"{short} row {n + 1}", row) for n, row in enumerate(checked["rows"])]:
        for name, got in found.items():
            states[got["state"]] += 1
            if got["state"] != "Sure":
                print("  example file:", place, name, got["state"], got["reasons"], "Accept saves", got["offer"])
print("Example file, before comparing the documents:", dict(states))
expect("example file states", dict(states), {"Sure": 77, "Needs a check": 3, "Blank": 1})
print("  documents that disagree:", compare_file(docs["form"], docs["pay"], docs["st"]))

rows = data["fix"]
single = ["Pennywether Timber", "Oakenledge Joinery", "PT-3402", "21 Oct 2026", "20 Nov 2026", "389.00", "38.90", "427.90"]
doubled = rows[:4] + [rows[3]] + rows[4:]
def second_file(one, two):
    return check_document(KIND["inv"], reading(KIND["inv"], single, one), reading(KIND["inv"], single, two))


for name, one, two, want in (("missing row", rows[:-1], rows, 9), ("row read twice", doubled, rows, 13),
                             ("after Add row or Remove row", rows, rows, 0)):
    expect(f"second file, {name}", len(not_sure("inv", second_file(one, two))), want)
# After an answer that leaves the sum apart, the queue holds exactly the figures the rules still doubt.
for name, table in (("dropped", rows[:-1]), ("kept", doubled)):
    checked = second_file(table, table)
    want = [[f"Line total, line {i + 1}", row[3]] for i, row in enumerate(table)
            if checked["rows"][i]["line_total"]["state"] != "Sure"]
    want += [["Subtotal", "389.00"]] if checked["values"]["subtotal"]["state"] != "Sure" else []
    expect(f"second file, queue after the row is {name}", data[name], want)
    expect(f"second file, all doubts when {name}", len(not_sure("inv", checked)), len(want))
print("Drawn pages, example file and second file:", "all match" if not problems else f"{len(problems)} differ")
sys.exit(bool(wrong or problems))
