"""A document type: one settings file with its columns, their shapes and the sums that apply."""
import json
import re
import tomllib
from pathlib import Path

from .values import SHAPES

_WORDS = Path(__file__).resolve().parents[1] / "config" / "words.json"
_RULES = {
    "each_row": re.compile(r"(\w+) = (\w+) \* (\w+)"),
    "table": re.compile(r"(\w+) = sum\((\w+)\)"),
    "values": re.compile(r"(\w+) = (\w+) ([+-]) (\w+)"),
    "running": re.compile(r"(\w+) = previous \+ (\w+)"),
}


def parse_sum(rule):
    """(what, match) for one [[sums]] entry. Raises ValueError when it is not a known rule."""
    for what, pattern in _RULES.items():
        if what in rule:
            match = pattern.fullmatch(rule[what])
            if match:
                return what, match
    raise ValueError(f"not a sum this code knows: {rule}")


def _need(columns, names, rule):
    missing = [name for name in names if name not in columns]
    if missing:
        raise ValueError(f"{rule} names {missing[0]!r}, which the type does not have")


def load_type(path):
    with open(path, "rb") as handle:
        kind = tomllib.load(handle)
    values = kind.get("values", {})
    rows = kind.setdefault("rows", {})
    sums = kind.setdefault("sums", [])
    pairs = kind.setdefault("date_pairs", [])
    hints = kind.setdefault("hints", {})  # a few words for the reader about a column
    judged = kind.setdefault("judged", [])  # columns read off the page, such as whether it is signed, not printed on it
    if not isinstance(kind.get("name"), str) or not kind["name"].strip():
        raise ValueError(f"{path}: a type needs a name")
    if not values:
        raise ValueError(f"{path}: a type needs a [values] table")
    for column, shape in [*values.items(), *rows.items()]:
        if shape not in SHAPES:
            raise ValueError(f"{path}: {column} has shape {shape!r}, not one of {', '.join(SHAPES)}")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", column):
            raise ValueError(f"{path}: {column!r} is not a column name: small letters, digits and _, a letter first")
    labels = kind.setdefault("labels", {})
    ours = json.loads(_WORDS.read_text(encoding="utf-8"))["columns"]  # the headings every download has
    fixed = [ours["file"], ours["document"], ours["waiting"]]
    for part, taken in ((values, fixed), (rows, [*fixed, ours["row"]])):
        named = [labels.get(column, column.replace("_", " ").capitalize()) for column in part] + taken
        if len(set(named)) != len(named) or not all(isinstance(label, str) and label.strip() for label in named):
            raise ValueError(f"{path}: two columns share a heading, or one is empty; every download already has {taken}")
    _need({**values, **rows}, labels, "labels")
    _need({**values, **rows}, hints, "hints")
    _need({**values, **rows}, judged, "judged")
    if not all(isinstance(hint, str) and hint.strip() for hint in hints.values()):
        raise ValueError(f"{path}: a hint is not words")
    for pair in pairs:
        _need([c for c, shape in values.items() if shape == "date"], pair, f"date_pairs {pair}")
    for rule in sums:
        what, match = parse_sum(rule)
        if what == "each_row":
            _need(rows, match.groups(), rule)
        elif what == "table":
            _need(values, [match[1]], rule)
            _need(rows, [match[2]], rule)
        elif what == "values":
            _need(values, [match[1], match[2], match[4]], rule)
        else:
            _need(rows, [match[1], match[2]], rule)
            _need(values, [rule.get("start"), rule.get("end")], rule)
    return kind
