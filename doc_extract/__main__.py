"""Your own files (SPEC section 2, the client's engineer): read the documents of one loan file, then score what was read.

python -m doc_extract read FILE [FILE ...] --out FOLDER [--yes]
python -m doc_extract score FOLDER LABELS.json

The reading, the checks, the downloads and the counting are the product's own: pages, reader, loanfile, export and
testset/report.py. Every file is opened before any is sent, you are told where they go, and nothing is written outside
the folder you name. No value is held back as a spot check, because there is no review screen here to answer it.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import tomllib
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

INSTALL = "python3 -m venv .venv && .venv/bin/python -m pip install --require-hashes --no-deps -r requirements.txt"
# A file's pages are opened by a child Python started with -I (pages.py), which does not see packages installed for one
# user or named in PYTHONPATH. So it is such a child that is asked, before anything here needs a package.
if subprocess.run([sys.executable, "-I", "-B", "-c", "import PIL.Image, PIL.ImageOps, pypdfium2"],
                  capture_output=True).returncode:
    print(f"The packages this needs are not installed for this Python. From the repo folder run: {INSTALL} , "
          "then use .venv/bin/python.", file=sys.stderr)
    sys.exit(2)

from . import adapters, checks, export, loanfile, pages, reader
from .dates import ORDERS
from .hard import types, words
from .model import ModelError, once_each
from .score import share_range
from .values import squash, tidy

ROOT = Path(__file__).resolve().parents[1]

MODELS = f"""run it from the repo folder, with Python 3.15, on a Mac with an Apple chip or Linux on x86-64.
Install: {INSTALL}

