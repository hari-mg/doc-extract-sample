"""A page of Try a hard page (SPEC section 7). The server takes a page's number and the settings and nothing else
(section 10): no file, no picture. It makes the spoiled page from our own, and says what a reading of it flags in the
shape the screen already draws.
"""
import io
import json
import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import loanfile, locate, pages, queue, reader, spoil
from .doctype import load_type
from .export import label_of

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
NONE = {"blur": 0, "tilt": 0, "smudge": "", "change": "", "to": ""}
AMOUNT = re.compile(r"[0-9]{1,3}(,?[0-9]{3})*(\.[0-9]{2})?")


class Refused(ValueError):
    """The request is not a page number and settings we offer."""


@lru_cache(maxsize=1)
def types():
    return {p.stem: load_type(p) for p in sorted((ROOT / "config" / "types").glob("*.toml"))}


@lru_cache(maxsize=1)
def words():
    return json.loads((ROOT / "config" / "words.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def our_pages():
    return {page["id"]: page for page in json.loads((EXAMPLES / "hard.json").read_text(encoding="utf-8"))}


@lru_cache(maxsize=8)
def places(page):
    """Where each value of a page is printed, from the PDF's own text."""
    truth = our_pages()[page]
    printed = pages.prepare((EXAMPLES / "files" / "hard" / f"{page}.pdf").read_bytes())
    said = {"values": {column: {"words": value, "page": 1} for column, value in truth["values"].items()},
            "rows": [{column: {"words": value, "page": 1} for column, value in row.items()} for row in truth["rows"]]}
    keys = [("values", column) for column in truth["values"]]
    keys += [("rows", n, column) for n, row in enumerate(truth["rows"]) for column in row]
    return locate.locate(printed, types()[truth["type"]], said, keys)


def choice(request):
    if not isinstance(request, dict) or not set(request) <= {"page", *NONE}:
        raise Refused("only a page and its settings are taken")
    out = {**NONE, **request}
    page = out.get("page")
    if not isinstance(page, str) or page not in our_pages():
        raise Refused("no such page")
    truth = our_pages()[page]
    for name, least, most in (("blur", 0, len(spoil.BLUR) - 1), ("tilt", -spoil.MOST_TILT, spoil.MOST_TILT)):
        if type(out[name]) is not int or not least <= out[name] <= most:
            raise Refused(f"no such {name}")
    for name in ("smudge", "change"):
        offered = [f"values.{column}" for column in truth[name]]
        if not isinstance(out[name], str) or out[name] and out[name] not in offered:
            raise Refused(f"that number cannot be {name}d on this page")
    to = out["to"]
    if not isinstance(to, str) or bool(to) != bool(out["change"]) or to and (len(to) > 12 or not AMOUNT.fullmatch(to)):
        raise Refused("a changed amount is digits, commas and a point")
    number = lambda text: Decimal(text.replace(",", ""))
    if to and number(to) == number(truth["values"][out["change"].split(".", 1)[1]]):
        raise Refused("that is the amount already printed")  # nothing would be wrong, so nothing would be caught
    return out


def picture(asked):
    """The page as it is to be read: the amount changed, a number smudged, turned, then blurred."""
    page, column = asked["page"], lambda name: asked[name].split(".", 1)[1]
    with Image.open(EXAMPLES / "files" / "hard" / f"{page}.jpg") as clean:
        image = clean.convert("RGB")
    if asked["change"]:
        image = spoil.change(image, spoil.glyphs()[page][column("change")], asked["to"])
    if asked["smudge"]:
        box = list(places(page)[("values", column("smudge"))]["box"])
        if asked["smudge"] == asked["change"]:  # a longer amount starts further left than the printed one
            at = spoil.glyphs()[page][column("change")]
            box[0] = min(box[0], (at["right"] - spoil.width(at, asked["to"])) / image.width)
        image = spoil.smudge(image, box)
    out = io.BytesIO()
    spoil.blur(spoil.tilt(image, asked["tilt"]), asked["blur"]).save(out, "JPEG", quality=88)
    return out.getvalue()


def flags(page, picture, found, prepared=None):
    """What a reading of this picture flags, for a page read on its own: no spot check, nothing compared across a file."""
    truth = our_pages()[page]
    kind, boxes = types()[truth["type"]], places(page)
    document = reader.document(kind["name"], prepared or pages.prepare(picture), types(), found)
    asked = queue.items(loanfile.assemble(page, [document], types(), 0), types(), words())

    box = lambda key: [round(v, 5) for v in boxes[key]["box"]] if key in boxes else None
    name = lambda key: ".".join(map(str, key))
    said = words()  # nothing is answered on this screen, so no reason may say it will be checked again
    promises = (said["row_recheck"], said["reasons"]["row_open"])

    def why(text):
        for promise in promises:
            text = text.replace(promise, "")
        return " ".join(text.split())

    flagged = [{"key": name(e["key"]) if e["key"] else None, "label": e["label"], "kind": e["kind"], "a": e["a"], "b": e["b"],
                "why": why(e["why"]), "box": box(tuple(e["key"])) if e["key"] else None} for e in asked]
    doubted = {tuple(e["key"]) for e in asked if e["key"]}
    written = lambda column, value: value.capitalize() if column in kind.get("judged", ()) and value in ("yes", "no") else value
    sure = [[label_of(kind, column), written(column, queue.shown(kind["values"][column], cell["offer"]))]
            for column, cell in document["values"].items() if ("values", column) not in doubted]
    rows_sure = sum(("rows", n, column) not in doubted for n, row in enumerate(document["rows"]) for column in row)
    # A question about a row only one reader found is one more thing to check, beside the values and the cells.
    cells = {("values", column) for column in document["values"]} | {
        ("rows", n, column) for n, row in enumerate(document["rows"]) for column in row}
    total = len(cells | doubted) + sum(not e["key"] for e in asked)
    return {"total": total, "flagged": flagged, "sure": sure, "rows_sure": rows_sure}


def answer(page, picture, found, prepared=None, readers=None):
    named = {"readers": readers} if readers else {}
    if found["problem"]:
        return {"problem": found["problem"], **named}
    return {**flags(page, picture, found, prepared), "second_failed": bool(found["second_failed"]), "instructions": found["instructions"], **named}
