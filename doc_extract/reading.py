"""The shape of a reading, shared by the checks.

A reading is {"values": {column: cell}, "rows": [{column: cell}]}.
A cell is {"value": text or None, "words": the exact words on the page, "page": number}.
A key names one cell: ("values", column) or ("rows", row, column).
"""
import re

# What is printed where there is no value. "None" and "nil" are left alone, and so is a dash for a figure: they may say zero.
_PLACEHOLDER = re.compile(r"(?i:n\s*/\s*a|n\.\s?a\.?|not applicable|_+)|NA")
_LATER = re.compile(r"tb[ac]|to be (?:advised|agreed|confirmed)", re.IGNORECASE)  # in a text column this can be a name
_DASHES = re.compile(r"[-\u2010-\u2015\u2212./\u2026\s]+")
BLANK = {"value": None, "words": None, "page": None}


def clean(reading, kind=None):
    """A reader's answer in the agreed shape, whatever came back. Nothing is filled in: a part that is
    missing stays missing, so the checks can see that it is. With the document type, a dash in a text or date column is a blank."""
    if not isinstance(reading, dict):
        return None
    rows = reading.get("rows")
    rows = [_row(found, kind and kind["rows"]) for found in rows] if isinstance(rows, list) else []
    return {"values": _row(reading.get("values"), kind and kind["values"]),
            "rows": [row for row in rows if any(cell["value"] is not None for cell in row.values())]}


def _row(found, shapes):
    return {column: _cell(cell, (shapes or {}).get(column)) for column, cell in found.items()} if isinstance(found, dict) else {}


def _cell(found, shape):
    if not isinstance(found, dict):
        found = {"value": found}
    value, words = (None if found.get(part) is None else str(found[part]) for part in ("value", "words"))
    if value is not None and (not value.strip() or _PLACEHOLDER.fullmatch(value.strip())
                              or shape != "text" and _LATER.fullmatch(value.strip())
                              or shape in ("text", "date") and _DASHES.fullmatch(value)):
        value = None
    page = found.get("page")
    if isinstance(page, float) and page.is_integer():
        page = int(page)
    page = str(page)
    return {"value": value, "words": words, "page": int(page) if page.isdecimal() and len(page) < 7 else None}


def cells(kind, reading):
    """Every cell the document type asks for. A column the reader left out is a blank."""
    for column in kind["values"]:
        yield ("values", column), reading["values"].get(column, BLANK)
    for row, found in enumerate(reading["rows"]):
        for column in kind["rows"]:
            yield ("rows", row, column), found.get(column, BLANK)


def shape_of(kind, key):
    return kind["values"][key[1]] if key[0] == "values" else kind["rows"][key[2]]
