"""The downloads: Excel, CSV and JSON of one loan file (SPEC section 3, item 8).

web/export.js is the same exporter for the browser. The two give the same bytes; tests/test_export.py
checks it, so a change here needs the same change there. What a file looks like is in that test's first lines.
No package is used: an .xlsx file is a zip of small XML parts (research/2026-12-23-excel.md).
"""
import json as _json
import re
import zlib
from datetime import date
from pathlib import Path

from .dates import possible
from .values import tidy

WORDS = Path(__file__).resolve().parents[1] / "config" / "words.json"
LIMIT = 32767  # characters in one Excel cell, counted as UTF-16
CUT = " [cut, full text in the JSON file]"
_SPACE = "\t\n \x85\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"  # the same list in both languages
_REFUSED = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")  # XML does not allow these
_ASKS = ("Needs a check", "Blank")


# ---- one value: what it is now, and what may be shown of it

def _clean(text):
    if text is None:
        return ""
    text = str(text).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")  # half a character is dropped
    return _REFUSED.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def _squash(text):
    return re.sub(f"[{_SPACE}]+", " ", text).strip(" ")


def _plain(shape, text):
    """(kind, text): a number and a date in one fixed form, anything else as it was written."""
    text = _clean(text)
    found = tidy(shape, text) if shape != "text" and text.isascii() else None
    if found is None and shape == "date" and text.isascii():
        found = _only_date(_squash(text))
    if found is None:
        return "text", text
    if isinstance(found, date):
        return "date", found.isoformat()
    return "number", re.sub(r"^(-?)0+(?=\d)", r"\1", re.sub(r"[$,\s]", "", text))


def _only_date(text):
    """A date in numbers that can be only one date, such as 13/11/2026. 3/4/2026 can be two, so it stays as typed."""
    found = re.fullmatch(r"([0-9]{1,2})([/.-])([0-9]{1,2})\2([0-9]{4})", text)
    dates = possible((int(found[1]), int(found[3]), int(found[4]))) if found else ()
    return next(iter(dates)) if len(dates) == 1 else None


def _same(shape, one, two):
    def key(text):
        kind, text = _plain(shape, text)
        if kind != "number":
            return kind, _squash(text)
        text = re.sub(r"\.?0+$", "", text) if "." in text else text
        return kind, "0" if text == "-0" else text
    return key(one) == key(two)


_ROW_ADDED = (["row_missing"], ["row_twice"])  # why a cell of a row a person put into the table was asked about


def _settle(cell, shape):
    """One value as it stands: {"value", "state", "reasons", "waits", "listed", "note"}.

    waits: nobody has settled it. listed: it belongs in Exceptions.
    """
    state = cell["state"]
    reasons = list(cell["reasons"]) or (["blank"] if state == "Blank" else [])
    if state not in ("Sure", *_ASKS):
        raise ValueError(f"state {state!r} is not known")
    first, answer = cell.get("first"), cell.get("answer")
    if answer is None:
        if cell.get("spot"):
            return {"value": None, "state": "Spot check", "reasons": [], "waits": True, "listed": False}
        waits = state in _ASKS
        return {"value": None if waits else first, "state": state, "reasons": reasons, "waits": waits, "listed": waits}
    action, value = answer.get("action"), answer.get("value")
    empty = not _squash(_clean(value))
    if action not in ("accept", "correct", "none", "cant") or empty != (action in ("none", "cant")):
        raise ValueError(f"answer {action!r} with the value {value!r} makes no sense")
    value = None if empty else value
    if state == "Sure" and value is not None and _same(shape, value, first):
        return {"value": first, "state": "Sure", "reasons": reasons, "waits": False, "listed": False}
    reasons = reasons or ["spot_check" if cell.get("spot") else "changed"]
    listed = not (action == "accept" and reasons in _ROW_ADDED)  # the row's own question is listed, once
    return {"value": value, "state": action, "reasons": reasons, "waits": False, "listed": listed}


# ---- the whole file, once, for all three formats

