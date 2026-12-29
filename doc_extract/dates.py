"""Dates in a document's words (SPEC section 5). A date is trusted only when the code can read them.

A date written as numbers only, such as 03/04/2026, can be two dates. The order is settled by, in turn: a
clear date in the same document, then the order the client has set. Once it is settled, the date is worked
out from the words on the page, not from a reader's guess.
"""
import copy
import re
import unicodedata
from datetime import date

from .reading import cells, shape_of
from .values import squash, tidy

DAY_FIRST, MONTH_FIRST = "day first", "month first"
ORDERS = (DAY_FIRST, MONTH_FIRST)

DASHES = str.maketrans(dict.fromkeys("\u00ad\u02d7\u2010\u2011\u2012\u2013\u2014\u2015\u2043\u2212", "-"))
_NUMERIC = re.compile(r"(?<!\d)(?<!\d[/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?!\d|[/.-]\d)")
_MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
          r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])\.?")
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_FLAGS = re.IGNORECASE | re.ASCII
_DAY_MONTH = re.compile(
    rf"(?<![\d/.]){_DAY}[ ./-]*(?:of )?{_MONTH}(?:[ ,./-]*(\d{{4}})|[ ./-]?(\d\d))(?!\d)", _FLAGS)
_MONTH_DAY = re.compile(rf"(?<![a-z]){_MONTH}[ ./-]*{_DAY}[ ,./-]+(\d{{4}})(?!\d)", _FLAGS)
_YEAR_FIRST = re.compile(r"(?<!\d)(?<!\d[/.-])(\d{4})([-/.])(\d{1,2})\2(\d{1,2})(?!\d|[/.-]\d)")
_A_DATE_LEFT_OVER = re.compile(rf"\d|(?<![a-z]){_MONTH}", _FLAGS)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def flat(text):
    """Text with wide and odd forms of a character, runs of space and long dashes evened out."""
    return squash(unicodedata.normalize("NFKC", text or "")).translate(DASHES)


def _plain(words):
    """The words flattened, with spaces around a separator and a year's apostrophe evened out."""
    text = flat(words)
    text = re.sub(r"(?<!\d)(\d{4}) - (\d{1,2}) - (\d{1,2})(?!\d)", r"\1-\2-\3", text)
    text = re.sub(r"(?<=\d)(?: \. |\s*/\s*(?=['’]?\d))", lambda m: m[0].strip(), text)
    text = re.sub(r"(?<=\d)(?<!\d{4}) - (?=['’]?\d)", "-", text)
    return re.sub(r"(?<=[/. -])['’](?=\d\d(?!\d))", "", text)


def numeric_dates(words):
    """The dates written as numbers in some words, each as (first, second, year)."""
    found = []
    for first, _, second, year in _NUMERIC.findall(_plain(words)):
        found.append((int(first), int(second), int(year) + (2000 if len(year) == 2 else 0)))
    return found


def _date(year, month, day):
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def written_dates(words):
    """The dates that can only be read one way: with a month name, or year first. None for 30 February."""
    text = _plain(words)
    number = lambda name: _MONTHS.index(name[:3].lower()) + 1
    return ([_date(year or f"20{short}", number(month), day)
             for day, month, year, short in _DAY_MONTH.findall(text)]
            + [_date(year, number(month), day) for month, day, year in _MONTH_DAY.findall(text)]
            + [_date(year, month, day) for year, _, month, day in _YEAR_FIRST.findall(text)])


def _one_date(words):
    """Whether the words are one date and nothing else that could be part of another, as in "1 - 31 Oct"."""
    text = _plain(words)
    found = [m.span() for pattern in (_NUMERIC, _DAY_MONTH, _MONTH_DAY, _YEAR_FIRST) for m in pattern.finditer(text)]
    if len(found) != 1:
        return False
    start, end = found[0]
    return not _A_DATE_LEFT_OVER.search(f"{text[:start]} {text[end:]}")


def read_as(parts, order):
    first, second, year = parts
    day, month = (first, second) if order == DAY_FIRST else (second, first)
    return _date(year, month, day)


def possible(parts):
    """The dates these numbers can stand for: none, one, or two when the order matters."""
    return {read_as(parts, order) for order in ORDERS} - {None}


