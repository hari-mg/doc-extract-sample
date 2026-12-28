"""Made-up documents for the rule tests, in the shape a reader returns.

A reading is {"values": {column: cell}, "rows": [{column: cell}]}.
A cell is {"value": tidy text or None, "words": the exact words on the page, "page": number}.
Dates are read as YYYY-MM-DD; amounts as plain text, "2,337.60" or "2337.60".
A source (digital PDFs only) is {page: {"visible": text, "hidden": text}}.
"""
import copy
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cell(value, words=None, page=1):
    return {"value": value, "words": words if words is not None else value, "page": page}


def reading(values, rows=()):
    return {"values": {k: v if isinstance(v, dict) else cell(v) for k, v in values.items()},
            "rows": [{k: v if isinstance(v, dict) else cell(v) for k, v in r.items()} for r in rows]}


def changed(base, value=None, row=None, **new):
    """A copy of a reading with some cells replaced; row=0 changes the first row."""
    out = copy.deepcopy(base)
    target = out["values"] if row is None else out["rows"][row]
    for name, text in new.items():
        assert name in target, name
        target[name] = text if isinstance(text, dict) else cell(text)
    return out


def source_of(read, hidden=""):
    """A digital page that shows every word the reading used."""
    cells = list(read["values"].values()) + [c for r in read["rows"] for c in r.values()]
    return {1: {"visible": "\n".join(c["words"] for c in cells if c["words"]), "hidden": hidden}}


PAYSLIP = reading({
    "employer": "Barrowquay Bakery", "employee": "Odile Tennick", "pay_date": cell("2026-10-30", "30 Oct 2026"),
    "period_start": cell("2026-10-01", "1 Oct 2026"), "period_end": cell("2026-10-31", "31 Oct 2026"),
    "gross_pay": "2,850.00", "total_deductions": "512.40", "net_pay": "2,337.60"})

INVOICE = reading({
    "supplier": "Larkhythe Mill Supplies", "customer": "Barrowquay Bakery", "invoice_number": "LM-20417",
    "invoice_date": cell("2026-10-14", "14 Oct 2026"), "due_date": cell("2026-11-13", "13 Nov 2026"),
    "subtotal": "290.00", "tax": "29.00", "total": "319.00"},
    [{"item": "Strong white flour, 25 kg", "quantity": "8", "unit_price": "24.50", "line_total": "196.00"},
     {"item": "Rye flour, 25 kg", "quantity": "4", "unit_price": "23.50", "line_total": "94.00"}])

STATEMENT = reading({
    "bank": "Quillstow Bank", "account_holder": "Barrowquay Bakery Ltd", "account_last4": "4471",
    "period_start": cell("2026-10-01", "1 Oct 2026"), "period_end": cell("2026-10-31", "31 Oct 2026"),
    "opening_balance": "1,000.00", "closing_balance": "1,330.00"},
    [{"date": "2026-10-02", "description": "Card takings", "amount": "500.00", "balance": "1,500.00"},
     {"date": "2026-10-09", "description": "Flour", "amount": "-120.00", "balance": "1,380.00"},
     {"date": "2026-10-16", "description": "Oven loan repayment", "amount": "-250.00", "balance": "1,130.00"},
     {"date": "2026-10-30", "description": "Card takings", "amount": "200.00", "balance": "1,330.00"}])

FORM = reading({
    "business_name": "BARROWQUAY BAKERY", "contact_name": "Odile Tennick", "date": cell("2026-11-02", "2 Nov 2026"),
    "amount_asked": "40,000", "term_months": "36", "purpose": "Equipment", "yearly_sales": "186,500",
    "monthly_loan_payments": "250", "owner_yearly_pay": "34,200", "signed": "yes"})

COLUMNS = {
    "application_form": (list(FORM["values"]), []),
    "bank_statement": (list(STATEMENT["values"]), list(STATEMENT["rows"][0])),
    "payslip": (list(PAYSLIP["values"]), []),
    "invoice": (list(INVOICE["values"]), list(INVOICE["rows"][0])),
}

PURCHASE_ORDER = '''
name = "Purchase order"

[values]
buyer = "text"
order_number = "text"
order_date = "date"
goods = "amount"
delivery = "amount"
total = "amount"

[rows]
item = "text"
quantity = "number"
unit_price = "amount"
line_total = "amount"

[[sums]]
each_row = "line_total = quantity * unit_price"

[[sums]]
table = "goods = sum(line_total)"

[[sums]]
values = "total = goods + delivery"
'''


def purchase_order_file():
    folder = Path(tempfile.mkdtemp())
    (folder / "purchase_order.toml").write_text(PURCHASE_ORDER)
    return folder / "purchase_order.toml"
