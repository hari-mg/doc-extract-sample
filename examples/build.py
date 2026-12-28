"""Builds what the demo's pages load for the three example loan files, from the recorded readings: the same checks a
live reading goes through, a picture of each page, and a strip of the page for every value a person is asked about.
Nothing here calls a model, and the same readings give the same bytes.

.venv/bin/python -B examples/build.py   (after a reading, or a change to the checks, the queue or the strips)
"""
import io
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

from doc_extract import hard, loanfile, locate, pages, queue, reader, spoil, strips  # noqa: E402
from doc_extract.doctype import load_type  # noqa: E402
from doc_extract.export import label_of  # noqa: E402

WEB = ROOT / "web"


SAVED_BLUR = 2  # the setting of the saved reading under Try a hard page: Medium


def hard_pages():
    return json.loads((HERE / "hard.json").read_text(encoding="utf-8"))


SAVED_SMUDGE = {"h-inv": "total", "h-pay": "net_pay", "h-st": "opening_balance", "h-form": "owner_yearly_pay"}


def spoiled(truth):
    """The page of the saved reading, as the server makes it: one number smudged, then the blur. Also where that
    number is printed."""
    asked = hard.choice({"page": truth["id"], "blur": SAVED_BLUR, "smudge": f"values.{SAVED_SMUDGE[truth['id']]}"})
    return hard.picture(asked), hard.places(truth["id"])


def types():
    return {p.stem: load_type(p) for p in sorted((ROOT / "config" / "types").glob("*.toml"))}


def words():
    return json.loads((ROOT / "config" / "words.json").read_text(encoding="utf-8"))


def files():
    return json.loads((HERE / "files.json").read_text(encoding="utf-8"))


def recorded(file):
    return json.loads((HERE / "readings" / f"{file['id']}.json").read_text(encoding="utf-8"))


def prepare(file):
    return [pages.prepare((HERE / "files" / file["id"] / d["name"]).read_bytes()) for d in file["documents"]]


def composed(file, record, prepared):
    """The loan file as checked, its queue, and for each document a person must name, what it becomes then."""
    kinds, said = types(), words()
    documents = [reader.document(d["name"], pictures, kinds, d["found"]) for d, pictures in zip(record["documents"], prepared)]
    loan = loanfile.assemble(file["name"], documents, kinds)
    asked = queue.items(loan, kinds, said)
    for entry in asked:
        if entry["kind"] != "type":
            continue
        n, entry["as"] = entry["doc"], {}
        for name, found in record["documents"][entry["doc"]].get("as", {}).items():
            named = reader.document(file["documents"][n]["name"], prepared[n], kinds, found)
            other = loanfile.assemble(file["name"], [*documents[:n], named, *documents[n + 1:]], kinds)
            entry["as"][name] = {"document": other["documents"][n],
                                 "queue": [e for e in queue.items(other, kinds, said) if e["doc"] == n]}
    return loan, asked


def _readings(record, n, entry_as=None, who="first"):
    """A reader's reading of document n. The first reader's has the words that say where a value is printed."""
    document = record["documents"][n]
    return (document["as"][entry_as] if entry_as else document["found"])[who]


def _entries(asked):
    """Every entry with the type its document is read as when a person had to name it, else None."""
    for entry in asked:
        yield None, entry
        for later in entry.get("follow", []):
            yield None, later
        for name, choice in entry.get("as", {}).items():
            for inner in choice["queue"]:
                yield name, inner
                for later in inner.get("follow", []):
                    yield name, later


def _first_column(document, row):
    return next(iter(document["rows"][row]))


def wanted(loan, asked):
    """{(document number, type named or None): keys} of everything whose place on the page is needed."""
    out = {}
    for named, entry in _entries(asked):
        if not entry["key"] or (entry["key"][0] == "ask" and len(entry["key"]) == 3):
            continue  # a figure of a row put in is shown on the row's own picture
        for place in [entry, *([entry["other"]] if entry["other"] else [])]:
            keys = out.setdefault((place["doc"], named), [])
            key = tuple(place["key"])
            if key[0] in ("rows", "ask"):  # the first row too: the names of the columns stand just above it
                document = loan["documents"][place["doc"]]
                if named:
                    document = next(e for e in asked if e["doc"] == place["doc"])["as"][named]["document"]
                head = [("rows", 0, _first_column(document, 0))] if document["rows"] else []
                for more in (*head, key):
                    if more not in keys:
                        keys.append(more)
            elif key not in keys:
                keys.append(key)
    return out


