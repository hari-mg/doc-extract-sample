"""Agrees with the file (SPEC section 5): the same fact in two documents of one loan file."""
import re
from decimal import Decimal

from .reading import BLANK
from .values import tidy

_COMPANY_ENDINGS = {"ltd", "limited", "llc", "inc", "co", "company", "corp", "corporation", "plc"}
_LOAN = re.compile(r"\bloans?\b", re.IGNORECASE)


def _business(name):
    words = re.sub(r"[^\w\s]", "", name).casefold().split()
    while words and words[-1] in _COMPANY_ENDINGS:
        words.pop()
    return words


def _periods_a_year(days):
    if 5 <= days <= 8:
        return 52
    if days == 14:
        return 26
    if days in (13, 15, 16):
        return 24
    if 28 <= days <= 31:
        return 12
    return None  # an odd length, such as part of a month: nothing to compare against


def _value(reading, column):
    return reading["values"].get(column, BLANK)["value"]


def _period_days(document):
    """How many days a payslip or statement covers, or None when a date is missing."""
    start, end = (tidy("date", _value(document, column)) for column in ("period_start", "period_end"))
    return (end - start).days + 1 if start and end else None


def _months(days):
    """Whole months in a period, or None for part of a month, which cannot be turned into a month's figure."""
    months = round(days / 30.44)
    return months if months > 0 and abs(days - months * 30.44) <= 2.5 else None


def _yearly_pay(payslip):
    days = _period_days(payslip)
    gross = tidy("amount", _value(payslip, "gross_pay"))
    if days is None or gross is None:
        return None
    periods = _periods_a_year(days)
    return None if periods is None else gross * periods


def _loan_payments(statement):
    """A month's money out in rows whose description names a loan. None when it cannot be worked out."""
    days = _period_days(statement)
    months = None if days is None else _months(days)
    if not statement["rows"] or months is None:
        return None
    total = Decimal(0)
    for row in statement["rows"]:
        if _LOAN.search(row.get("description", BLANK)["value"] or ""):
            amount = tidy("amount", row.get("amount", BLANK)["value"])
            if amount is None:
                return None
            total += max(-amount, Decimal(0))
    return total / months


def compare_file(form, payslip, statement, tolerance):
    """{form column: {"with": document type, "found": what that document gives}} for each disagreement.

    Dates must already be settled (dates.settle). What is blank or unreadable is not compared.
    """
    out = {}
    business, holder = _value(form, "business_name"), _value(statement, "account_holder")
    if business and holder and _business(business) != _business(holder):
        out["business_name"] = {"with": "bank_statement", "found": holder}
    for column, found, other in (("owner_yearly_pay", _yearly_pay(payslip), "payslip"),
                                 ("monthly_loan_payments", _loan_payments(statement), "bank_statement")):
        stated = tidy("amount", _value(form, column))
        if stated is not None and found is not None and abs(found - stated) > Decimal(str(tolerance)) * stated:
            out[column] = {"with": other, "found": f"{found:,.2f}"}
    return out
