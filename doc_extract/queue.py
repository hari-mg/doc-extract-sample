"""The review queue of one checked loan file (SPEC section 3): the values a person is asked about, doubtful ones first
and then the spot checks, with what is shown, what Accept saves and why it is asked.

A key is ("values", column) or ("rows", row, column), given here as a list.
"""
import re

from .doctype import parse_sum
from .export import label_of
from .sums import _sums, table_sums_failing
from .values import tidy

LONG = 16  # past this a differing text is read word by word (DESIGN.md)
_SUM = re.compile(r"(\w+) = (\w+) ([+\-*]) (\w+)")


def shown(shape, value):
    """A value as a person writes it. What cannot be read as its shape stays as it is."""
    if value is None:
        return None
    found = tidy(shape, value)
    if found is None or shape == "text":
        return value
    if shape == "date":
        return f"{found.day} {found:%b %Y}"
    if shape == "amount":  # with the cents only where the value has them, as the page most likely shows it
        return f"{found:,.{2 if '.' in value else 0}f}"
    return value


def _money(number, like):
    """An amount worked out here, written like another one of the same entry."""
    out = f"{number:,.2f}"
    return out[:-3] if out.endswith(".00") and like is not None and "." not in like else out


def _cell(document, key):
    return document["values"].get(key[1]) if key[0] == "values" else document["rows"][key[1]].get(key[2])


def _shape(kind, key):
    return kind["values"][key[1]] if key[0] == "values" else kind["rows"][key[2]]


def _number(document, key):
    cell = _cell(document, key)
    return None if cell is None or cell["first"] is None else tidy("amount", cell["first"])


def _sum(document, kind, key, words):
    """What the other figures of its sum make this one, as a sentence, or None."""
    column = key[-1]
    for rule in kind["sums"]:
        match = _SUM.fullmatch(rule.get("values" if key[0] == "values" else "each_row", ""))
        if not match or match[1] != column:
            continue
        one, two = (_number(document, key[:-1] + [name]) for name in (match[2], match[4]))
        if one is None or two is None:
            return None
        total = one - two if match[3] == "-" else one + two if match[3] == "+" else one * two
        between = {"-": "less", "+": "plus", "*": "times"}[match[3]]
        names = [label_of(kind, name) for name in (match[2], match[4])]
        return f"{names[0]} {between} {names[1][0].lower()}{names[1][1:]} is {total:,.2f}."
    return None


def _balances(document, key):
    """For a blank amount on a statement: what the balance was before and after its row."""
    if key[0] != "rows" or key[2] != "amount" or "balance" not in document["rows"][key[1]]:
        return None
    before = _number(document, ["values", "opening_balance"] if key[1] == 0 else ["rows", key[1] - 1, "balance"])
    after = _number(document, ["rows", key[1], "balance"])
    if before is None or after is None:
        return None
    return f"The balance is {before:,.2f} before this row and {after:,.2f} after it."


def _table(document, kind, rows):
    """The table with these rows, in the shape the sums take."""
    reading = {("values", column): {"value": cell["first"]} for column, cell in document["values"].items()}
    for n, row in enumerate(rows):
        reading.update({("rows", n, column): {"value": row.get(column)} for column in kind["rows"]})
    return reading


def _row_sum(document, kind, question):
    """What the sum over the table says with the row in question and without it, as sentences, or None."""
    rows = [{column: cell["first"] for column, cell in row.items()} for row in document["rows"]]
    without = [row for n, row in enumerate(rows) if not (question["in_rows"] and n == question["at"])]
    with_it = rows if question["in_rows"] else [*rows[:question["at"]], question["cells"], *rows[question["at"]:]]
    for rule in kind["sums"]:
        what, match = parse_sum(rule)
        if what == "table":
            total = tidy("amount", document["values"][match[1]]["first"])
            sums = [[tidy("amount", row.get(match[2])) for row in table] for table in (without, with_it)]
            if total is None or any(None in figures for figures in sums):
                return None
            less, more = (sum(figures) for figures in sums)
            page = f"The page's {label_of(kind, match[1]).lower()} is {total:,.2f}."
            if question["twice"] and less == total != more:
                return f"The {question['reading']} reading has this row twice, which brings the lines to {more:,.2f}. {page}"
            if more == total != less:
                return f"Without this row the lines come to {less:,.2f}. {page} With it, they match."
            if less == total != more:
                return f"Without this row the lines come to {less:,.2f}. {page} With it, they do not."
            return f"The lines come to {less:,.2f} without this row and {more:,.2f} with it. {page}"
    broken = [bool(table_sums_failing(kind, _table(document, kind, table), len(table))) for table in (without, with_it)]
    if broken == [True, False]:
        return "With this row the balances follow from each other. Without it they do not."
    return None


