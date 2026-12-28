"""Table rows that only one reading found, or that one reading has twice (SPEC section 5).

Such a row can be singled out only when one reading is the other with rows added. Then every row of the shorter reading
is matched, in order, to a row of the longer one, and what is left over is asked about. Otherwise nothing is matched.
"""
from .values import same

MOST = 3  # more extra rows than this and it is the table that differs, not a row


def _alike(shapes, one, two):
    """How many columns two rows agree on."""
    found = [(shape, one.get(column, {}).get("value"), two.get(column, {}).get("value")) for column, shape in shapes.items()]
    return sum(a is not None and b is not None and same(shape, a, b) for shape, a, b in found)


def _identical(shapes, one, two):
    values = [(shape, one.get(column, {}).get("value"), two.get(column, {}).get("value")) for column, shape in shapes.items()]
    return all(a == b if a is None or b is None else same(shape, a, b) for shape, a, b in values)


def _match(shapes, longer, shorter):
    """{row of longer: row of shorter} holding every row of shorter in order, or None. Rows match when they agree on
    half their columns or more. Of two equal choices the earlier row is matched, so the later copy is the extra one."""
    need = (len(shapes) + 1) // 2
    rows, cols = len(shorter) + 1, len(longer) + 1
    best = [[0 if i == 0 else None] * cols for i in range(rows)]
    for i in range(1, rows):
        for j in range(1, cols):
            skip = best[i][j - 1]
            alike = _alike(shapes, longer[j - 1], shorter[i - 1])
            take = None if best[i - 1][j - 1] is None or alike < need else best[i - 1][j - 1] + alike
            best[i][j] = take if skip is None else skip if take is None else max(skip, take)
    if best[-1][-1] is None:
        return None
    pairs, i, j = {}, rows - 1, cols - 1
    while i:
        if j > 1 and best[i][j - 1] == best[i][j]:
            j -= 1
            continue
        pairs[j - 1] = i - 1
        i, j = i - 1, j - 1
    return pairs


def split(shapes, first, second):
    """(kept, matched, asked) for two readings of a table with different numbers of rows, or None.

    kept is the table as it stands: the first reading's rows, without one only it found. matched is the second reading's
    row for each of them, or None. asked lists {"reading": who found the extra row, "twice": it is a copy of a row that
    reading also has elsewhere, "at": its place in kept, "in_rows": it is in kept, "row": the row as read}.
    """
    if len(first) == len(second) or abs(len(first) - len(second)) > MOST:
        return None
    who, longer, shorter = ("first", first, second) if len(first) > len(second) else ("second", second, first)
    pairs = _match(shapes, longer, shorter)
    if pairs is None:
        return None
    twice = {j: any(_identical(shapes, longer[j], longer[other]) for other in pairs) for j in range(len(longer)) if j not in pairs}
    kept, matched, asked = [], [], []
    if who == "first":
        for j, row in enumerate(first):
            if j not in pairs:
                asked.append({"reading": who, "twice": twice[j], "at": len(kept), "in_rows": twice[j], "row": row})
                if not twice[j]:
                    continue
                # a copy of a matched row stands against the same row of the other reading
                kept.append(row)
                matched.append(next(second[pairs[other]] for other in pairs if _identical(shapes, row, first[other])))
            else:
                kept.append(row)
                matched.append(second[pairs[j]])
    else:
        of_first = {i: j for j, i in pairs.items()}
        for j, row in enumerate(second):
            if j not in pairs:
                at = 1 + max((pairs[other] for other in pairs if other < j), default=-1)
                asked.append({"reading": who, "twice": twice[j], "at": at, "in_rows": False, "row": row})
        kept, matched = list(first), [second[of_first[i]] for i in range(len(first))]
    return kept, matched, asked