def _read(file, types, words):
    """Every document with its settled values, and the list of exceptions."""
    documents, exceptions = [], []
    for document in file["documents"]:
        name = document["type"]
        kind = types[name] if name is not None else {"name": words["unknown"], "values": {}, "rows": {}}
        waiting, asks = [], set()

        def found(cells, shapes, row):
            if set(cells) != set(shapes):
                raise ValueError(f"{document['name']}: the values are not the columns of its type")
            out = {}
            for column, shape in shapes.items():
                got = out[column] = {**_settle(cells[column], shape), "shape": shape}
                got["word"] = words["states"].get(got["state"]) or words["answers"][got["state"]]
                label = label_of(kind, column)
                if got["waits"]:
                    got["note"] = " ".join([words["notes"][got["state"]], *_why(got["reasons"], words)])
                    if row is None:
                        waiting.append(f"{label}: {got['word'].lower()}")
                if got["listed"]:
                    exceptions.append(_exception(document, kind, row, column, label, cells[column], got))
            return out

        def _exception(document, kind, row, column, label, cell, got):
            return {"document": document["name"], "type": kind["name"], "row": row, "column": column, "label": label,
                    "first": cell.get("first"), "second": cell.get("second"), "other": _other(cell, file, types, words),
                    "reasons": got["reasons"], "answer": None if got["waits"] else got["word"],
                    "value": got["value"], "shape": got["shape"], **_who(cell.get("answer"))}

        values = found(document.get("values", {}), kind["values"], None)
        rows = [found(cells, kind["rows"], n) for n, cells in enumerate(document.get("rows", []), 1)]
        hide = _has_open_spot(document)
        for code in document.get("flags", []):
            exceptions.append({"document": document["name"], "type": kind["name"], "row": None, "column": None,
                               "label": words["table"] if code == "rows_differ" else words["labels"]["document"], "first": None, "second": None, "other": None, "reasons": [code],
                               "answer": words["see_rows"] if code == "rows_differ" else "", "value": None, "shape": "text", "by": None, "at": None})
        for asked in document.get("questions", []):
            answer, row = asked.get("answer"), asked.get("row")
            if not answer and "row_missing" in asked["reasons"]:
                row = None  # it is not in the table yet, so its number is another row's

            def text(value):  # a row's text repeats its values, so it waits for the spot checks
                return words["hidden"] if hide and value is not None else value
            exceptions.append({"document": document["name"], "type": kind["name"], "row": row, "column": None,
                               "label": asked["label"], "first": text(asked.get("first")), "second": text(asked.get("second")),
                               "other": None, "reasons": list(asked["reasons"]), "answer": answer["says"] if answer else None,
                               "value": text(answer.get("value")) if answer else None, "shape": "text", **_who(answer)})
            if not answer:
                at = "" if row is None else f", {words['columns']['row'].lower()} {row}"
                if row is not None:
                    asks.add(row)
                waiting.append(f"{asked['label']}{at}: {words['states']['Needs a check'].lower()}")
        in_rows = sum(cell["waits"] for row in rows for cell in row.values())
        if in_rows:
            waiting.append(f"{in_rows} {words['in_rows']}")
        documents.append({"name": document["name"], "type": name, "kind": kind, "values": values, "rows": rows,
                          "asks": sorted(asks), "waiting": "; ".join(waiting)})
    return documents, exceptions


def label_of(kind, column):
    label = kind.get("labels", {}).get(column)
    return label or column.replace("_", " ").capitalize()


def _why(reasons, words):
    return [words["reasons"].get(code, code) for code in reasons]


def _who(answer):
    return {"by": answer.get("by") if answer else None, "at": answer.get("at") if answer else None}


def _has_open_spot(document):
    return any(cell.get("spot") and cell.get("answer") is None
               for part in (document.get("values", {}), *document.get("rows", [])) for cell in part.values())


def _other(cell, file, types, words):
    """What another document says, unless that could give away one of its spot checks."""
    other = cell.get("other")
    if other is None:
        return None
    hidden = any(_has_open_spot(d) for d in file["documents"] if d["type"] == other["with"])
    return f"{types[other['with']]['name']}: {words['hidden'] if hidden else _clean(other['found'])}"


# ---- tables, shared by Excel and CSV