to try it on the made-up example files, with the claude command signed in to a claude.ai plan:
  CHAT_PROVIDER=claude-code CHAT_MODEL=claude-sonnet-5-6 SECOND_CHAT_PROVIDER=claude-code SECOND_CHAT_MODEL=claude-haiku-5-5 .venv/bin/python -B -m doc_extract read examples/files/cycles/*.pdf --out results

the models are named in the environment:
  CHAT_PROVIDER, CHAT_MODEL                 the first reader
  SECOND_CHAT_PROVIDER, SECOND_CHAT_MODEL   the second reader, a different model
  a provider is one of claude-code, anthropic, openai-compatible, workers-ai, with its own keys:
    anthropic: ANTHROPIC_API_KEY            openai-compatible: OPENAI_BASE_URL, OPENAI_API_KEY
    workers-ai: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN
  model names must be exact, as the provider writes them (claude-sonnet-5-6, not sonnet)
  second_reading and date_order are in config/settings.toml

the folder holds results.xlsx, results-csv.zip and results.json, and reading.json, which score reads.
They hold what your files say: keep the results of real files out of any public copy of this repo.

exit code: 0 done; 1 sending had begun and something went wrong (see the lines); 2 nothing was sent."""

EXAMPLE = """{"invoice.pdf": {"type": "invoice",
   "values": {"supplier": "Larkhythe Mill Supplies", "customer": "Barrowquay Bakery", "invoice_number": "LM-20417",
              "invoice_date": "2026-10-14", "due_date": "2026-11-13",
              "subtotal": "290.00", "tax": "29.00", "total": "319.00"},
   "rows": [{"item": "Strong white flour, 25 kg", "quantity": "8", "unit_price": "24.50", "line_total": "196.00"},
            {"item": "Rye flour, 25 kg", "quantity": "4", "unit_price": "23.50", "line_total": "94.00"}]},
 "letter.pdf": {"type": "other"}}"""

LABELS = f"""the labels file is yours: the right answers, by file name. for example:

{EXAMPLE}

type: a file name in config/types (invoice, payslip, bank_statement, application_form), or other, or more_than_one.
Give every column of that type, and "rows" for a type with a table. null means the page does not show it.
Dates are YYYY-MM-DD; amounts and numbers are digits. Words must match exactly, capitals included."""

_HOW = {"amount": "an amount such as 1482.60", "number": "a number", "date": "a date as YYYY-MM-DD"}


class _Stop(Exception):
    """One line for the person, and the exit code: 2 when nothing was sent or scored, 1 when sending had begun and
    something then went wrong."""

    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def _rules():
    """What a person cannot guess about a column, from the type files' own hints."""
    lines = [f"  {name} {column}: {hint}" + (", in lower case" if column in kind["judged"] else "")
             for name, kind in types().items() for column, hint in kind["hints"].items()]
    return "\n".join(["how these columns are written:", *lines, "", "exit code: 0 scored; 2 nothing was scored."])


def _arguments():
    how = {"formatter_class": argparse.RawDescriptionHelpFormatter}
    parser = argparse.ArgumentParser(prog="python -m doc_extract", description="Read and score your own files.")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="read the documents of one loan file", epilog=MODELS, **how)
    read.add_argument("files", nargs="+", metavar="FILE", help="a PDF, PNG or JPG, one document each")
    read.add_argument("--out", required=True, metavar="FOLDER", help="a new or empty folder for the results")
    read.add_argument("--yes", action="store_true", help="send the files without asking first")
    score = commands.add_parser("score", help="compare what was read with your right answers",
                                epilog=f"{LABELS}\n\n{_rules()}", **how)
    score.add_argument("folder", metavar="FOLDER", help="the folder read wrote")
    score.add_argument("labels", metavar="LABELS.json")
    return parser


# ---- read

def _free(out):
    """The results may go there: nothing is written over, and nothing is made above it."""
    if out.exists():
        if not out.is_dir():
            raise _Stop(f"{out}: not a folder")
        if any(found.name != ".DS_Store" for found in out.iterdir()):
            raise _Stop(f"{out}: it already holds files; name a new or empty folder")
        if not os.access(out, os.W_OK):
            raise _Stop(f"{out}: it cannot be written to")
    elif not out.parent.is_dir():
        raise _Stop(f"{out}: the folder it would be made in does not exist")


def _name(text):
    """A file name with each accented letter as one character, however the disk or the labels file has it."""
    return unicodedata.normalize("NFC", text)


def _prepared(paths):
    """The pages of every file, before any is sent."""
    names, out = set(), []
    for path in paths:
        if not path.exists():
            raise _Stop(f"{path}: no such file")
        if not path.is_file():
            raise _Stop(f"{path}: not a file")
        if _name(path.name) in names:
            raise _Stop(f"two files are called {path.name}; rename one, so that they can be told apart")
        names.add(_name(path.name))
    for path in paths:
        try:
            out.append(pages.prepare(path.read_bytes()))
        except pages.Refused as refused:
            raise _Stop(f"{path}: {words()['refused'][refused.code]} Nothing was sent.") from None
        except RuntimeError:
            raise _Stop(f"{path}: it could not be opened. Nothing was sent.") from None
    return out


def _named(env, settings):
    env = os.environ if env is None else env
    off = settings["second_reading"] == "off"
    try:
        first = adapters.from_env(env)
        second = None if off else adapters.from_env(env, "SECOND_CHAT")
    except ValueError as error:
        raise _Stop(f"{error}. Nothing was sent.") from None
    if first is None:
        raise _Stop("CHAT_PROVIDER is not set: name the model that reads with CHAT_PROVIDER and CHAT_MODEL (see read --help)")
    if second is None and not off:
        raise _Stop("SECOND_CHAT_PROVIDER is not set: name the second reader with SECOND_CHAT_PROVIDER and "
                    'SECOND_CHAT_MODEL, or set second_reading to "off" in config/settings.toml')
    return first, second


def _readers(first, second, settings):
    """The reader refuses a wrong pair of models, or a second_reading that is not one of the three, before it looks at
    any page. Asked with a file of no pages, it says so here, before the person is asked, and has nothing to send."""
    try:
        reader.read_document({"pages": []}, {}, first, second, settings)
    except pages.Refused:
        pass
    except ValueError as error:
        raise _Stop(f"{error}. Nothing was sent.") from None


def _whom(model):
    provider, name = model.id.split(":", 1)
    url = getattr(model, "url", None)
    if url is None:
        return f"provider {provider}, model {name}, at Anthropic, through the claude command on this computer"
    try:
        parts = urlsplit(url)
        parts.port  # raises for a port that is not a number
        host = parts.hostname if parts.scheme in ("http", "https") else None  # only this is shown, never a password
    except ValueError:
        host = None
    if not host:  # only this address is typed in by hand: the others are the providers' own
        raise _Stop("OPENAI_BASE_URL is not an http or https address that can be read. Nothing was sent.")
    return f"provider {provider}, model {name}, at {host}"


def _tell(count, first, second, settings, say):
    whom = _whom(first), second and _whom(second)  # both, before a line is shown
    say(f"Your {count} file{'s' if count > 1 else ''} will be sent, as pictures of the pages, to:")
    say(f"  First reader: {whom[0]}")
    if second:
        scans = " (only for a document with a scanned page)" if settings["second_reading"] == "scans" else ""
        say(f"  Second reader{scans}: {whom[1]}")
    if any(model.id.startswith("claude-code:") for model in (first, second) if model):
        say("  Claude Code also sends the signed-in email address with each call, so it is meant for made-up documents.")


def _agreed(ask):
    try:
        answer = ask("Send them? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise _Stop("Nothing was sent. (--yes sends without asking.)")


def _each(paths, prepared, first, second, settings, say):
    """(what was read, why it stopped before the last file or None). What was read is paid for, so it is kept."""
    out = []
    for path, file in zip(paths, prepared):
        say(f"Reading {path.name} ...")
        started = time.monotonic()
        try:
            found = reader.read_document(file, types(), first, second, settings)
        except (ModelError, ValueError) as error:  # no allowance, no such model or key: the rest would fail too
            return out, f"stopped at {path.name}: {type(error).__name__}: {error}"
        except KeyboardInterrupt:
            return out, f"stopped at {path.name}: you stopped it"
        out.append((_name(path.name), file, found, round(time.monotonic() - started, 1)))
    return out, None


def _summary(document, found, say):
    said = words()
    if document["type"] is None:
        why = " ".join(said["reasons"].get(code, code) for q in document["questions"] for code in q["reasons"])
        say(f"  {document['name']}: set aside. {why}")
    else:
        cells = [*document["values"].values(), *(cell for row in document["rows"] for cell in row.values())]
        states = [cell["state"] for cell in cells]
        line = (f"  {document['name']}: {types()[document['type']]['name']}: {states.count(checks.SURE)} sure, "
                f"{states.count(checks.CHECK)} need a check, {states.count(checks.BLANK)} blank")
        if document["rows"]:
            line += f" (table cells included; table rows: {len(document['rows'])})"
        if document["questions"]:
            line += f"; rows in question: {len(document['questions'])}"
        say(line)
    for flag in document["flags"]:
        say(f"    {said['reasons'][flag]}")
    hidden = document.get("hidden_pages")
    if hidden:
        say("    " + said["hidden_page" if len(hidden) == 1 else "hidden_pages"].format(pages=", ".join(map(str, hidden))))
    if found["second_failed"]:
        say("    The second reader failed, so these values have one reading only.")
    # What the model or its provider said, so that a wrong address or setting can be put right.
    last = {call["reader"]: call for call in found["calls"]}
    for who, call in last.items():
        if call["error"]:
            say(f"    {who.capitalize()} reader: {call['error']}: {squash(call['detail'] or '')[:200]}")


def _write(out, loan, read, first, second, unread):
    made = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    kept = [{"name": name, "scan": any(not page["digital"] and not page["blank"] for page in file["pages"]),
             "seconds": seconds, "document": document,
             "calls": [{part: call[part] for part in ("reader", "model", "usage", "error")} for call in found["calls"]]}
            for (name, file, found, seconds), document in zip(read, loan["documents"])]
    reading = {"file": loan["name"], "made": made, "readers": [first.id, second and second.id], "documents": kept,
               **({"not_read": unread} if unread else {})}
    files = {"results.xlsx": export.excel(loan, types(), made), "results-csv.zip": export.csv(loan, types(), made),
             "results.json": export.json(loan, types(), made),
             # half a character from a model's reply cannot be written; it is dropped, as the downloads drop it
             "reading.json": export._clean(json.dumps(reading, ensure_ascii=False, indent=1) + "\n").encode()}
    for name, data in files.items():
        with open(out / name, "xb") as handle:  # never over a file that has turned up since
            handle.write(data)


def _read(given, env, models, ask, say):
    paths, out = [Path(name) for name in given.files], Path(given.out)
    _free(out)
    settings = reader.model_settings()
    if checks._settings().get("date_order", "") not in ("", *ORDERS):  # found now, not after the files are sent
        raise _Stop(f'config/settings.toml: date_order must be "", "{ORDERS[0]}" or "{ORDERS[1]}"')
    prepared = _prepared(paths)
    first, second = models or _named(env, settings)
    if settings["second_reading"] == "off":
        second = None
    _readers(first, second, settings)
    _tell(len(paths), first, second, settings, say)
    if not given.yes:
        _agreed(ask)

    new = not out.exists()
    out.mkdir(exist_ok=True)  # before sending: a folder that cannot be made must not cost a reading
    after = "The files had been sent; the results may be missing or incomplete."
    try:
        return _send(paths, prepared, out, first, second, settings, say)
    except OSError as error:
        raise _Stop(f"{error.filename or out}: {error.strerror or type(error).__name__}. {after}", 1) from None
    except KeyboardInterrupt:
        raise _Stop(f"Stopped. {after}", 1) from None
    finally:
        if new and out.is_dir() and not any(out.iterdir()):
            out.rmdir()


def _send(paths, prepared, out, first, second, settings, say):
    read, stopped = _each(paths, prepared, first, second, settings, say)
    if not read:
        raise _Stop(f"{stopped}. Nothing was written.", 1)
    documents = [reader.document(name, file, types(), found) for name, file, found, _ in read]
    # A file left unread is named wherever the loan file is, and what it could have disputed is not called sure.
    unread = [_name(path.name) for path in paths[len(read):]]
    name = out.resolve().name + (f" (incomplete, not read: {', '.join(unread)})" if unread else "")
    loan = loanfile.assemble(name, documents, types(), one_in=0, all_read=not unread)
    _write(out, loan, read, first, second, unread)

    for document, (_, _, found, _) in zip(loan["documents"], read):
        _summary(document, found, say)
    say(f"Written to {out}: results.xlsx, results-csv.zip, results.json, and reading.json for score.")
    say("A value that needs a check, or is blank, is empty in the downloads; its readings are under Exceptions.")
    if stopped:
        say(f"Not read: {', '.join(path.name for path in paths[len(read):])}")
        say("  " + " ".join(stopped.split())[:400])
        say("  The checks across documents used only the files that were read, so what they compare needs a check.")
    failed = any(found["problem"] == "unreadable" or found["second_failed"] for _, _, found, _ in read)
    return 1 if stopped or failed else 0


# ---- score

def _load(path):
    if not path.is_file():
        raise _Stop(f"{path}: no such file")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=once_each)
    except json.JSONDecodeError as error:
        raise _Stop(f"{path}: not JSON (line {error.lineno}: {error.msg})") from None
    except UnicodeDecodeError:
        raise _Stop(f"{path}: not UTF-8 text") from None
    except (ValueError, RecursionError) as error:
        raise _Stop(f"{path}: {error}") from None


def _columns(found, shapes, where, wrong):
    """One object of the labels, column to right answer, as the counting takes it."""
    if not isinstance(found, dict):
        raise wrong(f"{where} must be an object, column to value")
    for column in shapes:
        if column not in found:
            raise wrong(f"{where} has no {column}; write null if the page does not show it")
    for column in found:
        if column not in shapes:
            raise wrong(f"{where} has {column}, which is not a column of this type")
    out = {}
    for column, shape in shapes.items():
        value = found[column]
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                raise wrong(f"{where}: {column} must be words, a number or null")
            value = str(value) if squash(value) else None
        if value is not None and tidy(shape, value) is None:
            raise wrong(f"{where}: {column} is {value[:40]!r}, not {_HOW[shape]}")
        out[column] = value
    return out


def _answers(path, labels, held, unread):
    """The labels as an answer key of testset/report.py. A wrong key would flatter the result, so it is refused."""
    if not isinstance(labels, dict) or not labels:
        raise _Stop(f"{path}: it must be one object, file name to the right answers (see score --help)")
    out, kinds, named = [], types(), {}
    for name, entry in labels.items():
        if _name(name) in named:
            raise _Stop(f"{path}: {name}: this file name is given twice")
        named[_name(name)] = entry
    for name, entry in named.items():
        def wrong(what, name=name):
            return _Stop(f"{path}: {name}: {what}")
        if name in unread:
            raise wrong("this file was not read, as the run stopped: take it out of the labels")
        if name not in held:
            raise wrong(f"no file of this name was read (read: {', '.join(held)})")
        kind = entry.get("type") if isinstance(entry, dict) else None
        aside = {"other": "type_unknown", "more_than_one": "more_than_one"}
        if not isinstance(kind, str) or kind not in kinds and kind not in aside:
            raise wrong(f'"type" is {str(kind)[:40]!r}, not one of {", ".join([*kinds, *aside])}')
        columns = kinds.get(kind, {})
        allowed = {"type"} | ({"values"} if columns else set()) | ({"rows"} if columns.get("rows") else set())
        if set(entry) - allowed:
            raise wrong(f'"{sorted(set(entry) - allowed)[0]}" does not belong in a label of type {kind}')
        values, rows = {}, []
        if columns:
            values = _columns(entry.get("values"), columns["values"], '"values"', wrong)
        if columns.get("rows"):
            if not isinstance(entry.get("rows"), list):
                raise wrong('it needs "rows", a list of the lines of the table ([] for none)')
            rows = [_columns(row, columns["rows"], f"rows, line {n}", wrong) for n, row in enumerate(entry["rows"], 1)]
        out.append({"id": name, "type": None if kind in aside else kind, "problem": aside.get(kind), "layout": 1,
                    "planted": [], "scan": held[name]["scan"], "values": values, "rows": rows})
    return out


def _counting():
    """The accuracy report's own counting: of everything, and of the values inside tables."""
    if str(ROOT / "testset") not in sys.path:
        sys.path.append(str(ROOT / "testset"))
    from figures import table_values
    from report import measure
    return measure, table_values


def _score(given, say):
    reading, labels = Path(given.folder) / "reading.json", Path(given.labels)
    not_ours = _Stop(f"{reading}: not a file that read wrote; read the files again")
    saved = _load(reading)
    try:
        held = {_name(one["name"]): {part: one[part] for part in ("scan", "seconds", "calls", "document")}
                for one in saved["documents"]}
    except (KeyError, TypeError):
        raise not_ours from None
    unread = saved.get("not_read")
    documents = _answers(labels, _load(labels), held, unread if isinstance(unread, list) else [])
    with open(checks.SETTINGS, "rb") as handle:
        prices = tomllib.load(handle)["report"]["usd_per_million"]
    readings = {d["id"]: [{part: held[d["id"]][part] for part in ("document", "seconds", "calls")}] for d in documents}
    measure, table_values = _counting()
    try:
        found = measure(documents, readings, types(), prices, runs=1)
        cells = table_values(documents, readings)
    except (KeyError, TypeError, IndexError, AttributeError):
        raise not_ours from None
    _report(found, cells, documents, [name for name in held if name not in readings], say)
    return 0


def _share(right, total):
    low, high = share_range(right, total)
    return f"{right} of {total} ({right / total:.1%}, 95% range {low:.0%} to {high:.0%})"


def _report(found, cells, documents, unlabelled, say):
    values, whole, rows, aside = found["values"], found["whole"], found["rows"], found["set_aside"]
    say(f"Scored {len(documents)} of your documents, each read once.")
    if unlabelled:
        say(f"Not counted, as they have no label: {', '.join(unlabelled)}")
    if values["total"]:
        say("Single values right before any person looks (table cells are counted apart): "
            f"{_share(values['right'], values['total'])}")
        if values["total_shown"]:
            say(f"  Of the single values your labels show: {_share(values['right_shown'], values['total_shown'])}")
        say(f"  Not right: wrong {values['wrong']}, missing {values['missing']}, invented {values['invented']}")
    else:
        say("Single values right before any person looks: no single values to count.")
    blanks = found["planted_blank"]
    if blanks["total"]:
        say(f"Single values your labels leave blank, left blank and flagged: {blanks['kept']} of {blanks['total']}")
        for place in blanks["not_kept"]:
            say(f"  Not so: {place}")
    missed = found["missed"]
    say(f"Missed errors (a wrong value marked Sure): {len(missed) or 'none'}")
    for one in missed:
        said = ["nothing" if one["read"] is None else one["read"], "blank" if one["key"] is None else one["key"]]
        say(f"  {one['id']}, {one['place']}: read {said[0]}, your label says {said[1]}")
    if not missed:
        most = found["values"]["most_missed"]
        say(f"  With none among {values['sure']} Sure single values, the true rate could still be up to about {most:.1%}."
            if values["sure"] >= 3 else "  Too few Sure values to say how low the true rate is.")
    say(f"Single values that need a person (table cells apart): {values['need_person']} of {values['total']}")
    say(f"Documents with every value right: {whole['all_right']} of {whole['documents']}")
    say(f"Documents that need no person: {whole['no_person']} of {whole['documents']}")
    if rows["in_key"] or cells["cells"]:
        say(f"Table cells that need a person: {cells['need_person']} of {cells['cells']}")
        say(f"Table cells wrong: {rows['cells_wrong']} of {rows['cells']} in the rows found")
        say(f"Rows in tables: {rows['in_key']} in your labels, {rows['found']} found, {rows['missed']} missed, "
            f"{rows['invented']} invented. Row questions: {rows['asked']}")
    for title, group in (("By type (single values)", "type"), ("By digital or scan (single values)", "page")):
        if found["by"][group]:
            say(f"{title}:")
        for name, part in found["by"][group].items():
            say(f"  {types()[name]['name'] if group == 'type' else name}: {_share(part['right'], part['total'])}")
    if aside["due"]:
        say(f"Set aside as your labels say: {aside['done']} of {aside['due']}")
        for name in aside["not_done"]:
            say(f"  Not set aside so: {name}")
    if aside["wrongly"]:
        say(f"Read as another type, or not read at all: {', '.join(aside['wrongly'])}")
    if found["reader_failures"]:
        say(f"Readers whose last call failed: {', '.join(found['reader_failures'])}")
    cost = found["per_100"]
    say(f"Per 100 documents, at the rate of these: {cost['seconds']:,} seconds, one document after another.")
    for model, used in cost["models"].items():
        say(f"  {model}: {used['input_tokens']:,} tokens in, {used['output_tokens']:,} tokens out")
    if found["calls_without_tokens"]:
        say(f"  Cost: not known, as calls came back with no token count: {found['calls_without_tokens']}")
    elif cost["usd_at_list_price"] is None:
        say("  Cost: not known, as there is no list price for these models in config/settings.toml "
            "under [report.usd_per_million].")
    else:
        say(f"  Cost: about US${cost['usd_at_list_price']:.2f} at list price.")


def main(args=None, env=None, models=None, ask=input, say=print, warn=None):
    warn = warn or (lambda line: print(line, file=sys.stderr))
    for stream in (sys.stdout, sys.stderr):  # a screen without a letter shows its number, and nothing crashes
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        parser = _arguments()  # the help is written from the type files, so a mistake in one shows here
    except ValueError as error:
        warn(" ".join(f"{error}".split())[:600])
        return 2
    given = parser.parse_args(args)
    try:
        return _read(given, env, models, ask, say) if given.command == "read" else _score(given, say)
    except _Stop as stop:
        message, code = str(stop), stop.code
    except OSError as error:
        message, code = f"{error.filename or 'a file'}: {error.strerror or type(error).__name__}", 2
    except KeyboardInterrupt:  # once the files are being sent, _read answers this itself
        message, code = "Stopped. Nothing was sent.", 2
    warn(" ".join(message.split())[:600])  # one line, whatever a provider said
    return code


if __name__ == "__main__":
    sys.exit(main())
