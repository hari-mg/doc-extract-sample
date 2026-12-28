"""One loan file from its checked documents (SPEC sections 3 and 5): the same fact compared across them, and the spot
checks picked. The result is the shape the downloads take, and nothing passed in is changed.
"""
import copy
import itertools

from .checks import compare_file, pick_spot_checks
from .queue import quoted

FORM, PAYSLIP, STATEMENT = "application_form", "payslip", "bank_statement"
# The form's figures that another document can dispute (crossfile.compare_file).
COMPARED = ("business_name", "owner_yearly_pay", "monthly_loan_payments")
# Why a file's values were never read. A file of an unknown kind is not one of the documents compared.
UNREAD = {"unreadable", "more_than_one"}


def _reading(document):
    """What a checked document read, in the shape the comparison takes. Its dates are already settled."""
    if document is None:
        return None
    return {"values": {column: {"value": cell["first"]} for column, cell in document["values"].items()},
            "rows": [{column: {"value": cell["first"]} for column, cell in row.items()} for row in document["rows"]]}


def _tables(document):
    """A checked document as it reads with its row questions answered each way, as it stands now first."""
    base = _reading(document)
    asked = [] if document is None else document.get("questions", [])
    for flips in itertools.product((False, True), repeat=len(asked)):
        answered = [question for question, flip in zip(asked, flips) if flip]
        gone = {question["at"] for question in answered if question["in_rows"]}
        rows = [row for n, row in enumerate(base["rows"] if base else []) if n not in gone]
        rows += [{column: {"value": value} for column, value in question["cells"].items()}
                 for question in answered if not question["in_rows"]]
        yield base and {**base, "rows": rows}


def _disagreements(form, payslip, statement):
    """{form column: what disagrees with it} over every answer a row question could get. "open" says the figure
    depends on those answers."""
    found = [compare_file(form, payslip, table) for table in _tables(statement)]
    out = {}
    for column in dict.fromkeys(column for one in found for column in one):
        got = [one.get(column) for one in found]
        out[column] = dict(next(value for value in got if value))
        if any(value != got[0] for value in got):
            out[column]["open"] = True
    return out


def assemble(name, documents, types, one_in=None, all_read=True):
    """A document that was not read was not compared, so none of the form's compared figures can be called Sure.
    all_read is False when a run stopped before one, and a document that could not be read, or
    a file holding more than one, says so itself."""
    documents = copy.deepcopy(documents)
    all_read = all_read and not any(UNREAD & set(question["reasons"])
                                    for document in documents for question in document.get("questions", []))
    # The first of each kind, one of a doubted type only if it is all there is. A second statement or payslip is
    # checked alone and not compared.
    by_type = {}
    for document in sorted(documents, key=lambda one: bool(one.get("type_doubt"))):
        by_type.setdefault(document["type"], document)
    form = by_type.get(FORM)
    if form is not None:
        other = _disagreements(_reading(form), _reading(by_type.get(PAYSLIP)), by_type.get(STATEMENT))
        for column, found in other.items():
            cell = form["values"][column]
            cell.update(state="Needs a check", reasons=[*cell["reasons"], "file_differs"], other=found)
        for column in () if all_read else COMPARED:
            cell = form["values"].get(column)
            if cell and cell["state"] == "Sure":
                cell.update(state="Needs a check", reasons=[*cell["reasons"], "file_not_read"])
    for n, document in enumerate(documents):
        if document["type"] is None:
            continue
        for key in pick_spot_checks(document, f"{name}/{n}/{document['name']}", one_in):
            cell = document["values"][key[1]] if key[0] == "values" else document["rows"][key[1]][key[2]]
            cell["spot"] = True
    for n, key in quoted(documents, types):  # a spot check must not be given away by another value's reason
        cell = documents[n]["values"].get(key[1]) if key[0] == "values" else documents[n]["rows"][key[1]].get(key[2])
        if cell:
            cell.pop("spot", None)
    return {"name": name, "documents": documents}