def _row_entry(n, document, kind, at, question, words):
    """A row one reading found, or read twice: is it on the page?"""
    cells = [[label_of(kind, column), shown(shape, question["cells"][column]) or "Blank"] for column, shape in kind["rows"].items()]
    several = len(document["questions"]) > 1
    # With more than one row in question, what the sum says would be out of date once one is answered.
    said = None if several else _row_sum(document, kind, question)
    lead = None if said and "has this row twice" in said else words["reasons"][question["reasons"][0]]
    why = [lead, said, words["row_recheck"]]
    label = f"{question['label']}: {cells[0][1]}" if several else question["label"]
    return {"doc": n, "key": ["ask", at], "kind": "row", "label": label, "a": question["first"], "b": question["second"],
            "other": None, "accept": None, "shows": None, "why": " ".join(filter(None, why)), "cells": cells,
            "values": question["cells"], "doubts": question.get("doubts", {}), **{name: question[name] for name in ("reading", "twice", "at", "in_rows")}}


def _covered(document, kind):
    """Every figure a sum over the whole table covers."""
    covered = []
    for what, keys, _, _ in _sums(kind, len(document["rows"])):
        if what not in ("each_row", "values"):
            covered += [key for key in keys if key not in covered]
    return covered


def _added(n, kind, at, question, words):
    """The figures of the row in question, ready to be asked about if it is put in and they cannot be settled."""
    out = []
    several = len(question["siblings"]) > 1
    of, of_shape = next(iter(kind["rows"].items()))  # the row's first figure, which also names its question
    of = shown(of_shape, question["cells"][of]) or "Blank"
    for column, shape in kind["rows"].items():
        value = shown(shape, question["cells"][column])
        name = f"{label_of(kind, column)}, added row"
        if several:  # or two rows put in would give their figures the same names
            name = f"{name}: {of}"
        out.append({"doc": n, "key": ["ask", at, column], "kind": "blank" if value is None else "one", "label": name,
                    "a": value, "b": value, "other": None, "accept": question["cells"][column], "shows": value,
                    "why": words["reasons"]["blank"] if value is None else "", "doubts": question.get("doubts", {}).get(column, [])})
    return out


def _follow(n, document, kind, words):
    """The figures that may join the queue: those of a sum over the whole table, and every blank that waits for a row's
    answer. Which of them do join depends on that answer, so the screen decides it, and needs each one ready."""
    out = []
    waiting = [["values", column] for column, cell in document["values"].items() if _waits(cell)]
    waiting += [["rows", n_row, column] for n_row, cells in enumerate(document["rows"]) for column, cell in cells.items() if _waits(cell)]
    covered = [list(key) for key in _covered(document, kind)]
    for key in covered + [key for key in waiting if key not in covered]:
        cell, shape = _cell(document, key), _shape(kind, key)
        first = shown(shape, cell["first"])
        out.append({"doc": n, "key": key, "kind": "blank" if first is None else "one", "label": _label(document, kind, key),
                    "a": first, "b": first, "other": None, "accept": cell["offer"] if "offer" in cell else cell["first"],
                    "shows": shown(shape, cell.get("offer", cell["first"])), "why": ""})
        if first is None:
            out[-1]["why"] = " ".join(filter(None, [words["reasons"]["blank"], _balances(document, key)]))
    return out


def _waits(cell):
    """Blank, and held back until a row is answered."""
    return cell["first"] is None and cell["reasons"] == ["row_open"]


def quoted(documents, types):
    """The values some reason puts on screen, as (document, key): none of them may be a spot check, which keeps its
    value back until the person has typed theirs."""
    out = []
    for n, document in enumerate(documents):
        if document["type"] is None:
            continue
        kind = types[document["type"]]
        keys = [["values", column] for column in document["values"]] + [
            ["rows", row, column] for row, cells in enumerate(document["rows"]) for column in cells]
        if document.get("questions"):  # a row's question shows a row and its table's sum
            out += [(n, key) for key in keys if key[0] == "rows"] + [(n, list(key)) for key in _covered(document, kind) if key[0] == "values"]
        for key in keys:
            cell = _cell(document, key)
            if cell["state"] == "Sure":
                continue
            if "file_differs" in cell["reasons"]:
                other = _other(document, documents, types, key)
                if other:
                    out.append((other["doc"], other["key"]))
            if cell["state"] == "Blank":
                if _balances(document, key):
                    out.append((n, ["rows", key[1], "balance"]))
                    out.append((n, ["values", "opening_balance"] if key[1] == 0 else ["rows", key[1] - 1, "balance"]))
            elif set(cell["reasons"]) & {"second_differs", "sum"}:
                for rule in kind["sums"]:
                    match = _SUM.fullmatch(rule.get("values" if key[0] == "values" else "each_row", ""))
                    if match and match[1] == key[-1]:
                        out += [(n, key[:-1] + [name]) for name in (match[2], match[4])]
    return out


def _label(document, kind, key):
    name = label_of(kind, key[-1])
    if key[0] == "values":
        return name
    date = document["rows"][key[1]].get("date") if key[2] != "date" else None  # or the name would answer it
    found = date and date["first"] and tidy("date", date["first"])
    return f"{name}, {found.day} {found:%b}" if found else f"{name}, line {key[1] + 1}"


