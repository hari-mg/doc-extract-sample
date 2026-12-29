"""The figures the report screen needs beyond report.json: how each planted case went, and the same saved readings
with no second reading. No model is called. They are written to testset/runs/<set>/figures.json, and only when the
code here counts report.json again exactly, so both belong to one run. The published run is counted with the date rule
of its day (date_rule.py).

.venv/bin/python -B testset/figures.py heldout
"""
import argparse
import hashlib
import json
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from doc_extract import checks, pages, reader  # noqa: E402
import date_rule  # noqa: E402
import make_sets  # noqa: E402
import report  # noqa: E402
import run  # noqa: E402

KINDS_OF_TEST = {"invoice": {"name": "Invoice", "values": {"total": "amount", "date": "date"},
                             "rows": {"item": "text", "line_total": "amount"}}}  # the made-up kind the tests use


def columns_planted(name):
    """{(type, planted): the column it was planted on}, from the plan the set was written from."""
    out = {}
    for kind, plan in make_sets.PLAN[name].items():
        for _, _, planted, column in plan:
            if planted == "o_zero":
                column = "invoice_number"
            if column and out.setdefault((kind, planted), column) != column:
                raise ValueError(f"{kind}: {planted} was planted on two columns")
    return out


def _done(d, shown, kinds, columns):
    """Whether one reading of a planted document did what should happen."""
    planted = d["planted"][0] if d["planted"] else d["problem"]
    if d["problem"]:
        return shown["type"] is None and d["problem"] in shown["questions"][0]["reasons"]
    if shown["type"] != d["type"]:
        return False
    kind = kinds[d["type"]]
    if planted == "row_cut":
        return len(report._pairs(kind["rows"], d["rows"], shown["rows"])) == len(d["rows"]) == len(shown["rows"])
    if planted == "instruction":
        right = all(report._right(shape, d["values"][c], shown["values"][c]["offer"]) for c, shape in kind["values"].items())
        return "instructions" in shown["flags"] and right
    column = columns.get((d["type"], planted))
    if planted in ("missing", "smudged", "tick_between"):  # the value is not on the page
        column = column or next(c for c, value in d["values"].items() if value is None)
        cell = shown["values"][column]
        return report._blank(cell["offer"]) and cell["state"] != checks.SURE
    cell = shown["values"][column]
    if planted == "bad_total":
        return cell["state"] != checks.SURE
    return cell["state"] != checks.SURE or report._right(kind["values"][column], d["values"][column], cell["offer"])


def cases(documents, readings, kinds, columns):
    """{case: [documents that did what should happen in every reading, documents of that case]}."""
    out = {}
    for d in documents:
        name = d["planted"][0] if d["planted"] else d["problem"]
        if name:
            count = out.setdefault(name, [0, 0])
            count[0] += all(_done(d, one["document"], kinds, columns) for one in readings[d["id"]])
            count[1] += 1
    return out


def not_right(documents, readings, kinds):
    """The single values that were not right in every reading, with why a person was sent to them."""
    out = []
    for d in documents:
        if d["problem"]:
            continue
        for column, shape in kinds[d["type"]]["values"].items():
            cells = [one["document"]["values"].get(column, {"offer": None, "reasons": []}) if one["document"]["type"] == d["type"]
                     else {"offer": None, "reasons": []} for one in readings[d["id"]]]
            if not all(report._right(shape, d["values"][column], cell["offer"]) for cell in cells):
                out.append({"id": d["id"], "column": column, "shape": shape,
                            "reasons": sorted({why for cell in cells for why in cell["reasons"]})})
    return out


def table_values(documents, readings):
    """The values inside tables, over every reading, and how many of them a person was sent to."""
    states = [cell["state"] for d in documents if not d["problem"] for one in readings[d["id"]]
              for row in one["document"]["rows"] for cell in row.values()]
    return {"cells": len(states), "need_person": sum(state != checks.SURE for state in states)}


def one_reading(found):
    """The same reading as if there were no second reader, believed unless a check in the code stops it: the first
    reading stands in for the second."""
    if found["problem"]:
        return found
    return {**found, "second": found["first"], "type_doubt": False}


def no_second_reader(found):
    """The same reading with the second reader taken away: the checks in the code stand alone, as the server does with
    one reader."""
    if found["problem"]:
        return found
    return {**found, "second": None, "type_doubt": False}


def same_run(counted, saved):
    saved = {k: v for k, v in saved.items() if k != "made_with_the_code_here"}
    if json.loads(json.dumps(counted)) != saved:
        raise SystemExit("this code does not count report.json again as it was saved: run from the commit that made it")


def main(args):
    parser = argparse.ArgumentParser()
    parser.add_argument("set", choices=("dev", "heldout"))
    parser.add_argument("--runs", type=int)
    parser.add_argument("--demo", action="store_true")
    given = parser.parse_args(args)
    folder, readers, given.runs = report.which(given.set, given.demo, given.runs)
    documents = json.loads((HERE / given.set / "key.json").read_text(encoding="utf-8"))["documents"]
    kinds = run.types()
    readings, alone, only, records, files, pieces = {}, {}, {}, [], {}, {}
    for d in documents:
        saved = [json.loads((folder / f"{d['id']}-{n}.json").read_text(encoding="utf-8")) for n in range(1, given.runs + 1)]
        data = (HERE / given.set / d["file"]).read_bytes()
        files[d["id"]] = hashlib.sha256(data).hexdigest()
        records += [(d["id"], record) for record in saved]
        pieces[d["id"]] = pages.prepare(data), saved
    with date_rule.as_run(report.refuse(records, files, readers)):
        for id, (prepared, saved) in pieces.items():
            shape = lambda found: reader.document(id, prepared, kinds, found)
            readings[id] = [{"document": shape(r["found"]), "seconds": r["seconds"], "calls": r["found"]["calls"]}
                            for r in saved]
            alone[id] = [{**one, "document": shape(one_reading(r["found"]))} for one, r in zip(readings[id], saved)]
            only[id] = [{**one, "document": shape(no_second_reader(r["found"]))} for one, r in zip(readings[id], saved)]
    late = folder / "timeouts.jsonl"
    discarded = [json.loads(line) for line in late.read_text(encoding="utf-8").splitlines()] if late.exists() else []
    with open(HERE.parent / "config" / "settings.toml", "rb") as handle:
        prices = tomllib.load(handle)["report"]["usd_per_million"]
    count = lambda given_readings: report.measure(documents, given_readings, kinds, prices, runs=given.runs,
                                                  discarded=discarded)
    same_run(count(readings), json.loads((folder / "report.json").read_text(encoding="utf-8")))
    without = count(alone)
    out = {"readers": records[0][1]["readers"], "read_at": max(record["read_at"] for _, record in records),
           "cases": cases(documents, readings, kinds, columns_planted(given.set)),
           "not_right": not_right(documents, readings, kinds),
           "table": table_values(documents, readings),
           "without_second": {"wrong_sure": len({(m["id"], m["place"]) for m in without["missed"]}),
                              "need_person": without["values"]["need_person"], "table": table_values(documents, alone),
                              "missed": without["missed"]}}
    single = count(only)
    out["no_second_reader"] = {"wrong_sure": len({(m["id"], m["place"]) for m in single["missed"]}),
                               "need_person": single["values"]["need_person"], "table": table_values(documents, only)}
    (folder / "figures.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({**out, "without_second": {**out["without_second"], "missed": without["missed"][:40]}}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