def _text(value):
    return None if value is None or value == "" else {"text": value}


def _cell(got):
    if got["value"] is None:
        return {"note": got["note"]} if got["waits"] else None
    kind, text = _plain(got["shape"], got["value"])
    if kind == "text":
        return _text(text)
    return {kind: text, "money": True} if got["shape"] == "amount" else {kind: text}


def _time(at):
    found = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}:[0-9]{2}):[0-9]{2}(?:\.[0-9]+)?Z", _clean(at))
    return f"{found[1]} {found[2]} UTC" if found else at


def _sheets(file, types, words):
    documents, exceptions = _read(file, types, words)
    say = words["columns"]
    values, rows, states, seen = [], [], [], []
    for document in documents:
        if document["type"] not in seen:
            seen.append(document["type"])
    for name in seen:
        mine = [d for d in documents if d["type"] == name]
        kind, key = mine[0]["kind"], name or "unknown-document"
        head = [label_of(kind, column) for column in kind["values"]]
        values.append({"key": f"values-{key}", "title": kind["name"],
                       "head": [say["file"], say["document"], *head, say["waiting"]],
                       "rows": [[_text(file["name"]), _text(d["name"]), *map(_cell, d["values"].values()), _text(d["waiting"])]
                                for d in mine]})
        lines = [[_text(file["name"]), _text(d["name"]), {"number": str(n)}, *map(_cell, row.values()),
                  _text("; ".join([f"{words['this_row']}: {words['states']['Needs a check'].lower()}"] * (n in d["asks"])
                                  + [f"{label_of(kind, column)}: {got['word'].lower()}" for column, got in row.items()
                                     if got["waits"]]))]
                 for d in mine for n, row in enumerate(d["rows"], 1)]
        if lines:
            head = [label_of(kind, column) for column in kind["rows"]]
            rows.append({"key": f"rows-{key}", "title": kind["name"],
                         "head": [say["file"], say["document"], say["row"], *head, say["waiting"]], "rows": lines})
    for d in documents:
        for row, cells in [(None, d["values"]), *enumerate(d["rows"], 1)]:
            for column, got in cells.items():
                states.append([_text(file["name"]), _text(d["name"]), _text(d["kind"]["name"]), row and {"number": str(row)},
                               _text(label_of(d["kind"], column)), _text(got["word"]), _text(", ".join(got["reasons"]))])
    listed = [[_text(file["name"]), _text(e["document"]), _text(e["type"]), e["row"] and {"number": str(e["row"])},
               _text(e["label"]), _text(e["first"]), _text(e["second"]), _text(e["other"]),
               _text(" ".join(_why(e["reasons"], words))), _text(words["waiting"] if e["answer"] is None else e["answer"]),
               _text(None if e["value"] is None else _plain(e["shape"], e["value"])[1]), _text(e["by"]), _text(_time(e["at"]))]
              for e in exceptions]
    heads = {"exceptions": ("file", "document", "type", "row", "value", "first", "second", "other", "why", "answer", "final", "by", "at"),
             "states": ("file", "document", "type", "row", "value", "state", "codes")}
    single = [{"key": key, "title": None, "head": [say[c] for c in heads[key]], "rows": body}
              for key, body in (("exceptions", listed), ("states", states))]
    return [(words["sheets"]["values"], values), (words["sheets"]["rows"], rows),
            (words["sheets"]["exceptions"], single[:1]), (words["sheets"]["states"], single[1:])]


# ---- JSON

def json(file, types, made):
    """For another system. Amounts are text, so that no digit is lost; dates are YYYY-MM-DD."""
    words = _words()
    documents, exceptions = _read(file, types, words)

    def value(got):
        return None if got["value"] is None else _plain(got["shape"], got["value"])[1]

    def cell(got):
        return {"value": value(got), "state": got["word"], "reasons": got["reasons"]}

    def maybe(text):
        return None if text is None else _clean(text)

    out = {"file": _clean(file["name"]), "made": made, "documents": [
        {"document": _clean(d["name"]), "type": d["type"], "waiting": bool(d["waiting"]), "rows_to_check": d["asks"],
         "values": {column: cell(got) for column, got in d["values"].items()},
         "rows": [{column: cell(got) for column, got in row.items()} for row in d["rows"]]} for d in documents],
        "exceptions": [{"document": _clean(e["document"]), "row": e["row"], "column": e["column"], "label": _clean(e["label"]),
                        "first": maybe(e["first"]), "second": maybe(e["second"]), "other": e["other"], "reasons": e["reasons"],
                        "answer": maybe(e["answer"]), "value": value(e), "by": maybe(e["by"]), "at": maybe(e["at"])}
                       for e in exceptions]}
    return (_json.dumps(out, ensure_ascii=False, indent=2) + "\n").encode()


