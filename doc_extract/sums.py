"""Adds up (SPEC section 5): which values a document's own sums confirm, and which a failed sum flags."""
from .doctype import parse_sum
from .values import cents, tidy


def _values(reading, keys, kind):
    """The numbers at these keys, or None if any is blank or unreadable: then the sum does not apply."""
    if reading is None or any(key not in reading for key in keys):
        return None
    out = []
    for key in keys:
        shape = kind["values"][key[1]] if key[0] == "values" else kind["rows"][key[2]]
        out.append(tidy(shape, reading[key]["value"]))
    return None if None in out else out


def _sums(kind, rows):
    """Every single sum in a document with this many rows: (what, keys, holds, row)."""
    # Lines before the table total, so a broken line is known when the total is judged.
    ordered = sorted(kind["sums"], key=lambda rule: parse_sum(rule)[0] != "each_row")
    for rule in ordered:
        what, match = parse_sum(rule)
        if what == "each_row":
            total, a, b = match.groups()
            for row in range(rows):
                keys = [("rows", row, a), ("rows", row, b), ("rows", row, total)]
                yield what, keys, lambda v: cents(v[0] * v[1]) == v[2], row
        elif what == "table":  # with no lines the total must be nothing
            keys = [("rows", row, match[2]) for row in range(rows)] + [("values", match[1])]
            yield what, keys, lambda v: sum(v[:-1]) == v[-1], None
        elif what == "values":
            total, a, op, b = match.groups()
            keys = [("values", a), ("values", b), ("values", total)]
            sign = 1 if op == "+" else -1
            yield what, keys, lambda v, sign=sign: v[0] + sign * v[1] == v[2], None
        elif what == "running":
            balance, amount = match.groups()
            for row in range(rows):
                before = ("values", rule["start"]) if row == 0 else ("rows", row - 1, balance)
                keys = [before, ("rows", row, amount), ("rows", row, balance)]
                yield what, keys, lambda v: v[0] + v[1] == v[2], row
            # With no rows, the statement must close where it opened.
            last = ("rows", rows - 1, balance) if rows else ("values", rule["start"])
            yield "closing", [last, ("values", rule["end"])], lambda v: v[0] == v[1], None


def _lines_explain(kind, reading, keys, broken):
    """Whether putting each broken line's own product in place of its total makes the table sum work."""
    if not broken:
        return False
    numbers = _values(reading, keys, kind)
    for position, key in enumerate(keys[:-1]):
        if key[1] in broken:
            numbers[position] = broken[key[1]]
    return sum(numbers[:-1]) == numbers[-1]


def table_sums_failing(kind, reading, rows):
    """The figures that the sums over a whole table flag in this one reading of it, lines' own sums aside."""
    return check_sums(kind, reading, None, rows, table_only=True)[1]


def check_sums(kind, first, second, rows, row_open=False, table_only=False):
    """Run the sums on the first reading.

    Returns (confirmed, failed, for_first, for_second): keys a working sum confirms, keys a failed sum
    flags, and keys where a sum backs one reading against the other. With row_open a row is still in question, so no
    sum over the whole table flags anything yet (table_sums_failing says what waits for the answer). With table_only
    nothing but those sums flags anything.
    """
    confirmed, failed, for_first, for_second = set(), set(), set(), set()
    broken = {}  # row -> what its line total should be
    for what, keys, holds, row in _sums(kind, rows):
        numbers = None if table_only and what == "values" else _values(first, keys, kind)
        if numbers is None:
            continue
        others = _values(second, keys, kind)
        differing = [] if others is None else [k for k, x, y in zip(keys, numbers, others) if x != y]
        if holds(numbers):
            confirmed.update(keys)
            if others is not None and not holds(others):
                for_first.update(differing)
            continue
        if what == "each_row":
            broken[row] = cents(numbers[0] * numbers[1])
            if table_only:
                continue
        elif row_open and what != "values":
            if others is not None and holds(others):  # what Accept saves is still the reading the sum supports
                for_second.update(differing)
            continue
        if others is not None and holds(others):
            # The other reading makes the sum work, so only the values that differ are in doubt.
            failed.update(differing)
            for_second.update(differing)
        elif what == "table" and _lines_explain(kind, first, keys, broken):
            continue  # the broken lines are already flagged
        elif what == "running" and row > 0:
            # This row, and the balance before it only if no sum has confirmed that one.
            failed.update(keys[1:] if keys[0] in confirmed else keys)
        else:
            failed.update(keys)
    return confirmed, failed, for_first, for_second
