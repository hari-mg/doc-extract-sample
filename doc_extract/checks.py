"""How a value becomes Sure, Needs a check or Blank (SPEC section 5). A model's confidence is never used."""
import random
import re
import tomllib
from pathlib import Path

from . import crossfile, rows as table_rows
from .dates import flat, numeric_dates, possible, settle, written_dates
from .doctype import load_type
from .reading import cells, clean, shape_of
from .sums import check_sums, table_sums_failing
from .values import MONEY, same, tidy

__all__ = ["load_type", "check_document", "compare_file", "pick_spot_checks"]

SURE, CHECK, BLANK = "Sure", "Needs a check", "Blank"
SETTINGS = Path(__file__).resolve().parents[1] / "config" / "settings.toml"


def _settings():
    with open(SETTINGS, "rb") as handle:
        return tomllib.load(handle)["checks"]


# What may stand before a figure and change it: a bracket or minus, with or without a currency.
# \ufffd stands for something printed that the file gives no letter for: it may be a minus or a digit.
_SIGN_BEFORE = re.compile(rf"(\(|-|\ufffd|\b[Mm]inus|\bMINUS)\s*{MONEY}?\s*$")
_DEBIT_AFTER = re.compile(r"-(?![a-z])|\s*(DR|Dr|dr|DB|OD)\b")
# 2.5 million is not 2.5.
_TIMES = re.compile(r"(?:[ -]?| \(| [A-Z]{3} )(?:hundred|thousand|million|billion|trillion|lakh|lac|crore|mill?|bil|mio|mn|bn|tn|mm|[kml])s?\b", re.I)
_CRORE = re.compile(r" ?Cr\b")  # after 250.00 it is a credit, after 2.5 or 12 it may be a crore
# Two groups of digits with a mark between them are taken for one figure (1'250.00), whatever the mark is, unless the
# marks read as a sentence or a table does: what closes the first, one mark, a space, what opens the second.
_MARK = r"[^\w\n]{0,6}"
_BETWEEN = re.compile(r"[%)\]$€£¥₹]{0,2} ?[:;|@=+×]? [(\[$€£¥₹]{0,2} ?")
_BESIDE = re.compile(r"[^\s$€£¥₹:=|\"'\u201c\u2018\[<]$")  # what may not touch the start of a figure
_MASK_BEFORE = re.compile(r"(?:(?<![A-Za-z])[Xx]{2,}|[*•]{2,}|\.\.\.)-?$")  # XXXX-4471, ****4471


def _whole(shape, text, found):
    """Whether words found in a page's text are all of what is printed there, not a piece of it."""
    before, after = text[:found.start()], text[found.end():]
    if re.match(r"\w| ?[.,]+\d|[.,]?\s*\ufffd", after) or before.rstrip().endswith("\ufffd"):
        return False
    if re.search(r"[\w.,*•/\ufffd-]$", before):
        if shape == "date":
            return bool(re.search(r"\d{4}-$", before))  # the second date of a range
        return shape == "text" and bool(_MASK_BEFORE.search(before))
    if shape != "date" and re.match(r"[-/][0-9A-Z]", after):  # a longer code, such as LM-20417-A
        return False
    if shape in ("amount", "number"):
        left, right = re.search(rf"\d({_MARK})$", before.rsplit("  ", 1)[-1]), re.match(rf"({_MARK})\d", after.split("  ", 1)[0])
        if any(near and near[1] and not _BETWEEN.fullmatch(near[1]) for near in (left, right)) or _TIMES.match(after) \
                or _CRORE.match(after) and not re.search(r"[.,]\d\d$", found[0]):
            return False
        if re.match(r"\d{3}(?!\d)", found[0]) and re.search(r"(?<![\d.,])\d{1,3},? $", before):  # 1 250.00
            return False
        if re.match(r", ?\d", after) or re.search(r"(?<![\d.])\d{1,3}$", found[0]) and re.match(r" \d{3}(?!\d)", after):  # 40 000
            return False
        return not (_BESIDE.search(before) or _SIGN_BEFORE.search(before) or _DEBIT_AFTER.match(after))
    return True