# ---- CSV

def csv(file, types, made):
    """A zip with one .csv a table. Every field is quoted, and a text that could run as a formula starts with a tab
    (OWASP, CSV Injection, read 2026-12-23)."""
    def field(cell):
        if cell is None or "note" in cell:
            return '""'
        text = cell.get("number") or cell.get("date") or _line(cell["text"])
        if "text" in cell and re.match(r"[=+\-@＝＋－＠]", _squash(text)) and not re.fullmatch(r"-?[0-9][0-9,]*(\.[0-9]+)?", text):
            text = "\t" + text
        if "text" in cell:  # where a semicolon separates, a new cell starts after it
            text = re.sub(f';(?=[{_SPACE}"]*[=+\\-@＝＋－＠])', ";\t", text)
        return '"' + text.replace('"', '""') + '"'

    parts = []
    for _, tables in _sheets(file, types, _words()):
        for table in tables:
            lines = [[{"text": head} for head in table["head"]], *table["rows"]]
            text = "".join(",".join(map(field, line)) + "\r\n" for line in lines)
            parts.append((table["key"] + ".csv", "\ufeff" + text))  # the mark tells Excel it is UTF-8
    return _zip(parts, made)


def _line(text):
    """Text on one line: a cell with line breaks or tabs is hard to read and to import."""
    return re.sub("[\t\n]+", " ", _clean(text))


