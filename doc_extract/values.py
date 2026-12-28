"""Tidying a value, so that two ways of writing the same thing compare equal."""
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

SHAPES = ("text", "amount", "number", "date")

_NUMBER = re.compile(r"-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")
# What may stand between a sign and its figure: a currency, as a mark, a mark with letters before it, or letters.
MONEY = r"(?:[A-Z][A-Za-z]{0,2}\.?\s?[$€£¥₹]|US\$|[A-Z]{2,3}|[$€£¥₹]|Rs\.?|[Kk]r\.?)"
# Dates with a month name, or year first. Dates written as numbers only are in dates.py.
_DATE_FORMATS = ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y")


def squash(text):
    return " ".join(str(text).split())


def tidy(shape, value):
    """The comparable form of a value, or None when it is blank or not a value of that shape."""
    if value is None:
        return None
    text = squash(value)
    if shape == "text":
        return text or None
    if shape == "date":
        for pattern in _DATE_FORMATS:
            try:
                return datetime.strptime(text, pattern).date()
            except ValueError:
                pass
        return None
    if shape == "amount":
        text = re.sub(r"^(-?)\$", r"\1", text)
    # More than 12 digits is not a figure from these documents, and two of them overflow a line sum.
    if not _NUMBER.fullmatch(text) or sum(c.isdigit() for c in text) > 12:
        return None
    return Decimal(text.replace(",", ""))


def same(shape, first, second):
    """Whether two readings of one value agree. Two blanks agree; a blank and a value do not."""
    if first is None or second is None:
        return first is None and second is None
    a, b = tidy(shape, first), tidy(shape, second)
    if a is None or b is None:
        return squash(first) == squash(second)
    return a == b


def cents(amount):
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)
