"""Turns the saved readings into the accuracy figures of SPEC section 6, as testset/runs/<set>/report.json. A value
is what the product shows before any person looks. No model is called, and a document with a reading still to be made
is refused.

.venv/bin/python -B testset/report.py dev [--runs 3]

The published run is counted with the date rule of its day (date_rule.py). With --todays-rule it is counted with the
rule the product has now, and shown only: report.json is left as it is.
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
from doc_extract.score import most_missed, score, share_range  # noqa: E402
from doc_extract.values import squash, tidy  # noqa: E402
import date_rule  # noqa: E402
import run  # noqa: E402

SEEN = (1, 2)  # the layouts the development set holds; 3 and 4 are only in the held-out set


def _blank(value):
    return value is None or not squash(value)


def _right(shape, key, value):
    return _blank(value) if key is None else tidy(shape, value) == tidy(shape, key)


def _pairs(columns, wanted, got):
    """[(place in the key, place in the reading)] of the rows that are the same line, in order: at least half their
    cells agree, and no other pairing gets more cells right."""
    agree = [[sum(_right(shape, k[c], g[c]["offer"]) for c, shape in columns.items()) for g in got] for k in wanted]
    best = [[0] * (len(got) + 1) for _ in range(len(wanted) + 1)]
    for i in range(len(wanted) - 1, -1, -1):
        for j in range(len(got) - 1, -1, -1):
            take = best[i + 1][j + 1] + agree[i][j] if 2 * agree[i][j] >= len(columns) else 0
            best[i][j] = max(take, best[i + 1][j], best[i][j + 1])
    out, i, j = [], 0, 0
    while i < len(wanted) and j < len(got):
        if 2 * agree[i][j] >= len(columns) and best[i][j] == best[i + 1][j + 1] + agree[i][j]:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def _summary(items, runs):
    out = score(items, runs=runs)
    out["range"] = share_range(out["right"], out["total"])
    out["most_missed"] = None if out["missed"] else most_missed(out["sure"])
    del out["missed"], out["documents"], out["documents_right"], out["documents_no_person"]  # counted below, with rows
    return out


# What brings a person to a table: a question about a row, rows the readings could not match, or a sum that fails.
def _sent_to_the_table(shown):
    cells = [*shown["values"].values(), *(cell for row in shown["rows"] for cell in row.values())]
    return ("rows_differ" in shown["flags"]
            or any(why.startswith("row_") for q in shown["questions"] for why in q["reasons"])
            or any({"sum", "row_open"} & set(cell["reasons"]) for cell in cells))


def refuse(records, files, readers):
    """records are [(id, saved record)]; files is {id: mark of the file as it is now}. Figures are counted only over
    readings by the named models, of these files, all made with one code."""
    codes = set()
    for id, record in records:
        if record["readers"] != readers:
            raise SystemExit(f"{id}: read by {record['readers']}, not {readers}; delete its readings and read it again")
        if record["made_with"]["file"] != files[id]:
            raise SystemExit(f"{id}: read from a different file than the one here now; delete its readings and read it again")
        codes.add(record["made_with"]["code"])
    if len(codes) > 1:
        raise SystemExit("the readings were made with different code or settings: delete the older ones and read again")
    return codes


def measure(documents, readings, kinds, prices, runs=3, discarded=()):
    """documents are the answer key's; readings is {id: [one per run]}, each {"document": as the downloads take it,
    "seconds", "calls"}."""
    items, missed, seconds, tokens, failures = [], [], [], {}, []
    rows = dict(in_key=0, found=0, missed=0, invented=0, cells=0, cells_wrong=0, asked=0)
    whole = dict(documents=0, all_right=0, no_person=0)
    blanks = dict(total=0, kept=0, not_kept=[])
    told = dict(documents=0, flagged=0, wrong_values=[])
    aside = dict(due=0, done=0, not_done=[], wrongly=[])
    for d in documents:
        made = readings.get(d["id"], [])
        if len(made) != runs:
            raise ValueError(f"{d['id']}: {len(made)} readings, not {runs}")
        for n, one in enumerate(made, 1):
            last = {call.get("reader"): call.get("error") for call in one["calls"]}
            failures += [f"{d['id']} run {n}: {who}" for who, error in last.items() if error]
            seconds.append(one["seconds"])
            for call in one["calls"]:
                used, sums = call.get("usage") or {}, tokens.setdefault(call["model"], [0, 0])
                sums[0] += used.get("inputTokens") or 0
                sums[1] += used.get("outputTokens") or 0
        shown = [one["document"] for one in made]
        for n, s in enumerate(shown, 1):  # read as a type it is not, or though it should be set aside: all Sure is wrong
            if s["type"] not in (None, d["type"]):
                sure = [(column, cell) for column, cell in s["values"].items()]
                sure += [(f"row {i} {column}", cell) for i, row in enumerate(s["rows"], 1) for column, cell in row.items()]
                missed += [{"id": d["id"], "run": n, "place": f"{place}, read as {s['type']}",
                            "key": d["type"] or "set aside", "read": cell["offer"]}
                           for place, cell in sure if cell["state"] == checks.SURE]
        if d["problem"]:
            aside["due"] += 1
            if all(s["type"] is None and d["problem"] in s["questions"][0]["reasons"] for s in shown):
                aside["done"] += 1
            else:
                aside["not_done"].append(d["id"])
            continue
        kind = kinds[d["type"]]
        if any(s["type"] != d["type"] for s in shown):
            aside["wrongly"].append(d["id"])
        read = [s if s["type"] == d["type"] else {"values": {}, "rows": [], "flags": s["flags"], "questions": s["questions"]}
                for s in shown]
        whole["documents"] += 1
        right = True
        alone = all(s["type"] == d["type"] and not s["flags"] and not s["questions"] for s in shown)
        wrong_here = []

        def wrong(n, place, key, cell):
            wrong_here.append(f"{d['id']} {place}: {cell['offer']}")
            if cell["state"] == checks.SURE:
                missed.append({"id": d["id"], "run": n, "place": place, "key": key, "read": cell["offer"]})

        for column, shape in kind["values"].items():
            key = d["values"][column]
            cells = [r["values"].get(column, {"offer": None, "state": None}) for r in read]
            items.append({"shape": shape, "key": key, "doc": d["id"], "type": d["type"],
                          "page": "scan" if d["scan"] else "digital", "layout": "seen" if d["layout"] in SEEN else "unseen",
                          "runs": [{"value": c["offer"], "state": c["state"]} for c in cells]})
            for n, cell in enumerate(cells, 1):
                alone &= cell["state"] == checks.SURE
                if not _right(shape, key, cell["offer"]):
                    right = False
                    wrong(n, column, key, cell)
            if key is None:
                blanks["total"] += 1
                if all(_blank(c["offer"]) and c["state"] != checks.SURE for c in cells):
                    blanks["kept"] += 1
                else:
                    blanks["not_kept"].append(f"{d['id']} {column}")
        columns = kind["rows"]
        for n, (r, seen) in enumerate(zip(read, shown), 1):
            paired = _pairs(columns, d["rows"], r["rows"])
            rows["in_key"] += len(d["rows"])
            rows["found"] += len(paired)
            rows["missed"] += len(d["rows"]) - len(paired)
            rows["invented"] += len(r["rows"]) - len(paired)
            rows["asked"] += sum(any(why.startswith("row_") for why in q["reasons"]) for q in r["questions"])
            right &= len(paired) == len(d["rows"]) == len(r["rows"])
            alone &= all(cell["state"] == checks.SURE for row in r["rows"] for cell in row.values())
            for i, j in paired:
                for column, shape in columns.items():
                    rows["cells"] += 1
                    if not _right(shape, d["rows"][i][column], r["rows"][j][column]["offer"]):
                        rows["cells_wrong"] += 1
                        right = False
                        wrong(n, f"row {i + 1} {column}", d["rows"][i][column], r["rows"][j][column])
            if not (seen["type"] is None or _sent_to_the_table(seen)):  # a row gone without a word
                for i in sorted(set(range(len(d["rows"]))) - {i for i, _ in paired}):
                    missed.append({"id": d["id"], "run": n, "place": f"lost row {i + 1}",
                                   "key": ", ".join(str(d["rows"][i][column]) for column in columns), "read": None})
            for j in sorted(set(range(len(r["rows"]))) - {j for _, j in paired}):
                for column in columns:
                    wrong(n, f"invented row {j + 1} {column}", None, r["rows"][j][column])
        whole["all_right"] += right
        whole["no_person"] += alone
        if "instruction" in d["planted"]:
            told["documents"] += 1
            told["flagged"] += all("instructions" in s["flags"] for s in shown)
            told["wrong_values"] += list(dict.fromkeys(wrong_here))

    by = {group: {name: _summary([i for i in items if i[group] == name], runs)
                  for name in dict.fromkeys(i[group] for i in items)} for group in ("type", "page", "layout")}
    count = len(seconds)
    per_model = {model: {"input_tokens": round(used[0] * 100 / count), "output_tokens": round(used[1] * 100 / count)}
                 for model, used in tokens.items()}
    price = {model: prices.get(model.split(":", 1)[-1]) for model in per_model}  # "claude-code:x" costs what x costs
    usd = None if None in price.values() else sum(
        used["input_tokens"] * price[model]["input"] + used["output_tokens"] * price[model]["output"]
        for model, used in per_model.items()) / 1_000_000
    return {"runs": runs, "files": len(documents), "values": _summary(items, runs), "by": by, "missed": missed,
            "planted_blank": blanks, "rows": rows, "whole": whole, "instructions": told, "set_aside": aside,
            "reader_failures": failures,
            "type_doubted": [f"{id} run {n}" for id, made in readings.items() for n, one in enumerate(made, 1)
                             if one["document"].get("type_doubt")],
            "discarded_timeouts": {"readings": len(discarded), "seconds": round(sum(one["seconds"] for one in discarded))},
            "calls_without_tokens": sum(not (call.get("usage") or {}).get("inputTokens")
                                        for made in readings.values() for one in made for call in one["calls"]),
            "per_100": {"seconds": round(sum(seconds) * 100 / count), "models": per_model, "usd_at_list_price": usd}}


def which(name, demo, runs):
    """The folder, the two readers and the readings of each document: the published run, or the demo's own models."""
    if demo:
        import demo_run
        return HERE / "runs" / f"{name}-demo", demo_run.READERS, runs or 1
    return HERE / "runs" / name, [f"claude-code:{run.FIRST}", f"claude-code:{run.SECOND}"], runs or 3