def _stands(cell):
    """{order: date} for a cell whose words are one date and whose value is a way of reading them."""
    numbers, written = numeric_dates(cell["words"]), written_dates(cell["words"])
    if cell["value"] is None or not _one_date(cell["words"]):
        return {}
    value, as_printed = tidy("date", cell["value"]), squash(cell["value"]) == squash(cell["words"])
    if written:
        day = written[0]
        return dict.fromkeys(ORDERS, day) if day and (value == day or as_printed) else {}
    if value not in possible(numbers[0]) and numeric_dates(cell["value"]) != numbers:
        return {}
    return {order: read_as(numbers[0], order) for order in ORDERS if read_as(numbers[0], order)}


def _clue(key, first, second, shown):
    """What a cell can say about the order, only if it stands up: the page shows it (digital) and the
    other reader, when there is one, read the same there."""
    stands = _stands(first[key])
    if stands and shown is not None and not shown(first[key]):
        return {}
    if second is not None and (key not in second or _stands(second[key]) != stands):
        return {}
    return stands


def _clues(kind, first, second, shown):
    """The orders that the document's own dates point to."""
    clues = set()
    for key in first:
        if shape_of(kind, key) == "date":
            stands = _clue(key, first, second, shown)
            if len(stands) == 1:
                clues.update(stands)
    for earlier, later in kind["date_pairs"]:
        a, b = (_clue(("values", name), first, second, shown) for name in (earlier, later))
        fits = [order for order in ORDERS if order in a and order in b and a[order] <= b[order]]
        if len(fits) == 1:
            clues.add(fits[0])
    return clues


def winning(clues, pointed, client_order):
    """The order the unclear dates are read in, or None. clues are the orders the document's own dates vouch for.
    pointed are the orders any of its dates only fits: one that fits the other order alone stops an order winning,
    even when it is not sure enough to be a clue."""
    if not clues:
        return client_order
    return next(iter(clues)) if len(clues) == 1 and pointed <= clues else None


def settle(kind, first, second=None, client_order=None, shown=None):
    """Work out the dates of one document.

    shown, for a digital PDF, says whether a cell's words are on the page. Returns (first, second,
    unclear, contradicted): copies of the readings with settled dates written YYYY-MM-DD, the keys of the
    dates that cannot be settled, and the keys whose value cannot be matched to its own words.
    """
    if client_order not in (None, *ORDERS):
        raise ValueError(f"date order {client_order!r} is not {DAY_FIRST!r} or {MONTH_FIRST!r}")
    first, second = copy.deepcopy(first), copy.deepcopy(second)
    a = dict(cells(kind, first))
    b = None if second is None else dict(cells(kind, second))
    if second is not None and len(first["rows"]) != len(second["rows"]):
        b = {key: cell for key, cell in b.items() if key[0] == "values"}

    clues = _clues(kind, a, b, shown)
    pointed = {order for reading in (a, b) if reading for key, cell in reading.items() if shape_of(kind, key) == "date"
               for stands in [_stands(cell)] if len(stands) == 1 for order in stands}
    order = winning(clues, pointed, client_order)

    unclear, contradicted = set(), set()
    for reading in (first, second):
        if reading is None:
            continue
        for key, cell in cells(kind, reading):
            if shape_of(kind, key) != "date" or cell["value"] is None:
                continue
            if reading is second and cell["words"] is None:
                continue  # only the first reading's words have to justify it; this one is compared as it is
            numbers, written = numeric_dates(cell["words"]), written_dates(cell["words"])
            if len(numbers) + len(written) > 1 and any(len(possible(parts)) > 1 for parts in numbers):
                unclear.add(key)
                continue
            stands = _stands(cell)
            if not stands:
                if (written == [None]) or (numbers and not possible(numbers[0])):
                    cell["value"] = cell["words"]  # not a real date, such as 30/02: the shape check flags it
                elif tidy("date", cell["value"]) is not None:
                    contradicted.add(key)  # the words say another date, or cannot be read
                continue
            options = set(stands.values())
            if len(options) == 1:
                cell["value"] = options.pop().isoformat()
            elif order:
                cell["value"] = stands[order].isoformat()
            else:
                unclear.add(key)
    return first, second, unclear, contradicted