def _words_are_shown(shape, cell, source):
    """Found on the page: the words are visible there as written, and they say the value."""
    if not cell["words"]:
        return False
    # Two spaces where a new line or column starts, so that "1 250.00" is told from 1 above or beside 250.00.
    visible = "  ".join(flat(part) for part in re.split(r"\n| {2,}", source.get(cell["page"], {}).get("visible") or ""))
    words = re.escape(flat(cell["words"])).replace("\\ ", " {1,2}")
    if not any(_whole(shape, visible, found) for found in re.finditer(words, visible)):
        return False
    value = tidy(shape, cell["value"])
    if shape == "date":
        return value is not None and (value in written_dates(cell["words"]) or any(
            value in possible(parts) for parts in numeric_dates(cell["words"])))
    return tidy(shape, cell["words"]) == value


def check_document(kind, first, second=None, source=None, poor_pages=(), date_order=None):
    """Judge every value of one document.

    first and second are two readings of it; second is None when the second reader failed. source holds
    the words on each page of a PDF, None for a page that is a scan. poor_pages are the numbers of the pages
    that are too blurred, dark or tilted. date_order is the client's own setting, taken from the settings
    file when not given.
    """
    if date_order is None:
        date_order = _settings().get("date_order") or None
    first, second = clean(first, kind), clean(second, kind)
    if first is None:
        raise ValueError("the first reading is not a reading")
    rows_differ, matched, asked = False, None, []
    if second is not None and len(first["rows"]) != len(second["rows"]):
        found = table_rows.split(kind["rows"], first["rows"], second["rows"])
        if found is None:
            rows_differ = True
        else:  # from here on the two tables line up, row for row
            kept, matched, asked = found
            first, second = {**first, "rows": kept}, {**second, "rows": matched}
    shown = None if source is None else lambda cell: source.get(cell["page"], {}) is None or _words_are_shown("date", cell, source)
    if asked:  # the dates of a row in question are read like any other; with nothing beside them they are no clue
        first = {**first, "rows": [*first["rows"], *(question["row"] for question in asked)]}
        second = {**second, "rows": [*second["rows"], *({} for _ in asked)]}
    first, second, unclear, contradicted = settle(kind, first, second, date_order, shown)
    waiting = []
    if asked:
        length = len(first["rows"]) - len(asked)
        waiting = first["rows"][length:]
        first = {**first, "rows": first["rows"][:length]}
        second = {**second, "rows": second["rows"][:length]}

    def doubts(n):
        """{column: codes} for what is wrong with a row in question as read, apart from whether it is there at all."""
        out = {}
        for column, shape in kind["rows"].items():
            cell, key = waiting[n].get(column, BLANK), ("rows", len(first["rows"]) + n, column)
            if cell["value"] is None:
                continue
            found = [code for code, so in (("date_order", key in unclear), ("words_differ", key in contradicted),
                                           ("shape", tidy(shape, cell["value"]) is None)) if so]
            if poor_pages and (cell["page"] is None or cell["page"] in poor_pages):
                found.append("quality")
            if source is not None and source.get(cell["page"], {}) is not None and column not in kind.get("judged", ()) \
                    and not _words_are_shown(shape, cell, source):
                found.append("not_on_page")
            if found:
                out[column] = found
        return out
    one = dict(cells(kind, first))
    two = None if second is None else dict(cells(kind, second))
    if rows_differ:  # the rows cannot be matched up, so no row has a second reading
        two = {key: cell for key, cell in two.items() if key[0] == "values"}

    confirmed, sum_failed, for_first, for_second = check_sums(kind, one, two, len(first["rows"]), bool(asked))
    problems = {key: [] for key in one}
    # Figures of a table that does not add up without the row in question wait for its answer.
    held = set()
    if asked:
        extra = {question["at"] for question in asked if question["in_rows"]}
        without = [row for n, row in enumerate(first["rows"]) if n not in extra]
        places = [n for n in range(len(first["rows"])) if n not in extra]
        table = {"values": first["values"], "rows": without}
        for key in table_sums_failing(kind, dict(cells(kind, table)), len(without)):
            held.add(key if key[0] == "values" else ("rows", places[key[1]], key[2]))
        held.update(("rows", n, column) for n in extra for column in kind["rows"])  # a copy waits whole

    for key, cell in one.items():
        shape, value = shape_of(kind, key), cell["value"]
        reasons = problems[key]
        if key in sum_failed:
            reasons.append("sum")
        if key in held:
            reasons.append("row_open")
        if key in unclear:
            reasons.append("date_order")
        if key in contradicted:
            reasons.append("words_differ")
        other = None if two is None else two.get(key)
        if other is not None:
            # Two readers may guess an unclear date differently from the same digits. That is one doubt, not two.
            one_doubt = key in unclear and numeric_dates(cell["words"]) == numeric_dates(other["words"])
            if not same(shape, value, other["value"]):
                if not one_doubt:
                    reasons.append("second_differs")
            elif value is not None:
                confirmed.add(key)
        if value is None:
            continue
        if tidy(shape, value) is None:
            reasons.append("shape")
        if poor_pages and (cell["page"] is None or cell["page"] in poor_pages):
            reasons.append("quality")
        if source is not None and source.get(cell["page"], {}) is not None:
            if _words_are_shown(shape, cell, source):
                confirmed.add(key)
            elif key[-1] not in kind.get("judged", ()):
                reasons.append("not_on_page")

    for earlier, later in kind["date_pairs"]:
        keys = ("values", earlier), ("values", later)
        a, b = (tidy("date", one[key]["value"]) for key in keys)
        if a and b and b < a and not unclear.intersection(keys):
            for key in keys:
                if "shape" not in problems[key]:
                    problems[key].append("shape")

    def result(key):
        value, reasons = one[key]["value"], problems[key]
        if reasons:
            state = CHECK
        elif value is None:
            state = BLANK
        elif key in confirmed:
            state = SURE
        else:
            state, reasons = CHECK, ["unconfirmed"]
        other = None if two is None else two.get(key)
        offer = value
        # What Accept saves: the reading a sum supports, or else the first.
        if value is not None and key in for_second and key not in for_first:
            offer = other["value"]
        return {"state": state, "reasons": reasons, "first": value,
                "second": None if other is None else other["value"], "offer": offer}

    return {
        "values": {column: result(("values", column)) for column in kind["values"]},
        "rows": [{column: result(("rows", row, column)) for column in kind["rows"]}
                 for row in range(len(first["rows"]))],
        "flags": ["rows_differ"] if rows_differ else [],
        "questions": [{**{name: question[name] for name in ("reading", "twice", "at", "in_rows")},
                       "cells": {column: waiting[n].get(column, {}).get("value") for column in kind["rows"]},
                       "doubts": doubts(n)}
                      for n, question in enumerate(asked)],
    }


def compare_file(form, payslip, statement, tolerance=None):
    """See crossfile.compare_file. The tolerance comes from the settings file unless given."""
    if tolerance is None:
        tolerance = _settings()["file_tolerance"]
    names = {"values": {"business_name": "text", "account_holder": "text"}, "rows": {}}  # where a dash is a blank
    documents = [clean(document, names) or clean({}) for document in (form, payslip, statement)]
    return crossfile.compare_file(*documents, tolerance)


def pick_spot_checks(checked, seed, one_in=None):
    """Sure values to send to a person anyway, each with a 1 in `one_in` chance.

    Returns keys. The caller gives each document its own seed, such as its id: the same seed gives the
    same pick, so a saved example never changes, and documents of one shape are not all picked alike.
    """
    if one_in is None:
        one_in = _settings()["spot_check_one_in"]
    if not one_in:
        return []
    chance = random.Random(seed)
    every = [(("values", column), found) for column, found in checked["values"].items()]
    every += [(("rows", row, column), found)
              for row, cells_in_row in enumerate(checked["rows"]) for column, found in cells_in_row.items()]
    return [key for key, found in every if found["state"] == SURE and chance.random() < 1 / one_in]
