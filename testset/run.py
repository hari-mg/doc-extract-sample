"""Reads the accuracy set's documents with the real models and keeps what they said, as they said it. No reading is
written or changed by hand, and one already saved is not made again. Claude runs through Claude Code on the plan.

.venv/bin/python -B testset/run.py dev [--ids d001,d002] [--runs 1]     (three readings of each unless said)
.venv/bin/python -B testset/run.py heldout --release     (only for a release run: nothing is tuned to these)
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from doc_extract import adapters, checks, pages, reader  # noqa: E402
from doc_extract.model import ModelGone, QuotaExceeded  # noqa: E402

FIRST, SECOND = "claude-sonnet-5-6", "claude-haiku-5-5"
STOPS = ("QuotaExceeded", "ModelGone")  # trouble with the plan or the model's name: no result of the reader


def types():
    return {name: checks.load_type(HERE.parent / "config" / "types" / f"{name}.toml")
            for name in ("application_form", "bank_statement", "payslip", "invoice")}


def made_with():
    """A mark of the code and settings that decide what the models are asked. Readings with different marks are not
    counted together. The checks are left out: they run again over saved readings."""
    root = HERE.parent
    files = [root / "doc_extract" / f"{name}.py" for name in ("reader", "reading", "model", "adapters", "pages")]
    files += [root / "config" / "settings.toml", *sorted((root / "config" / "types").glob("*.toml"))]
    return hashlib.sha256(b"".join(path.read_bytes() for path in files)).hexdigest()


def run(folder, name, models=None, ids=None, runs=1, release=False, say=print, into=None):
    """The number of readings saved, to folder/runs/<into or name>/<id>-<n>.json."""
    if name == "heldout" and not release:
        raise SystemExit("the held-out set is read only for a release run: add --release")
    documents = json.loads((folder / name / "key.json").read_text(encoding="utf-8"))["documents"]
    unknown = set(ids or ()) - {d["id"] for d in documents}
    if unknown:
        raise SystemExit(f"no such document: {', '.join(sorted(unknown))}")
    first, second = models or (adapters.ClaudeCode(FIRST), adapters.ClaudeCode(SECOND))
    out, kinds, saved, code = folder / "runs" / (into or name), types(), 0, made_with()
    out.mkdir(parents=True, exist_ok=True)
    for document in (d for d in documents if not ids or d["id"] in ids):
        prepared = None
        for n in range(1, runs + 1):
            target = out / f"{document['id']}-{n}.json"
            if target.exists():
                continue
            data = (folder / name / document["file"]).read_bytes()
            prepared = prepared or pages.prepare(data)
            started = time.monotonic()
            try:
                found = reader.read_document(prepared, kinds, first, second, reader.model_settings())
            except (ModelGone, QuotaExceeded) as error:
                say(f"stopped at {document['id']}: {type(error).__name__}")
                return saved
            seconds = round(time.monotonic() - started, 1)
            trouble = sorted({call["error"] for call in found["calls"] if call["error"] in STOPS})
            if trouble:
                say(f"stopped at {document['id']}: {', '.join(trouble)}")
                return saved
            last = {call["reader"]: call["error"] for call in found["calls"]}  # how each reader's last call ended
            if "Timeout" in last.values():  # a slow or broken line: no result of the reader either
                say(f"not saved: {document['id']} run {n} (no answer in time); run again for it")
                with open(out / "timeouts.jsonl", "a", encoding="utf-8") as log:  # the report counts these
                    log.write(json.dumps({"id": document["id"], "run": n, "seconds": seconds}) + "\n")
                continue
            record = {"id": document["id"], "run": n, "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "readers": [first.id, second.id], "seconds": seconds,
                      "made_with": {"code": code, "file": hashlib.sha256(data).hexdigest()}, "found": found}
            part = target.with_suffix(".part")
            part.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            part.replace(target)
            saved += 1
            used = [call["usage"] or {} for call in found["calls"]]
            say(f"{document['id']} run {n}: {found['type']} {found['problem'] or ''} {seconds} s, {len(used)} calls, "
                f"{sum(u.get('inputTokens') or 0 for u in used)} in, {sum(u.get('outputTokens') or 0 for u in used)} out")
    return saved


def main(args):
    parser = argparse.ArgumentParser()
    parser.add_argument("set", choices=("dev", "heldout"))
    parser.add_argument("--ids", type=lambda text: text.split(","))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--release", action="store_true")
    given = parser.parse_args(args)
    print(run(HERE, given.set, ids=given.ids, runs=given.runs, release=given.release), "readings saved")


if __name__ == "__main__":
    main(sys.argv[1:])