# ---- Excel

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACK = "http://schemas.openxmlformats.org/package/2006"
_KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_TOP = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PLAIN, _HEAD, _TITLE, _MONEY, _DATE, _NUMBER, _WAITS = range(7)
_STYLES = (
    f'<styleSheet xmlns="{_MAIN}"><numFmts count="1"><numFmt numFmtId="164" formatCode="d\\ mmm\\ yyyy"/></numFmts>'
    '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFE3F5F8"/><bgColor indexed="64"/></patternFill></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="7">'
    + "".join(f'<xf numFmtId="{number}" fontId="{font}" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>'
              for number, font in ((49, 0), (49, 1), (49, 2), (4, 0), (164, 0), (0, 0)))
    + '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def _units(text):
    return len(text.encode("utf-16-le")) // 2


def _fit(text):
    """Text as one Excel cell can hold it. _x0041_ is how Excel writes a character code, so a real one is escaped."""
    text = re.sub(r"_(?=x[0-9A-Fa-f]{4}_)", "_x005F_", _line(text))
    if _units(text) <= LIMIT:
        return text
    return text.encode("utf-16-le")[:(LIMIT - len(CUT)) * 2].decode("utf-16-le", "ignore") + CUT


def _xml(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _column(n):
    out = ""
    while n >= 0:
        out, n = chr(65 + n % 26) + out, n // 26 - 1
    return out


def _is_fine(cell):
    """Whether it is a plain number or a price with parts of a cent, shown in full. Other amounts show as 1,234.50."""
    return not cell.get("money") or len(cell["number"].partition(".")[2]) > 2


def _shown(cell):
    """About how many characters Excel shows."""
    if cell is None or "note" in cell:
        return 0
    if "number" in cell and not _is_fine(cell):
        whole = cell["number"].partition(".")[0]
        return len(whole) + (len(whole.lstrip("-")) - 1) // 3 + 3
    return len(cell.get("number") or cell.get("date") or _line(cell["text"]))


def _put(row, column, cell, style):
    at = f'r="{_column(column)}{row + 1}"'
    if cell is None:
        return ""
    if "note" in cell:  # tinted, because some viewers do not show notes
        return f'<c {at} s="{_WAITS}"/>'
    if "number" in cell:
        return f'<c {at} s="{_NUMBER if _is_fine(cell) else _MONEY}"><v>{cell["number"]}</v></c>'
    if "date" in cell:
        days = (date.fromisoformat(cell["date"]) - date(1899, 12, 30)).days
        if days > 60:  # Excel's calendar has a day too many before March 1900
            return f'<c {at} s="{_DATE}"><v>{days}</v></c>'
    text = _xml(_fit(cell.get("text") or cell["date"]))
    return f'<c {at} s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _grid(tables):
    """The rows of one sheet: [(cells, style)], each table under its title, with an empty row between."""
    grid = []
    for table in tables:
        if grid:
            grid.append(([], _PLAIN))
        if table["title"] is not None:
            grid.append(([{"text": table["title"]}], _TITLE))
        grid.append(([{"text": head} for head in table["head"]], _HEAD))
        grid += [(row, _PLAIN) for row in table["rows"]]
    return grid


def _widths(grid):
    most = [9] * max([1, *(len(cells) for cells, _ in grid)])
    for cells, style in grid:
        for column, cell in enumerate(cells if style != _TITLE else []):
            most[column] = max(most[column], min(_shown(cell) + 3, 48))
    return most


def _sheet(tables):
    grid = _grid(tables)
    widths = "".join(f'<col min="{n}" max="{n}" width="{wide}" customWidth="1"/>' for n, wide in enumerate(_widths(grid), 1))
    single = len(tables) == 1 and tables[0]["title"] is None
    pane = '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' if single else ""
    body = "".join(f'<row r="{r + 1}">' + "".join(_put(r, c, cell, style) for c, cell in enumerate(cells)) + "</row>"
                   for r, (cells, style) in enumerate(grid) if cells)
    notes = [(r, c, cell["note"]) for r, (cells, _) in enumerate(grid) for c, cell in enumerate(cells) if cell and "note" in cell]
    return (_TOP + f'<worksheet xmlns="{_MAIN}" xmlns:r="{_REL}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews>'
            f'<sheetView workbookViewId="0">{pane}</sheetView></sheetViews><cols>{widths}</cols><sheetData>{body}</sheetData>'
            '<pageMargins left="0.5" right="0.5" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>'
            '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
            + ('<legacyDrawing r:id="rId1"/>' if notes else "") + "</worksheet>"), notes


def _comments(notes):
    return (_TOP + f'<comments xmlns="{_MAIN}"><authors><author>Review</author></authors><commentList>'
            + "".join(f'<comment ref="{_column(c)}{r + 1}" authorId="0"><text><r><t xml:space="preserve">{_xml(_fit(text))}</t></r>'
                      "</text></comment>" for r, c, text in notes) + "</commentList></comments>")


def _drawing(block, notes):
    """The box each note opens in. Excel still wants this old format (VML) for notes, numbered in blocks of 1,024
    that no other sheet uses; block is the first."""
    blocks = ",".join(str(block + n) for n in range(_blocks(notes)))
    return ('<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
            'xmlns:x="urn:schemas-microsoft-com:office:excel"><o:shapelayout v:ext="edit"><o:idmap v:ext="edit" '
            f'data="{blocks}"/></o:shapelayout><v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" '
            'path="m,l,21600r21600,l21600,xe"><v:stroke joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/>'
            "</v:shapetype>"
            + "".join(f'<v:shape id="_x0000_s{block * 1024 + n}" type="#_x0000_t202" style="position:absolute;width:160pt;height:60pt;'
                      'visibility:hidden" fillcolor="#ffffe1" o:insetmode="auto"><v:fill color2="#ffffe1"/>'
                      '<v:path o:connecttype="none"/><v:textbox style="mso-direction-alt:auto"/><x:ClientData ObjectType="Note">'
                      f"<x:MoveWithCells/><x:SizeWithCells/><x:Anchor>{c + 1}, 15, {r}, 2, {c + 3}, 15, {r + 4}, 2</x:Anchor>"
                      f"<x:AutoFill>False</x:AutoFill><x:Row>{r}</x:Row><x:Column>{c}</x:Column></x:ClientData></v:shape>"
                      for n, (r, c, _) in enumerate(notes, 1)) + "</xml>")


def _blocks(notes):
    return 1 + len(notes) // 1024


def _links(links):
    return (_TOP + f'<Relationships xmlns="{_PACK}/relationships">'
            + "".join(f'<Relationship Id="rId{n}" Type="{_REL}/{kind}" Target="{target}"/>'
                      for n, (kind, target) in enumerate(links, 1)) + "</Relationships>")


def excel(file, types, made):
    """An .xlsx file. Amounts and dates are real numbers and dates; everything else is text, never a formula."""
    sheets = _sheets(file, types, _words())
    made_sheets = [_sheet(tables) for _, tables in sheets]
    kinds = "".join(
        f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{_KIND}worksheet+xml"/>'
        + (f'<Override PartName="/xl/comments{n}.xml" ContentType="{_KIND}comments+xml"/>' if notes else "")
        for n, (_, notes) in enumerate(made_sheets, 1))
    parts = [
        ("[Content_Types].xml", _TOP + f'<Types xmlns="{_PACK}/content-types"><Default Extension="rels" '
         'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
         'ContentType="application/xml"/><Default Extension="vml" '
         'ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing"/>'
         f'<Override PartName="/xl/workbook.xml" ContentType="{_KIND}sheet.main+xml"/>'
         f'<Override PartName="/xl/styles.xml" ContentType="{_KIND}styles+xml"/>{kinds}</Types>'),
        ("_rels/.rels", _links([("officeDocument", "xl/workbook.xml")])),
        ("xl/workbook.xml", _TOP + f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><bookViews><workbookView/></bookViews><sheets>'
         + "".join(f'<sheet name="{_xml(name)}" sheetId="{n}" r:id="rId{n}"/>' for n, (name, _) in enumerate(sheets, 1))
         + "</sheets></workbook>"),
        ("xl/_rels/workbook.xml.rels", _links([*(("worksheet", f"worksheets/sheet{n}.xml") for n in range(1, len(sheets) + 1)),
                                               ("styles", "styles.xml")])),
        ("xl/styles.xml", _TOP + _STYLES)]
    block = 1
    for n, (sheet, notes) in enumerate(made_sheets, 1):
        parts.append((f"xl/worksheets/sheet{n}.xml", sheet))
        if notes:
            parts.append((f"xl/worksheets/_rels/sheet{n}.xml.rels",
                          _links([("vmlDrawing", f"../drawings/vmlDrawing{n}.vml"), ("comments", f"../comments{n}.xml")])))
            parts.append((f"xl/comments{n}.xml", _comments(notes)))
            parts.append((f"xl/drawings/vmlDrawing{n}.vml", _drawing(block, notes)))
            block += _blocks(notes)
    return _zip(parts, made)


# ---- a plain zip, not compressed, so that both languages give the same bytes

def _zip(parts, made):
    year, month, day, hour, minute, second = map(int, re.fullmatch(
        r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]+)?Z", made).groups())
    clock, today = hour << 11 | minute << 5 | second // 2, year - 1980 << 9 | month << 5 | day

    def numbers(*pairs):
        return b"".join(value.to_bytes(size, "little") for value, size in pairs)

    body, index = b"", b""
    for name, text in parts:
        name, data = name.encode(), text.encode()
        about = numbers((20, 2), (0, 2), (0, 2), (clock, 2), (today, 2), (zlib.crc32(data), 4), (len(data), 4), (len(data), 4),
                        (len(name), 2), (0, 2))
        index += b"PK\x01\x02" + numbers((20, 2)) + about + numbers((0, 2), (0, 2), (0, 2), (32, 4), (len(body), 4)) + name
        body += b"PK\x03\x04" + about + name + data
    end = b"PK\x05\x06" + numbers((0, 2), (0, 2), (len(parts), 2), (len(parts), 2), (len(index), 4), (len(body), 4), (0, 2))
    return body + index + end


def _words():
    return _json.loads(WORDS.read_text(encoding="utf-8"))