def _kept(count, questions):
    """For each row of a document's table, its number in the first reading, which may have rows the table lacks."""
    gone = set()
    for question in questions:
        if question.get("reading") == "first" and not question["in_rows"]:
            gone.add(question["at"] + len(gone))
    return [i for i in range(count) if i not in gone]


def _printed_once(document):
    """{number of a row read twice: number of the row it repeats}: both are the one printed line."""
    out, first = {}, lambda row: {column: cell["first"] for column, cell in row.items()}
    for question in document["questions"]:
        if question.get("twice") and question["in_rows"]:
            copy = question["at"]
            out[copy] = next(n for n, row in enumerate(document["rows"]) if n != copy and first(row) == first(document["rows"][copy]))
    return out


def _row_boxes(kind, entry, named, record, prepared):
    """Where the row in question is printed: around the cells of the reading that has it, the later copy if twice."""
    reading = _readings(record, entry["doc"], named, entry["reading"])
    value = lambda row, column: row.get(column, {}).get("value")
    found = [n for n, row in enumerate(reading["rows"]) if all(value(row, column) == entry["values"][column] for column in kind["rows"])]
    if not found:
        return None
    keys = [("rows", found[0], column) for column in kind["rows"]]  # a row read twice is printed once
    cells = list(locate.locate(prepared[entry["doc"]], kind, reading, keys).values())
    if not cells and entry["reading"] == "first":  # a scan: what a model pointed at is kept by the first reading's numbers
        pointed = record["documents"][entry["doc"]]["places"]
        cells = [pointed[name] for name in (".".join(map(str, key)) for key in keys) if name in pointed]
    if not cells or len({cell["page"] for cell in cells}) != 1:
        return None
    boxes = [cell["box"] for cell in cells]
    return {"page": cells[0]["page"], "box": [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                               max(b[2] for b in boxes), max(b[3] for b in boxes)]}


def places(loan, asked, record, prepared):
    """{(document, type named, key): {"page", "box"}}: the PDF's own text first, then what a model pointed at."""
    kinds, out = types(), {}
    for (n, named), keys in wanted(loan, asked).items():
        name = named or loan["documents"][n]["type"]
        document = loan["documents"][n]
        if named:
            document = next(e for e in asked if e["doc"] == n and e["kind"] == "type")["as"][named]["document"]
        reading, pointed = _readings(record, n, named), record["documents"][n]["places"]
        table = _kept(len(reading["rows"]), document["questions"])
        if len(table) < len(reading["rows"]):  # keys count the table's rows, so the reading must too
            pointed = {f"rows.{new}.{name.split('.', 2)[2]}": where for new, old in enumerate(table)
                       for name, where in pointed.items() if name.startswith(f"rows.{old}.")} | {
                name: where for name, where in pointed.items() if not name.startswith("rows.")}
            reading = {**reading, "rows": [reading["rows"][i] for i in table]}
        found = locate.locate(prepared[n], kinds[name], reading, [k for k in keys if k[0] != "ask"])
        printed = _printed_once(document)
        for key in keys:
            if key[0] == "rows" and key[1] in printed and key not in found:
                found[key] = found.get(("rows", printed[key[1]], key[2]))
            if key[0] == "ask":
                entry = next(e for as_, e in _entries(asked) if as_ == named and e["doc"] == n and tuple(e["key"] or ()) == key)
                place = _row_boxes(kinds[name], entry, named, record, prepared)
            else:
                place = found.get(key) or pointed.get(".".join(map(str, key)))
            if place:
                out[(n, named, key)] = {"page": place["page"], "box": place["box"]}
    return out


def _write(out, path, data):
    (out / path).parent.mkdir(parents=True, exist_ok=True)
    (out / path).write_bytes(data)


def _size(picture):
    return Image.open(io.BytesIO(picture)).size


def _strips(out, file, prepared, placed, named, place, stem):
    """The strips of one value, for a wide window and for a phone, written out."""
    key = tuple(place["key"])
    found = placed.get((place["doc"], named, key))
    if not found:
        return
    page = next(p for p in prepared[place["doc"]]["pages"] if p["number"] == found["page"])
    head = None
    if key[0] in ("rows", "ask"):
        tops = [p["box"][1] for (n, as_, other), p in placed.items()
                if n == place["doc"] and as_ == named and other[:2] == ("rows", 0) and p["page"] == found["page"]]
        head = strips.head_above(page["picture"], min(tops)) if tops else None
    place["mark"] = {"page": found["page"], "box": [round(v, 5) for v in found["box"]]}
    for width, narrow in (("strips", False), ("narrow", True)):
        place[width] = []
        for i, strip in enumerate(strips.cut(page["picture"], found["box"], head, narrow)):
            path = f"{file['id']}/{stem}-{width[0]}{i}.png"
            _write(out, path, strip["picture"])
            place[width].append({"src": path, "width": strip["width"], "height": strip["height"], "box": strip["box"]})