def _other(document, documents, types, key):
    """Where the other document of a disagreement shows its figure."""
    wanted = _cell(document, key)["other"]["with"]
    column = {"business_name": "account_holder", "owner_yearly_pay": "gross_pay", "monthly_loan_payments": "amount"}[key[1]]
    for n, other in sorted(enumerate(documents), key=lambda one: bool(one[1].get("type_doubt"))):  # as compared
        if other["type"] != wanted:
            continue
        if column != "amount":
            return {"doc": n, "key": ["values", column], "name": types[wanted]["name"]}
        for row, cells in enumerate(other["rows"]):
            if re.search(r"\bloans?\b", (cells.get("description") or {}).get("first") or "", re.IGNORECASE):
                return {"doc": n, "key": ["rows", row, column], "name": types[wanted]["name"]}
    return None


def _entry(n, documents, types, key, words):
    document = documents[n]
    kind, cell = types[document["type"]], _cell(document, key)
    shape = _shape(kind, key)
    first, second = shown(shape, cell["first"]), shown(shape, cell["second"])
    if shape == "text" and key[-1] in kind.get("judged", ()):
        first, second = (text.capitalize() if text in ("yes", "no") else text for text in (first, second))
    out = {"doc": n, "key": key, "label": _label(document, kind, key), "a": first, "b": second, "other": None,
           "accept": cell["offer"], "shows": shown(shape, cell["offer"])}
    reasons = cell["reasons"]
    agreed = None if second is None else first  # with no second reading, one is shown as one, never as two that agree
    if cell["state"] == "Sure":  # a spot check: our value is kept back until the person has typed theirs
        return {**out, "kind": "random", "b": None, "why": words["spot_judged" if key[-1] in kind.get("judged", ()) else "spot"]}
    said = [words["reasons"][code] for code in reasons]
    if cell["state"] == "Blank":
        said = [words["reasons"]["blank_one" if "blank_one" in reasons else "blank"], _balances(document, key)]
        return {**out, "kind": "blank", "why": " ".join(filter(None, said))}
    if "file_differs" in reasons:
        found = cell["other"]["found"]
        if shape == "amount":
            found = _money(tidy("amount", found), first)
        other = _other(document, documents, types, key)
        source = types[cell["other"]["with"]]["name"].lower()
        says = f"{'comes to' if shape == 'amount' else 'says'} {found}"
        monthly = other and key[-1] == "owner_yearly_pay" and _cell(documents[other["doc"]], other["key"])["first"]
        if monthly:
            says = f"shows {shown('amount', monthly)} a month, which is {found} a year"
        why = f"The form says {first}. The {source} {says}."
        if cell["other"].get("open"):
            why = words["file_open"].format(first=first, source=source, says=says)
        if "type_doubt" in reasons:
            why = f"{why} {words['reasons']['type_doubt']}"
        if other is None:  # no row to show beside the form
            return {**out, "kind": "one", "b": agreed, "why": why}
        return {**out, "kind": "cross", "b": found, "other": other, "why": why}
    if "second_differs" in reasons:
        if (cell["first"] is None) != (cell["second"] is None):
            said[reasons.index("second_differs")] = words["only_first" if cell["second"] is None else "only_second"]
    if set(reasons) & {"second_differs", "sum"}:
        said.append(_sum(document, kind, key, words))
    why = " ".join(filter(None, said))
    if "second_differs" not in reasons:
        return {**out, "kind": "one", "b": agreed, "why": why}
    long = first is not None and second is not None and max(len(first), len(second)) > LONG
    return {**out, "kind": "long" if long else "two", "why": why}


def items(loan, types, words):
    """The queue of a checked loan file (loanfile.assemble)."""
    documents, doubts, spots = loan["documents"], [], []
    for n, document in enumerate(documents):
        if document["type"] is None:
            for question in document["questions"]:
                unknown = question["reasons"] == ["type_unknown"]
                why = words["type_why"] if unknown else " ".join(words["reasons"][code] for code in question["reasons"])
                doubts.append({"doc": n, "key": None, "kind": "type" if unknown else "aside", "label": question["label"],
                               "a": None, "b": None, "accept": None, "shows": None, "other": None, "why": why})
            continue
        kind = types[document["type"]]
        asked = [_row_entry(n, document, kind, at, question, words) for at, question in enumerate(document.get("questions", []))]
        if asked:
            asked[0]["follow"] = _follow(n, document, kind, words) + [
                entry for at, question in enumerate(document["questions"])
                for entry in _added(n, kind, at, {**question, "siblings": document["questions"]}, words)]
        doubts += asked
        keys = [["values", column] for column in document["values"]] + [
            ["rows", row, column] for row, cells in enumerate(document["rows"]) for column in cells]
        for key in keys:
            cell = _cell(document, key)
            if cell["reasons"] == ["row_open"]:
                continue  # it waits for the row's answer
            if cell["state"] != "Sure":
                doubts.append(_entry(n, documents, types, key, words))
            elif cell.get("spot"):
                spots.append(_entry(n, documents, types, key, words))
    return doubts + spots
