"""Prints the made-up test pages as PDFs, two layouts for each type, with the Chrome on this Mac.

python3 tests/pages/make.py   (only when a page changes; the PDFs are kept in the repo)
"""
import html
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]
from samples import FORM, INVOICE, PAYSLIP, STATEMENT  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
NAMES = {"account_last4": "Account ending", "term_months": "Term in months"}
TYPES = {"application_form": ("Business loan application", FORM), "bank_statement": ("Account statement", STATEMENT),
         "payslip": ("Payslip", PAYSLIP), "invoice": ("Invoice", INVOICE)}

BOXED = """body{font:10pt Georgia,serif;margin:14mm} h1{font-size:22pt;letter-spacing:.12em;border-bottom:2px solid #222}
dl{display:grid;grid-template-columns:1fr 1fr;gap:3mm 12mm} div{border:1px solid #888;padding:2mm} dt{font-size:7pt;color:#555} dd{margin:0}
table{width:100%;border-collapse:collapse;margin-top:8mm} td,th{border:1px solid #888;padding:1.5mm;text-align:left} td:nth-child(n+3){text-align:right}"""
PLAIN = """body{font:9pt Arial,sans-serif;margin:10mm;color:#223} h1{background:#1d3b53;color:#fff;padding:4mm;font-size:16pt}
dl{columns:2} div{display:flex;justify-content:space-between;break-inside:avoid;padding:1mm 0;border-bottom:1px dotted #999} dd{margin:0;font-weight:bold}
table{width:100%;font-size:7.5pt;border-spacing:0;margin-top:6mm} tr:nth-child(even){background:#e8eef2} td,th{padding:.6mm 1mm;text-align:left} td:nth-last-child(-n+2){text-align:right}"""


def label(column):
    return NAMES.get(column, column.replace("_", " ").capitalize())


def page(title, read, style):
    shown = lambda cell: html.escape(cell["words"])
    values = "".join(f"<div><dt>{label(c)}</dt><dd>{shown(cell)}</dd></div>" for c, cell in read["values"].items())
    rows = ""
    if read["rows"]:
        rows = "<table><tr>" + "".join(f"<th>{label(c)}</th>" for c in read["rows"][0]) + "</tr>" + "".join(
            "<tr>" + "".join(f"<td>{shown(cell)}</td>" for cell in row.values()) + "</tr>" for row in read["rows"]) + "</table>"
    return f"<!doctype html><meta charset=utf-8><title>{title}</title><style>@page{{size:A4;margin:0}}{style}</style><h1>{title}</h1><dl>{values}</dl>{rows}"


def main():
    with tempfile.TemporaryDirectory() as folder:
        for kind, (title, read) in TYPES.items():
            for layout, style in (("boxed", BOXED), ("plain", PLAIN)):
                source = Path(folder) / "page.html"
                source.write_text(page(title, read, style))
                subprocess.run([CHROME, "--headless", "--no-pdf-header-footer", f"--user-data-dir={folder}/chrome",
                                f"--print-to-pdf={HERE / f'{kind}-{layout}.pdf'}", source.as_uri()], check=True, capture_output=True, timeout=60)


if __name__ == "__main__":
    main()