def build_file(out, file, record=None):
    record, prepared = record or recorded(file), prepare(file)
    loan, asked = composed(file, record, prepared)
    placed = places(loan, asked, record, prepared)
    for named, entry in _entries(asked):
        if not entry["key"]:
            continue
        stem = "-".join([f"s{entry['doc']}", *map(str, entry["key"]), *([named] if named else [])])
        _strips(out, file, prepared, placed, named, entry, stem)
        if entry["other"]:
            _strips(out, file, prepared, placed, named, entry["other"], f"{stem}-other")
    for n, (document, pictures) in enumerate(zip(loan["documents"], prepared)):
        document["pages"] = []
        for page, read_words in zip(pictures["pages"], record["documents"][n]["words"], strict=True):
            path, small = f"{file['id']}/p{n}-{page['number']}.jpg", io.BytesIO()
            Image.open(io.BytesIO(page["picture"])).convert("RGB").save(small, "JPEG", quality=84)
            _write(out, path, small.getvalue())
            document["pages"].append({"src": path, "width": page["width"], "height": page["height"], "scan": not page["digital"],
                                      "text": pages.rows_of(page) if page["digital"] else read_words})
    return {"id": file["id"], "name": file["name"], "read_at": record["read_at"], "readers": record["readers"],
            "documents": loan["documents"], "queue": asked}


def _hard_page(out, truth, found):
    """One page to spoil: its clean picture, where its numbers are printed, and what a saved reading of it said."""
    kind, folder = types()[truth["type"]], HERE / "files" / "hard"
    picture = (folder / f"{truth['id']}.jpg").read_bytes()
    with Image.open(io.BytesIO(picture)) as image:
        width, height = image.size
    _write(out, f"hard/{truth['id']}.jpg", picture)
    read, _ = spoiled(truth)  # the picture the readers were given, so that the checks see the same scan
    boxes = hard.places(truth["id"])
    box = lambda key: [round(v, 5) for v in boxes[key]["box"]] if key in boxes else None
    spoilable = lambda what: [{"key": f"values.{column}", "label": label_of(kind, column), "printed": truth["values"][column],
                               "box": box(("values", column))} for column in truth[what]]
    return {"id": truth["id"], "name": kind["name"], "picture": f"hard/{truth['id']}.jpg", "width": width, "height": height,
            "smudge": spoilable("smudge"), "change": spoilable("change"),
            "reading": {"smudged": f"values.{SAVED_SMUDGE[truth['id']]}", **hard.flags(truth["id"], read, found)}}


def build_hard(out):
    record = json.loads((HERE / "readings" / "hard.json").read_text(encoding="utf-8"))
    return {"blur": list(spoil.BLUR), "saved_blur": record["blur"], "read_at": record["read_at"], "readers": record["readers"],
            "pages": [_hard_page(out, truth, record["pages"][truth["id"]]) for truth in hard_pages()]}


def report():
    """The held-out run's figures as it saved them (testset/report.py, testset/figures.py), with the notes written
    beside them by hand. Read, never counted again: they belong to the code that made the run. "demo" is the same test
    run by the two models the live demo reads with."""
    folder, beside = ROOT / "testset" / "runs" / "heldout", ROOT / "testset" / "runs" / "heldout-demo"
    read = lambda name, where=folder: json.loads((where / name).read_text(encoding="utf-8"))
    demo = {"run": read("report.json", beside), "no_second_reader": read("figures.json", beside)["no_second_reader"],
            **read("notes.json", beside)}
    return {"run": read("report.json"), **read("figures.json"), "notes": read("notes.json"), "demo": demo}


def build(out):
    """Writes the pictures under out and returns the data that lists them."""
    shape = lambda kind: {name: kind[name] for name in ("name", "values", "rows", "labels", "sums")}
    data = {"words": words(), "types": {name: shape(kind) for name, kind in types().items()},
            "settings_example": (ROOT / "config" / "types" / "payslip.toml").read_text(encoding="utf-8"),
            "files": [build_file(out, file) for file in files()], "hard": build_hard(out), "report": report()}
    return json.loads(json.dumps(data))


def main():
    out = WEB / "data"
    shutil.rmtree(out, ignore_errors=True)
    data = build(out)
    _write(out, "files.json", (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    print(sum(1 for _ in out.rglob("*.*")), "files,", sum(p.stat().st_size for p in out.rglob("*.*")) // 1024, "KB")


if __name__ == "__main__":
    main()