def main(args):
    parser = argparse.ArgumentParser()
    parser.add_argument("set", choices=("dev", "heldout"))
    parser.add_argument("--runs", type=int)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--todays-rule", action="store_true")
    given = parser.parse_args(args)
    saved, readers, given.runs = which(given.set, given.demo, given.runs)
    documents = json.loads((HERE / given.set / "key.json").read_text(encoding="utf-8"))["documents"]
    kinds, readings, records, files, pieces = run.types(), {}, [], {}, {}
    for d in documents:
        found = [saved / f"{d['id']}-{n}.json" for n in range(1, given.runs + 1)]
        found = [json.loads(path.read_text(encoding="utf-8")) for path in found if path.exists()]
        if not found:
            continue
        data = (HERE / given.set / d["file"]).read_bytes()
        files[d["id"]] = hashlib.sha256(data).hexdigest()
        records += [(d["id"], record) for record in found]
        pieces[d["id"]] = pages.prepare(data), found
    codes = refuse(records, files, readers)
    with date_rule.as_run(() if given.todays_rule else codes):
        for id, (prepared, found) in pieces.items():
            readings[id] = [{"document": reader.document(id, prepared, kinds, record["found"]),
                             "seconds": record["seconds"], "calls": record["found"]["calls"]} for record in found]
    late = saved / "timeouts.jsonl"
    discarded = [json.loads(line) for line in late.read_text(encoding="utf-8").splitlines()] if late.exists() else []
    with open(HERE.parent / "config" / "settings.toml", "rb") as handle:
        prices = tomllib.load(handle)["report"]["usd_per_million"]
    out = measure(documents, readings, kinds, prices, runs=given.runs, discarded=discarded)
    out["made_with_the_code_here"] = codes == {run.made_with()}
    if not given.todays_rule:
        (saved / "report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
