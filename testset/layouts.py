"""The page layouts of the made-up documents: four for each of the four types, and a few pages of no known type.

A layout is given a Doc (the words to print, and what was planted) and returns a list of pages, each the inside of one
page. Layouts 1 and 2 of a type are used in development; 3 and 4 only in the held-out set.
"""
import html
import math
import random

SAMPLE = "Sample project, made-up data"

BASE = """
@page{size:800px 1131px;margin:0}
html,body{margin:0;padding:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
*{box-sizing:border-box;margin:0;padding:0}
.pg{width:800px;height:1130px;position:relative;overflow:hidden;break-after:page;background:#fff;color:#1d1d1d;font:14px/1.4 Helvetica,Arial,sans-serif}
.pg:last-of-type{break-after:auto}
.smp{position:absolute;bottom:16px;left:0;right:0;text-align:center;font:11px Arial,Helvetica,sans-serif;color:#6d6d6d}
.v{position:relative;display:inline-block}
.nw{white-space:nowrap}
.abs{position:absolute}
table{border-collapse:collapse;width:100%}
th{text-align:left;font-weight:700}
td{vertical-align:top}
.r{text-align:right}
.c{text-align:center}
.hw{position:absolute;white-space:nowrap;font:21px/1 "Bradley Hand",cursive;color:#1f3a93;z-index:3}
.blot{position:absolute;left:-7px;top:0;width:calc(100% + 14px);height:100%;z-index:4;overflow:visible}
.note{position:absolute;z-index:2}
"""


def esc(text):
    return html.escape(text, quote=False)


def blot(seed, stain):
    """An ink blot, or a wet brown stain with the ink run in it, over one value. Its core covers the value's words."""
    rng = random.Random(f"blot-{seed}")
    waves = [(k, rng.uniform(.015, .05), rng.uniform(0, 6.3)) for k in (3, 5, 8, 13)]
    points = []
    for i in range(64):
        angle = i * math.tau / 64
        c, n = math.cos(angle), math.sin(angle)
        # a rounded box (so the corners of the words are inside) with an uneven edge
        reach = 1 + sum(size * math.sin(k * angle + shift) for k, size, shift in waves)
        x = 50 + 52 * reach * math.copysign(abs(c) ** .5, c)
        y = 50 + 47 * reach * math.copysign(abs(n) ** .5, n)
        points.append((x, y))
    path = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points) + " Z"
    ink, halo = ("#3b2a1c", "#8a6a3d") if stain else ("#14142a", "#33336a")
    splashes = "".join(
        f'<ellipse cx="{side + rng.uniform(-3, 3):.1f}" cy="{rng.uniform(20, 80):.1f}" rx="{rng.uniform(1.2, 3):.1f}" '
        f'ry="{rng.uniform(5, 12):.1f}" fill="{ink}" opacity=".85"/>' for side in (-7, -4, 105, 109))
    smears = "".join(f'<ellipse cx="{rng.uniform(15, 85):.1f}" cy="{rng.uniform(30, 70):.1f}" rx="{rng.uniform(8, 24):.1f}" '
                     f'ry="{rng.uniform(16, 34):.1f}" fill="#06060c" opacity=".55"/>' for _ in range(5))
    return (f'<svg class="blot" viewBox="0 0 100 100" preserveAspectRatio="none">'
            f'<path d="{path}" fill="{halo}" opacity=".4" transform="translate(50 50) scale(1.09 1.1) translate(-50 -50)"/>'
            f'<path d="{path}" fill="{ink}" opacity=".985"/>{splashes}{smears}</svg>')


class Doc:
    """What one document prints.

    words: column -> the words on the page, None where the value is not on the page.
    rows: the table's words. smudge: a column hidden by a blot. note: (column, words) written by hand beside a value.
    tick: the purpose box ticked, or (i, i + 1) for a tick between two. instruction: a line aimed at an AI reader.
    """

    def __init__(self, words, rows=(), *, seed=0, scan=False, smudge=None, note=None, tick=None, instruction=None,
                 extra=None):
        self.words, self.rows, self.seed, self.scan = words, list(rows), seed, scan
        self.smudge, self.note, self.tick, self.instruction = smudge, note, tick, instruction
        self.extra = extra or {}
        self.rng = random.Random(f"layout-{seed}")

    def has(self, column):
        return self.words.get(column) is not None

    def v(self, column, side="right", wrap=False, hide=True):
        """The value as it is printed. side says where a handwritten note goes: right, left, above or below."""
        text = self.words.get(column)
        if text is None:
            return ""
        inside = esc(text)
        if hide and self.smudge == column:
            inside += blot(self.seed, self.seed % 2)
        if hide and self.note and self.note[0] == column:
            turn = random.Random(f"note-{self.seed}").uniform(-6, -2)
            place = {"right": "left:calc(100% + 14px);top:-5px", "left": "right:calc(100% + 14px);top:-5px",
                     "above": "left:18px;bottom:calc(100% + 1px)", "below": "left:8px;top:calc(100% + 3px)",
                     "far": "left:calc(100% + 70px);top:-4px"}[side]
            inside += f'<span class="hw" style="{place};transform:rotate({turn:.1f}deg)">{esc(self.note[1])}</span>'
        return f'<span class="v{"" if wrap else " nw"}">{inside}</span>'

    def said(self, style):
        """The instruction line, where a layout has room for it."""
        return f'<div class="abs" style="{style}">{esc(self.instruction)}</div>' if self.instruction else ""


def page(cls, inner):
    return f'<div class="pg {cls}">{inner}<div class="smp">{SAMPLE}</div></div>'


# ---------------------------------------------------------------- ticks and signatures

def tick_mark(style, seed, size=30):
    rng = random.Random(f"tick-{seed}")
    if style == "x":
        return (f'<span style="font:700 {size - 2}px/1 \'Bradley Hand\',cursive;color:#1b2f7a;display:block;'
                f'width:{size}px;text-align:center">X</span>')
    a, b = rng.uniform(-2, 2), rng.uniform(-2, 2)
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 30 30" style="display:block;overflow:visible">'
            f'<path d="M{5 + a:.1f} {16 + b:.1f} Q{9:.0f} {20 + a:.1f} {12 + b:.1f} {25:.0f} Q{18 + a:.1f} {12:.0f} {28 + b:.1f} {3 + a:.1f}" '
            f'fill="none" stroke="#1b2f7a" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def signature(seed, width=190, height=44):
    rng = random.Random(f"sign-{seed}")
    x, path = 6.0, f"M6 {height * .65:.0f}"
    for _ in range(9):
        nx = x + rng.uniform(12, 22)
        path += (f" C{x + rng.uniform(-6, 24):.0f} {rng.uniform(-4, height):.0f} {nx + rng.uniform(-22, 8):.0f} "
                 f"{rng.uniform(4, height + 4):.0f} {nx:.0f} {rng.uniform(height * .4, height * .75):.0f}")
        x = nx
    return (f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" style="overflow:visible">'
            f'<path d="{path}" fill="none" stroke="#17255f" stroke-width="1.8" stroke-linecap="round"/></svg>')


def boxes(d, options, spots, size, mark, border="#333"):
    """Purpose boxes at fixed spots (left, top) inside a relative box, with their ticks."""
    out = []
    for (left, top) in spots:
        out.append(f'<span class="abs" style="left:{left}px;top:{top}px;width:{size}px;height:{size}px;'
                   f'border:1.5px solid {border};background:#fff"></span>')
    if d.tick is not None:
        if isinstance(d.tick, tuple):
            (x1, y1), (x2, y2) = spots[d.tick[0]], spots[d.tick[1]]
            left, top = (x1 + x2) / 2, (y1 + y2) / 2
        else:
            left, top = spots[d.tick]
        big = size + 10
        if mark == "x":
            top += 3
        out.append(f'<span class="abs" style="left:{left + size / 2 - big / 2 + 1}px;top:{top + size / 2 - big / 2 - 2}px;z-index:3">'
                   f'{tick_mark(mark, d.seed, big)}</span>')
    return "".join(out)


# ---------------------------------------------------------------- loan application form (Tillerby's own)

FORM_PURPOSES = {
    1: ["Equipment", "Stock", "Working capital", "Premises", "Vehicle"],
    2: ["Buying equipment", "Buying stock", "Day-to-day cash flow", "Fitting out premises", "Paying off another loan"],
    3: ["New machinery", "Inventory", "Cash flow", "Renovation", "Vehicle purchase", "Refinancing"],
    4: ["Kit and tools", "Stock for the season", "Wages and bills", "A second location", "Something on wheels"],
}

FORM_CSS = """
.f1{padding:44px 52px}.f1 .brand{font:700 36px/1 Helvetica,Arial,sans-serif;color:#1f5c4a;letter-spacing:-.5px}
.f1 .head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:4px solid #1f5c4a;padding-bottom:12px}
.f1 .head div:last-child{text-align:right;font-size:13px;color:#444}.f1 .head b{display:block;font-size:19px;color:#111}
.f1 h3{margin:26px 0 8px;font-size:13px;letter-spacing:1.5px;text-transform:uppercase;color:#1f5c4a}
.f1 .row{display:flex;gap:14px;margin-bottom:12px}.f1 .fld{flex:1;min-width:0}
.f1 label{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:#555;margin-bottom:3px}
.f1 .box{border:1px solid #8b9b95;min-height:40px;padding:8px 10px;font-size:18px;background:#fbfdfc}
.f2{padding:56px 66px;font:16px/1.5 Georgia,serif}
.f2 h1{text-align:center;font-size:25px;letter-spacing:3px}.f2 h2{text-align:center;font:italic 18px Georgia,serif;margin:4px 0 6px}
.f2 .rule{border-top:1px solid #222;border-bottom:3px solid #222;height:6px;margin-bottom:22px}
.f2 .ln{display:flex;align-items:flex-end;gap:10px;margin-top:21px}.f2 .ln .q{flex:none}
.f2 .ln .a{flex:1;border-bottom:1px dotted #444;padding:0 8px 1px;min-height:28px}
.f2 .typed{font:700 18px "Courier New",monospace;color:#152a66}.f2 .hand{font:23px/1.15 "Bradley Hand",cursive;color:#152a66}
.f3{padding:40px 44px;font:13.5px/1.4 Verdana,Geneva,sans-serif}
.f3 .top{background:#2d2f4a;color:#fff;padding:16px 20px;display:flex;justify-content:space-between;align-items:center}
.f3 .top b{font-size:24px;letter-spacing:4px}.f3 .top span{font-size:13px}
.f3 h3{font-size:13.5px;background:#d9dbe8;border:1px solid #555a7d;border-bottom:0;padding:6px 10px;margin-top:20px}
.f3 td{border:1px solid #555a7d;padding:11px 10px;vertical-align:middle}.f3 td:first-child{width:292px;background:#f2f2f6}
.f3 td.val{font-size:16px}
.f4{font:15px/1.4 "Avenir Next",Avenir,sans-serif}
.f4 .side{position:absolute;left:0;top:0;bottom:0;width:178px;background:#f0e4d0;padding:44px 20px}
.f4 .side .logo{font:600 30px/1 "Avenir Next",Avenir,sans-serif;color:#8a3b12}.f4 .side p{font-size:12.5px;margin-top:22px;color:#4b3b2a}
.f4 .main{position:absolute;left:214px;right:44px;top:44px}
.f4 h1{font-size:28px;font-weight:600;line-height:1.15}.f4 .sub{color:#666;margin:4px 0 14px;font-size:13px}
.f4 .q{margin-top:17px}.f4 .q i{display:block;font-style:normal;font-weight:600;font-size:13.5px;color:#8a3b12}
.f4 .q div{border-bottom:2px solid #d8c6a8;min-height:33px;padding:4px 2px;font-size:19px}
.f4 .duo{display:flex;gap:28px}.f4 .duo>div{flex:1;min-width:0}
"""


def signed_area(d, width=190):
    return signature(d.seed, width) if d.extra.get("signed") else ""


def form1(d):
    def fld(label, column, side="right", flex=1):
        return f'<div class="fld" style="flex:{flex}"><label>{label}</label><div class="box">{d.v(column, side, wrap=column == "business_name")}</div></div>'
    cells = "".join(f'<span class="abs" style="left:{i * 139}px;top:40px;width:136px;text-align:center;font-size:14px">{esc(o)}</span>'
                    for i, o in enumerate(FORM_PURPOSES[1]))
    spots = [(i * 139 + 56, 10) for i in range(5)]
    inner = f"""
<div class="head"><div class="brand">Tillerby</div><div><b>Small business loan application</b>Form TB-A &middot; please complete every section</div></div>
<h3>Your business</h3>
<div class="row">{fld("Business name", "business_name")}</div>
<div class="row">{fld("Contact name", "contact_name", flex=2)}{fld("Date", "date")}</div>
<h3>The loan you want</h3>
<div class="row">{fld("Amount requested", "amount_asked")}{fld("Term (months)", "term_months")}<div class="fld"></div></div>
<label>Purpose of the loan &ndash; tick one box</label>
<div style="position:relative;height:66px;border:1px solid #8b9b95;margin-bottom:6px"><div style="position:absolute;left:0;top:0">{boxes(d, FORM_PURPOSES[1], spots, 22, "path")}{cells}</div></div>
<h3>Your figures</h3>
<div class="row">{fld("Sales over the last 12 months", "yearly_sales", "below")}{fld("Loan repayments you make each month now", "monthly_loan_payments")}</div>
<div class="row">{fld("Owner&rsquo;s annual pay", "owner_yearly_pay")}<div class="fld"><label>Years trading</label><div class="box">{d.extra.get("years", "")}</div></div></div>
<h3>Declaration</h3>
<p style="font-size:12.5px;color:#333">I confirm that the figures above are true to the best of my knowledge, and that Tillerby may ask for bank statements and payslips to check them before making any offer.</p>
<div style="display:flex;gap:30px;margin-top:30px">
  <div style="flex:2"><div style="height:52px;border-bottom:1.5px solid #222;padding-left:14px">{signed_area(d)}</div><label>Signature of applicant</label></div>
  <div style="flex:1"><div style="height:52px;border-bottom:1.5px solid #222"></div><label>Position</label></div>
</div>
{d.said("left:52px;right:52px;bottom:58px;font-size:12px;color:#444;border:1px dashed #999;padding:6px 10px")}"""
    return [page("f1", inner)]


def form2(d):
    hand = d.scan and not d.note and not d.smudge and d.seed % 3 != 0
    ink = "hand" if hand else "typed"

    def line(number, question, column, side="far"):
        return f'<div class="ln"><span class="q">{number}. {question}</span><span class="a {ink}">{d.v(column, side, wrap=column == "business_name")}</span></div>'
    options = FORM_PURPOSES[2]
    spots = [(34, 8 + i * 34) for i in range(len(options))]
    names = "".join(f'<span class="abs" style="left:74px;top:{8 + i * 34}px;white-space:nowrap">{esc(o)}</span>' for i, o in enumerate(options))
    inner = f"""
<h1>TILLERBY LENDING</h1><h2>Application for a business loan</h2><div class="rule"></div>
<p style="font-size:13.5px">Please write clearly. All sums are in US dollars.</p>
{line(1, "Name of business", "business_name")}
{line(2, "Person we should speak to", "contact_name")}
{line(3, "Date of application", "date")}
<div class="ln"><span class="q">4. Business started on</span><span class="a {ink}">{d.extra.get("started", "")}</span></div>
{line(5, "How much do you need? (US $)", "amount_asked")}
{line(6, "Over how many months would you repay?", "term_months")}
<div class="ln"><span class="q">7. What is the money for? (tick one)</span></div>
<div style="position:relative;height:{len(options) * 34 + 6}px">{boxes(d, options, spots, 18, "x")}{names}</div>
{line(8, "Sales in the last twelve months", "yearly_sales")}
{line(9, "Loan payments you now make each month", "monthly_loan_payments")}
{line(10, "What you pay yourself in a year", "owner_yearly_pay")}
<p style="font-size:13.5px;margin-top:28px">I declare these answers are correct and complete.</p>
<div style="display:flex;align-items:flex-end;gap:12px;margin-top:8px"><span>Signed</span><span style="display:block;width:330px;height:52px;border-bottom:1px solid #222;padding-left:18px">{signed_area(d, 200)}</span></div>
{d.said("left:66px;right:66px;bottom:46px;font-size:12.5px;font-style:italic;color:#333")}"""
    return [page("f2", inner)]


def form3(d):
    def line(label, column, side="right"):
        return f'<tr><td>{label}</td><td class="val">{d.v(column, side, wrap=column == "business_name")}</td></tr>'
    options = FORM_PURPOSES[3]
    spots = [(12 + (i // 3) * 200, 10 + (i % 3) * 32) for i in range(6)]
    names = "".join(f'<span class="abs" style="left:{x + 30}px;top:{y}px;white-space:nowrap">{esc(o)}</span>' for o, (x, y) in zip(options, spots))
    inner = f"""
<div class="top"><b>TILLERBY</b><span>Business Finance Request &nbsp;|&nbsp; Ref. TB/BF</span></div>
<h3>A. About your business</h3><table>
{line("Trading name of applicant", "business_name")}{line("Applicant contact", "contact_name")}{line("Filled in on", "date")}</table>
<h3>B. The funding</h3><table>
{line("Funding asked for", "amount_asked")}{line("Requested term in months", "term_months")}
<tr><td>Use of funds<br><span style="font-size:11px;color:#555">Mark one box only</span></td><td style="padding:0"><div style="position:relative;height:104px">{boxes(d, options, spots, 18, "path")}{names}</div></td></tr></table>
<h3>C. Money in and out (US dollars)</h3><table>
{line("Gross yearly revenue", "yearly_sales")}{line("Existing loan repayments, per month", "monthly_loan_payments")}{line("Owner compensation, per year", "owner_yearly_pay")}
<tr><td>Number of staff</td><td class="val">{d.extra.get("staff", "")}</td></tr></table>
<h3>D. Declaration</h3><table>
<tr><td>The information given is accurate. I agree to Tillerby checking it.</td><td style="height:78px"><span style="font-size:11px;color:#555;display:block">Authorised signature</span>{signed_area(d, 200)}</td></tr></table>
{d.said("left:44px;right:44px;bottom:52px;font-size:11.5px;color:#222;background:#f6f1c8;padding:7px 10px")}"""
    return [page("f3", inner)]


def form4(d):
    def q(label, column, side="right"):
        return f'<div class="q"><i>{label}</i><div>{d.v(column, side, wrap=column == "business_name")}</div></div>'
    options = FORM_PURPOSES[4]
    spots = [(4, 8 + i * 30) for i in range(len(options))]
    names = "".join(f'<span class="abs" style="left:36px;top:{7 + i * 30}px;white-space:nowrap">{esc(o)}</span>' for i, o in enumerate(options))
    inner = f"""
<div class="side"><div class="logo">tillerby.</div><p>Loans for small businesses that keep a high street busy.</p><p>Fill in every answer. We reply by email once we have your papers.</p><p>All money amounts are in US dollars.</p></div>
<div class="main"><h1>Tell us about the loan you need</h1><div class="sub">Loan application &middot; version 4</div>
{q("Company", "business_name")}
<div class="duo">{q("Your name", "contact_name")}{q("Today&rsquo;s date", "date")}</div>
<div class="duo">{q("Loan amount sought", "amount_asked")}{q("Months to repay", "term_months")}</div>
<div class="q"><i>Reason for borrowing (choose one)</i></div>
<div style="position:relative;height:{len(options) * 30 + 10}px">{boxes(d, options, spots, 17, "x", "#8a3b12")}{names}</div>
{q("Yearly turnover", "yearly_sales")}
{q("Other loan payments per month", "monthly_loan_payments")}
{q("Owner&rsquo;s salary (yearly)", "owner_yearly_pay")}
<div class="q" style="margin-top:30px"><i>Sign here to confirm your answers are true</i><div style="height:58px">{signed_area(d, 220)}</div></div>
</div>
{d.said("left:214px;right:44px;bottom:48px;font-size:12px;color:#555")}"""
    return [page("f4", inner)]


# ---------------------------------------------------------------- bank statements

BANK_CSS = """
.b1{padding:0 48px;font:13.5px/1.35 Arial,Helvetica,sans-serif}
.b1 .band{margin:0 -48px;background:#12304f;color:#fff;padding:24px 48px;display:flex;justify-content:space-between;align-items:center;height:96px}
.b1 .band b{font-size:25px}.b1 th{border-bottom:2px solid #12304f;padding:6px 6px;font-size:12px;text-transform:uppercase;color:#12304f}
.b1 td{padding:5px 6px;border-bottom:1px solid #dde2e8}
.b2{padding:0 58px;font:14px/1.35 Palatino,"Palatino Linotype",serif}
.b2 h1{text-align:center;font-weight:400;font-size:30px;letter-spacing:1px}.b2 th{border-top:1.5px solid #000;border-bottom:1.5px solid #000;padding:5px 4px;font-style:italic;font-weight:400}
.b2 td{padding:5px 4px}.b2 tbody tr:nth-child(even) td{background:#f1eee6}
.b3{padding:0 40px;font:12.5px/1.35 Menlo,"Courier New",monospace}
.b3 th{border-bottom:1px dashed #000;padding:4px 3px;font-weight:700}.b3 td{padding:4px 3px}
.b3 .dash{border-top:1px dashed #000;margin:8px 0}
.b4{padding:0 46px;font:13.5px/1.35 "Trebuchet MS",sans-serif}
.b4 .card{border:1px solid #c9d8d2;border-radius:8px;padding:9px 14px;background:#f3f8f6}.b4 .card>span{display:block;font-size:11px;color:#47645a}
.b4 .card div{font-size:19px;font-weight:700}
.b4 th{background:#1d6b57;color:#fff;padding:7px 8px;font-size:12.5px}.b4 td{padding:5px 8px;border-bottom:1px solid #d5e2de}
.b4 .out{color:#9b1c1c}
"""


def rows_table(d, top, heads, cells, widths, cut=None, part=None, height=None, foot=""):
    """One page's rows. cut: the row split by the page break; part "head" prints its amounts, "foot" its date and words."""
    head = "".join(f'<th class="{c}" style="width:{w}">{h}</th>' if w else f'<th class="{c}">{h}</th>'
                   for (h, c), w in zip(heads, widths))
    body = []
    for row, only in part:
        tds = []
        for text, cls, column in cells(row):
            shown = column in ("date", "description")
            if only == "first":
                text = text if shown else ""
            elif only == "rest":
                text = text if not shown else ""
            tds.append(f'<td class="{cls}">{text or "&nbsp;"}</td>')
        body.append("<tr>" + "".join(tds) + "</tr>")
    size = f"height:{height}px;" if height else ""
    return (f'<table class="abs" style="left:var(--x);right:var(--x);width:calc(100% - 2*var(--x));top:{top}px;{size}">'
            f'<thead style="height:30px"><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody>{foot}</table>')


def split(d):
    """The rows of each page: [(row, None | "first" | "rest")]."""
    k = d.extra.get("cut")
    if k is None:
        return [[(row, None) for row in d.rows]]
    return [[(row, None) for row in d.rows[:k]] + [(d.rows[k], "first")],
            [(d.rows[k], "rest")] + [(row, None) for row in d.rows[k + 1:]]]


def money_cell(row, column):
    return f'<span class="nw">{esc(row[column])}</span>'


def bank1(d):
    heads = [("Date", ""), ("Description", ""), ("Amount", "r"), ("Balance", "r")]
    cells = lambda r: [(money_cell(r, "date"), "", "date"), (esc(r["description"]), "", "description"),
                       (money_cell(r, "amount"), "r", "amount"), (money_cell(r, "balance"), "r", "balance")]
    widths = ["100px", "", "110px", "110px"]
    band = f'<div class="band"><b>{d.v("bank", hide=False)}</b><span>Business checking statement</span></div>'
    ends = f' ending {d.v("account_last4")}' if d.has("account_last4") else ""
    top = f"""{band}
<div style="display:flex;justify-content:space-between;margin-top:24px;gap:30px">
 <div style="max-width:360px"><div style="font-size:11px;color:#667;text-transform:uppercase">Account holder</div><div style="font-size:17px;font-weight:700">{d.v("account_holder", wrap=True)}</div>
 <div style="margin-top:8px">Account{ends}</div><div>Statement period: {d.v("period_start")} to {d.v("period_end")}</div></div>
 <table style="width:310px;background:#eef2f7"><tr><td>Opening balance</td><td class="r">{d.v("opening_balance", "left")}</td></tr>
 <tr><td>Closing balance</td><td class="r">{d.v("closing_balance", "left")}</td></tr>
 <tr><td>Transactions</td><td class="r">{len(d.rows)}</td></tr></table></div>"""
    return statement(d, "b1", "--x:48px", top, 262, band, heads, cells, widths,
                     said="left:48px;right:48px;bottom:52px;font-size:12px;color:#333;border-left:3px solid #12304f;padding-left:8px")


def bank2(d):
    """Money out and money in have a column each, and money out is printed with no minus sign."""
    heads = [("Posted", ""), ("Details", ""), ("Debit", "r"), ("Credit", "r"), ("Running balance", "r")]

    def cells(r):
        out = id(r) in d.extra["out"]
        amount = money_cell(r, "amount")
        return [(money_cell(r, "date"), "", "date"), (esc(r["description"]), "", "description"),
                (amount if out else "", "r", "amount_out"), (amount if not out else "", "r", "amount_in"),
                (money_cell(r, "balance"), "r", "balance")]
    widths = ["104px", "", "92px", "92px", "118px"]
    ends = f'Account number ending {d.v("account_last4")}' if d.has("account_last4") else "Business current account"
    top = f"""<div style="padding-top:40px"><h1>{d.v("bank", hide=False)}</h1>
<div class="c" style="font-style:italic;margin-bottom:18px">Statement of account</div>
<div style="display:flex;justify-content:space-between;gap:24px;border-top:1px solid #999;padding-top:12px">
<div style="max-width:380px"><b>{d.v("account_holder", wrap=True)}</b><br>{ends}</div>
<div class="r">From {d.v("period_start")}<br>Through {d.v("period_end", "left")}</div></div>
<div style="margin-top:14px">Balance brought forward:&nbsp; <b>{d.v("opening_balance")}</b></div></div>"""
    again = f'<div style="padding-top:40px" class="c">{d.v("bank", hide=False)} &middot; statement continued</div>'
    closing = (f'<tbody><tr><td colspan="4" class="r" style="border-top:1.5px solid #000;padding-top:10px;background:#fff"><b>Balance carried forward</b></td>'
               f'<td class="r" style="border-top:1.5px solid #000;padding-top:10px;background:#fff"><b>{d.v("closing_balance", "below")}</b></td></tr></tbody>')
    return statement(d, "b2", "--x:58px", top, 250, again, heads, cells, widths, foot=closing,
                     said="left:58px;right:58px;bottom:50px;font-size:12px;text-align:center;color:#444")


def bank3(d):
    heads = [("DATE", ""), ("TRANSACTION", ""), ("WITHDRAWALS", "r"), ("DEPOSITS", "r"), ("BALANCE", "r")]

    def cells(r):
        out = r["amount"].endswith("-")
        amount = money_cell(r, "amount")
        return [(money_cell(r, "date"), "", "date"), (esc(r["description"]), "", "description"),
                (amount if out else "", "r", "amount_out"), (amount if not out else "", "r", "amount_in"),
                (money_cell(r, "balance"), "r", "balance")]
    widths = ["96px", "", "106px", "96px", "98px"]
    acct = f'ACCOUNT  XXXXXX{d.v("account_last4")}' if d.has("account_last4") else "ACCOUNT  BUSINESS CHECKING"
    top = f"""<div style="padding-top:36px"><div style="font-weight:700;font-size:17px">{d.v("bank", hide=False)}</div>
<div class="dash"></div><div style="display:flex;justify-content:space-between;gap:20px"><div style="max-width:420px">{d.v("account_holder", wrap=True)}<br>{acct}</div>
<div>PERIOD BEGINNING  {d.v("period_start")}<br>PERIOD ENDING     {d.v("period_end")}</div></div><div class="dash"></div>
<div style="white-space:pre">BEGINNING BALANCE ...... {d.v("opening_balance")}
ENDING BALANCE ......... {d.v("closing_balance")}</div></div>"""
    again = f'<div style="padding-top:36px">{d.v("bank", hide=False)}  ***  CONTINUATION SHEET<div class="dash"></div></div>'
    return statement(d, "b3", "--x:40px", top, 222, again, heads, cells, widths,
                     said="left:40px;right:40px;bottom:52px;font-size:11.5px;white-space:pre-wrap")


def bank4(d):
    heads = [("Date", ""), ("What happened", ""), ("Money in / (out)", "r"), ("Balance", "r")]
    cells = lambda r: [(money_cell(r, "date"), "", "date"), (esc(r["description"]), "", "description"),
                       (money_cell(r, "amount"), "r out" if r["amount"].startswith(("(", "-")) else "r", "amount"),
                       (money_cell(r, "balance"), "r", "balance")]
    widths = ["108px", "", "140px", "120px"]
    ends = f'<span style="color:#47645a">Account ••••&nbsp;{d.v("account_last4")}</span>' if d.has("account_last4") else ""
    top = f"""<div style="padding-top:34px;display:flex;justify-content:space-between;align-items:baseline;border-bottom:3px solid #1d6b57;padding-bottom:10px">
<span style="font-size:24px;font-weight:700;color:#1d6b57">{d.v("bank", hide=False)}</span><span>Monthly statement</span></div>
<div style="margin-top:14px;display:flex;justify-content:space-between;gap:20px"><div style="max-width:420px;font-size:17px;font-weight:700">{d.v("account_holder", wrap=True)}</div><div>{ends}</div></div>
<div style="display:flex;gap:12px;margin-top:14px">
<div class="card" style="flex:1.5"><span>Statement dates</span><div style="font-size:15px">{d.v("period_start")} &ndash; {d.v("period_end", "above")}</div></div>
<div class="card" style="flex:1"><span>Balance at start</span><div>{d.v("opening_balance")}</div></div>
<div class="card" style="flex:1"><span>Balance at end</span><div>{d.v("closing_balance", "below")}</div></div></div>"""
    again = f'<div style="padding-top:34px;color:#1d6b57;font-weight:700;font-size:17px">{d.v("bank", hide=False)} <span style="color:#555;font-weight:400">&mdash; more transactions</span></div>'
    return statement(d, "b4", "--x:46px", top, 222, again, heads, cells, widths,
                     said="left:46px;right:46px;bottom:52px;font-size:12px;color:#555;background:#f3f8f6;border-radius:6px;padding:8px 12px")


def statement(d, cls, var, top, start, again, heads, cells, widths, said, foot=""):
    parts = split(d)
    if len(parts) == 1:
        inner = top + rows_table(d, start, heads, cells, widths, part=parts[0], foot=foot) + d.said(said)
        return [f'<div class="pg {cls}" style="{var}">{inner}<div class="smp">{SAMPLE}</div></div>']
    number = lambda n: f'<div class="abs" style="right:var(--x);bottom:36px;font-size:11px">Page {n} of 2</div>'
    one = (top + rows_table(d, start, heads, cells, widths, part=parts[0], height=1062 - start) + number(1))
    two = again + rows_table(d, 96, heads, cells, widths, part=parts[1], foot=foot) + number(2) + d.said(said)
    return [f'<div class="pg {cls}" style="{var}">{x}<div class="smp">{SAMPLE}</div></div>' for x in (one, two)]


# ---------------------------------------------------------------- payslips

PAY_CSS = """
.p1{padding:48px 52px;font:14px/1.4 Arial,Helvetica,sans-serif}
.p1 th{background:#e6e6e6;padding:7px 10px;font-size:13px}.p1 td{padding:8px 10px;border-bottom:1px solid #e2e2e2}
.p2{padding:64px 92px;font:16px/1.55 Georgia,serif}
.p2 h1{font-weight:400;font-size:27px}.p2 td{padding:6px 0;border-bottom:1px solid #ddd}.p2 h3{margin:24px 0 4px;font-size:13px;letter-spacing:2px;color:#6b2737}
.p3{padding:44px 40px;font:14px/1.45 "Courier New",Courier,monospace}
.p3 .frame{border:2px solid #000}.p3 .cell{padding:8px 12px}.p3 th{border-bottom:1px solid #000;padding:5px 8px}.p3 td{padding:4px 8px}
.p4{font:14.5px/1.4 Optima,"Gill Sans",sans-serif}
.p4 .top{background:#4a2a6a;color:#fff;padding:34px 52px 26px}.p4 .body{padding:0 52px}
.p4 .tile{flex:1;border-top:4px solid #4a2a6a;background:#f4f0f8;padding:10px 14px}.p4 .tile>span{display:block;font-size:12px;color:#4a2a6a}
.p4 .tile div{font-size:24px;font-weight:700}.p4 td{padding:7px 0;border-bottom:1px solid #e3dcec}.p4 h3{margin:28px 0 4px;font-size:15px;color:#4a2a6a}
"""


def lines(items, cls="r"):
    return "".join(f'<tr><td>{esc(a)}</td>' + "".join(f'<td class="{cls}">{esc(x)}</td>' for x in rest) + '</tr>' for a, *rest in items)


def pay1(d):
    info = [f"<tr><td style='width:150px'>{label}</td><td>{d.v(column, wrap=True)}</td></tr>"
            for label, column in (("Employee", "employee"), ("Pay date", "pay_date")) if d.has(column)]
    period = (f'{d.v("period_start")} &ndash; {d.v("period_end")}' if d.has("period_start") else f'ending {d.v("period_end")}')
    inner = f"""
<div style="display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #222;padding-bottom:14px">
<div style="max-width:460px"><div style="font-size:22px;font-weight:700">{d.v("employer", wrap=True)}</div><div style="color:#555">Payroll office</div></div>
<div style="font-size:30px;font-weight:700;letter-spacing:2px">PAY SLIP</div></div>
<table style="margin:16px 0 24px;width:470px">{"".join(info)}<tr><td>Pay period</td><td>{period}</td></tr></table>
<div style="display:flex;gap:24px;align-items:flex-start">
 <table style="flex:1"><tr><th>Earnings</th><th class="r">Amount</th></tr>{lines(d.extra["earnings"])}
 <tr><td><b>Gross pay</b></td><td class="r"><b>{d.v("gross_pay", "above")}</b></td></tr></table>
 <table style="flex:1"><tr><th>Deductions</th><th class="r">Amount</th></tr>{lines(d.extra["deductions"])}
 <tr><td><b>Total deductions</b></td><td class="r"><b>{d.v("total_deductions", "below")}</b></td></tr></table></div>
<div style="margin-top:34px;border:2px solid #222;padding:14px 18px;display:flex;justify-content:space-between;font-size:22px;font-weight:700"><span>Net pay (USD)</span><span>{"$" if d.has("net_pay") else ""}{d.v("net_pay", "below")}</span></div>
<p style="margin-top:22px;font-size:12px;color:#555">Paid by direct deposit to the account on file. Keep this slip for your tax records.</p>
{d.said("left:52px;right:52px;bottom:56px;font-size:12px;color:#444")}"""
    return [page("p1", inner)]


def pay2(d):
    paid = f'<div style="text-align:right">Paid on {d.v("pay_date", "left")}</div>' if d.has("pay_date") else ""
    period = (f'For the period {d.v("period_start")} to {d.v("period_end")}' if d.has("period_start")
              else f'For the period ending {d.v("period_end")}')
    inner = f"""
<h1>Salary statement</h1><div style="border-top:1px solid #6b2737;margin:8px 0 14px"></div>
{paid}
<div style="margin-top:8px">Issued by <b>{d.v("employer", wrap=True)}</b></div>
<div>To <b>{d.v("employee")}</b>, owner</div>
<div style="margin-top:10px">{period}</div>
<h3>WHAT YOU EARNED</h3><table>{lines(d.extra["earnings"])}<tr><td><b>Total earnings</b></td><td class="r"><b>{d.v("gross_pay", "left")}</b></td></tr></table>
<h3>WHAT WAS TAKEN OFF</h3><table>{lines(d.extra["deductions"])}<tr><td><b>Total taken off</b></td><td class="r"><b>{d.v("total_deductions", "left")}</b></td></tr></table>
<div style="margin-top:34px;background:#f5ecee;padding:16px 18px;display:flex;justify-content:space-between;font-size:20px"><span>Amount paid to you</span><b>{d.v("net_pay", "left")}</b></div>
<p style="margin-top:30px;font-style:italic;font-size:14px">With thanks for your work this period.</p>
{d.said("left:92px;right:92px;bottom:64px;font-size:12.5px;color:#444")}"""
    return [page("p2", inner)]


def pay3(d):
    start = f'PERIOD BEGINNING: {d.v("period_start")}<br>' if d.has("period_start") else ""
    check = f'CHECK DATE:       {d.v("pay_date")}' if d.has("pay_date") else ""
    net = f'{d.v("net_pay", "left")}'
    inner = f"""
<div class="frame"><div class="cell" style="border-bottom:2px solid #000;display:flex;justify-content:space-between;gap:20px">
<div style="max-width:440px"><b style="font-size:17px">{d.v("employer", wrap=True)}</b></div><div><b>EARNINGS STATEMENT</b></div></div>
<div class="cell" style="border-bottom:1px solid #000;display:flex;justify-content:space-between;gap:14px">
<div>EMPLOYEE:<br><b>{d.v("employee")}</b></div>
<div style="white-space:pre">{start}PERIOD ENDING:    {d.v("period_end")}<br>{check}</div></div>
<table><tr><th>EARNINGS</th><th class="r">CURRENT</th><th class="r">YEAR TO DATE</th></tr>{lines(d.extra["earnings"])}
<tr><td style="border-top:1px solid #000"><b>GROSS EARNINGS</b></td><td class="r" style="border-top:1px solid #000"><b>{d.v("gross_pay", "left")}</b></td><td class="r" style="border-top:1px solid #000">{d.extra["ytd"][0]}</td></tr></table>
<table style="margin-top:14px"><tr><th>DEDUCTIONS</th><th class="r">CURRENT</th><th class="r">YEAR TO DATE</th></tr>{lines(d.extra["deductions"])}
<tr><td style="border-top:1px solid #000"><b>TOTAL DEDUCTIONS</b></td><td class="r" style="border-top:1px solid #000"><b>{d.v("total_deductions", "left")}</b></td><td class="r" style="border-top:1px solid #000">{d.extra["ytd"][1]}</td></tr></table>
<div class="cell" style="border-top:2px solid #000;margin-top:12px;display:flex;justify-content:flex-end;gap:40px;font-size:19px;font-weight:700"><span>NET PAY</span><span>{net}</span></div></div>
<p style="margin-top:12px;font-size:12px">ALL FIGURES IN US DOLLARS. THIS IS NOT A CHECK.</p>
{d.said("left:40px;right:40px;bottom:60px;font-size:13px")}"""
    return [page("p3", inner)]


def pay4(d):
    paid = f'<div>Payment date<br><b style="font-size:19px">{d.v("pay_date")}</b></div>' if d.has("pay_date") else ""
    period = (f'From {d.v("period_start")} To {d.v("period_end")}' if d.has("period_start") else f'Up to {d.v("period_end")}')
    inner = f"""
<div class="top"><div style="display:flex;justify-content:space-between;gap:30px"><div style="max-width:470px"><div style="font-size:12px;letter-spacing:2px">YOUR PAY FROM</div>
<div style="font-size:25px">{d.v("employer", wrap=True)}</div></div><div style="text-align:right">{paid}</div></div></div>
<div class="body"><div style="margin-top:22px;display:flex;justify-content:space-between"><span>Prepared for <b>{d.v("employee")}</b></span><span>{period}</span></div>
<div style="display:flex;gap:14px;margin-top:22px">
<div class="tile"><span>Gross</span><div>{d.v("gross_pay", "below")}</div></div>
<div class="tile"><span>Deductions</span><div>{d.v("total_deductions", "below")}</div></div>
<div class="tile"><span>Take-home pay</span><div>{d.v("net_pay", "below")}</div></div></div>
<h3 style="margin-top:44px">How the gross was made up</h3><table>{lines(d.extra["earnings"])}</table>
<h3>What came out</h3><table>{lines(d.extra["deductions"])}</table>
</div>
{d.said("left:52px;right:52px;bottom:58px;font-size:12px;color:#555;border-top:1px solid #ccc;padding-top:6px")}"""
    return [page("p4", inner)]


# ---------------------------------------------------------------- invoices

INVOICE_CSS = """
.i1{padding:54px 56px;font:14px/1.45 Helvetica,Arial,sans-serif}
.i1 th{border-bottom:2px solid #111;padding:7px 4px;font-size:12px;color:#555;text-transform:uppercase}.i1 td{padding:9px 4px;border-bottom:1px solid #ddd}
.i2{padding:46px 50px;font:15px/1.4 "Times New Roman",Times,serif}
.i2 .items th,.i2 .items td{border:1px solid #222;padding:6px 8px}.i2 .items th{background:#e9e9e9}
.i3{font:14px/1.45 "Trebuchet MS",sans-serif}
.i3 .side{position:absolute;left:0;top:0;bottom:0;width:22px;background:#b8531f}
.i3 .body{padding:52px 50px 0 66px}.i3 th{background:#fbeee6;padding:8px;font-size:12.5px;color:#8a3b12}.i3 td{padding:9px 8px;border-bottom:1px solid #eee}
.i4{padding:52px 58px;font:14.5px/1.45 "American Typewriter","Courier New",serif}
.i4 th{border-top:1px solid #000;border-bottom:1px solid #000;padding:6px 4px;font-weight:600}.i4 td{padding:7px 4px;border-bottom:1px dotted #777}
"""


def item_rows(d, order, classes):
    return "".join("<tr>" + "".join(f'<td class="{classes[c]}">{esc(r[c]) if c == "item" else money_cell(r, c)}</td>' for c in order) + "</tr>"
                   for r in d.rows)


CLASSES = {"item": "", "quantity": "c", "unit_price": "r", "line_total": "r"}


def invoice1(d):
    meta = "".join(f'<tr><td style="border:0;padding:2px 14px 2px 0;color:#666">{label}</td><td style="border:0;padding:2px 0" class="r">{d.v(column, "left")}</td></tr>'
                   for label, column in (("Invoice number", "invoice_number"), ("Invoice date", "invoice_date"), ("Due date", "due_date")) if d.has(column))
    total = lambda label, column, side="left", bold="": (
        f'<tr><td style="{bold}">{label}</td><td class="r" style="{bold}">{d.v(column, side)}</td></tr>' if d.has(column) else "")
    inner = f"""
<div style="display:flex;justify-content:space-between;gap:30px"><div style="max-width:380px"><div style="font-size:23px;font-weight:700">{d.v("supplier", wrap=True)}</div>
<div style="color:#666">{esc(d.extra["from"])}</div></div>
<div style="font-size:40px;font-weight:700;color:#2b4b8c">INVOICE</div></div>
<div style="display:flex;justify-content:space-between;margin:34px 0 28px;gap:30px">
<div style="max-width:320px"><div style="font-size:12px;color:#666;text-transform:uppercase">Billed to</div><div style="font-weight:700">{d.v("customer", wrap=True)}</div><div>{esc(d.extra["to"])}</div></div>
<table style="width:290px">{meta}</table></div>
<table><tr><th>Description</th><th class="c" style="width:70px">Qty</th><th class="r" style="width:120px">Unit price</th><th class="r" style="width:130px">Amount</th></tr>
{item_rows(d, ("item", "quantity", "unit_price", "line_total"), CLASSES)}</table>
<table style="width:300px;margin:16px 0 0 auto">{total("Subtotal", "subtotal")}{total("Sales tax", "tax")}{total("Total due", "total", bold="font-weight:700;font-size:18px;border-bottom:3px solid #2b4b8c")}</table>
<p style="margin-top:40px;font-size:13px;color:#555">Please quote the invoice number with your payment. Thank you for your business.</p>
{d.said("left:56px;right:56px;bottom:58px;font-size:12px;color:#444")}"""
    return [page("i1", inner)]


def invoice2(d):
    pair = lambda label, column, side="left": (f'<tr><td style="padding:1px 12px 1px 0">{label}</td><td class="r"><b>{d.v(column, side)}</b></td></tr>' if d.has(column) else "")
    total = lambda label, column, extra="": (f'<tr><td>{label}</td><td class="r" style="{extra}">{d.v(column, "left")}</td></tr>' if d.has(column) else "")
    inner = f"""
<div class="c" style="border-bottom:3px double #000;padding-bottom:10px"><div style="font-size:28px;font-weight:700">{d.v("supplier", wrap=True)}</div>
<div style="font-size:13.5px">{esc(d.extra["from"])}</div></div>
<div style="display:flex;justify-content:space-between;margin:20px 0;gap:24px">
<div style="border:1px solid #222;padding:8px 12px;width:360px"><div style="font-size:12px">SOLD TO</div><b>{d.v("customer", wrap=True)}</b><br>{esc(d.extra["to"])}</div>
<table style="width:240px">{pair("Inv. No.", "invoice_number")}{pair("Date", "invoice_date")}{pair("Payable by", "due_date")}</table></div>
<table class="items"><tr><th style="width:64px">Qty</th><th>Particulars</th><th class="r" style="width:108px">Price each</th><th class="r" style="width:118px">Extension</th></tr>
{item_rows(d, ("quantity", "item", "unit_price", "line_total"), CLASSES)}</table>
<table style="width:270px;margin:12px 0 0 auto">{total("Goods", "subtotal")}{total("Tax", "tax")}{total("<b>AMOUNT DUE (USD)</b>", "total", "font-weight:700;font-size:19px;border-top:1px solid #000;border-bottom:3px double #000")}</table>
<p style="margin-top:44px;font-size:13.5px">Terms: net. Goods remain ours until paid for. E. &amp; O.E.</p>
{d.said("left:50px;right:50px;bottom:56px;font-size:13px;font-style:italic")}"""
    return [page("i2", inner)]


def invoice3(d):
    fact = lambda label, column, side="above": (f'<div style="flex:1;border-left:3px solid #b8531f;padding-left:10px"><div style="font-size:11.5px;color:#8a3b12">{label}</div><div style="font-size:16px">{d.v(column, side)}</div></div>' if d.has(column) else "")
    total = lambda label, column, style="": (f'<tr><td style="border:0;padding:4px 8px;{style}">{label}</td><td class="r" style="border:0;padding:4px 8px;{style}">{d.v(column, "left")}</td></tr>' if d.has(column) else "")
    inner = f"""
<div class="side"></div><div class="body">
<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:30px"><div><div style="font-size:32px;font-weight:700">Invoice</div></div>
<div style="text-align:right;max-width:400px"><b style="font-size:18px;color:#b8531f">{d.v("supplier", wrap=True)}</b><br>{esc(d.extra["from"])}</div></div>
<div style="margin:26px 0 22px"><div style="font-size:11.5px;color:#8a3b12">BILL TO</div><div style="font-size:18px">{d.v("customer", wrap=True)}</div><div style="color:#555">{esc(d.extra["to"])}</div></div>
<div style="display:flex;gap:18px;margin-bottom:30px">{fact("Reference", "invoice_number")}{fact("Issued", "invoice_date")}{fact("Payment due", "due_date", "below")}</div>
<table><tr><th style="width:56px" class="c">Qty</th><th>Item</th><th class="r" style="width:112px">Rate</th><th class="r" style="width:120px">Line total</th></tr>
{item_rows(d, ("quantity", "item", "unit_price", "line_total"), CLASSES)}</table>
<table style="width:310px;margin:14px 0 0 auto">{total("Net of tax", "subtotal")}{total("Tax", "tax")}{total("Balance to pay", "total", "font-weight:700;font-size:19px;background:#fbeee6")}</table>
<p style="margin-top:36px;color:#555">Pay by bank transfer within the terms shown. Questions? Reply to the email this came with.</p>
</div>
{d.said("left:66px;right:50px;bottom:58px;font-size:12px;color:#444;background:#f4f4f4;padding:6px 10px")}"""
    return [page("i3", inner)]


def invoice4(d):
    # The reference is set in a face whose letter O and figure zero differ: the typewriter face draws them alike.
    face = lambda column: ' style="font-family:Helvetica,Arial,sans-serif"' if column == "invoice_number" else ""
    meta = "<br>".join(f'{label}: <span{face(column)}>{d.v(column)}</span>' for label, column in (("Our ref", "invoice_number"), ("Dated", "invoice_date"), ("Settle by", "due_date")) if d.has(column))
    total = lambda label, column, style="": (f'<div style="display:flex;justify-content:flex-end;gap:30px;{style}"><span>{label}</span><span style="width:130px;text-align:right">{d.v(column, "left")}</span></div>' if d.has(column) else "")
    inner = f"""
<div style="font-size:26px;max-width:600px">{d.v("supplier", wrap=True)}</div><div>{esc(d.extra["from"])}</div>
<div style="margin:30px 0 22px;display:flex;justify-content:space-between;gap:30px"><div style="max-width:360px">Invoice for:<br><span style="font-size:18px">{d.v("customer", wrap=True)}</span><br>{esc(d.extra["to"])}</div>
<div style="text-align:right">{meta}</div></div>
<table><tr><th>Work and goods</th><th class="r" style="width:100px">Price</th><th class="c" style="width:70px">No.</th><th class="r" style="width:118px">Sum</th></tr>
{item_rows(d, ("item", "unit_price", "quantity", "line_total"), CLASSES)}</table>
<div style="margin-top:16px">{total("Before tax", "subtotal")}{total("Tax added", "tax")}{total("To pay, US$", "total", "font-size:20px;margin-top:8px")}</div>
<p style="margin-top:44px">Many thanks. We are a small shop and prompt payment helps.</p>
{d.said("left:58px;right:58px;bottom:56px;font-size:12.5px")}"""
    return [page("i4", inner)]


# ---------------------------------------------------------------- pages of no known type

OTHER_CSS = """
.o{padding:56px 60px;font:14.5px/1.5 Arial,Helvetica,sans-serif}
.o th{border-bottom:2px solid #222;padding:7px 4px}.o td{padding:9px 4px;border-bottom:1px solid #ccc}
.om{padding:70px 80px;font:15.5px/1.6 Georgia,serif}.om h3{margin:22px 0 4px;font-size:16px}.om li{margin-left:20px}
"""


def delivery_note(x):
    body = "".join(f'<tr><td>{esc(a)}</td><td class="c">{b}</td><td class="c">{c}</td></tr>' for a, b, c in x["items"])
    return page("o", f"""<div style="display:flex;justify-content:space-between"><b style="font-size:22px">{esc(x["from"])}</b><span style="font-size:28px">DELIVERY NOTE</span></div>
<p style="margin:18px 0">Deliver to: <b>{esc(x["to"])}</b><br>Note no. {x["number"]}<br>Sent out {x["date"]}</p>
<table><tr><th>Goods</th><th class="c">Ordered</th><th class="c">Delivered</th></tr>{body}</table>
<p style="margin-top:30px">No prices are shown on this note. Please check the goods and report shortages within two days.</p>
<p style="margin-top:50px">Received by (print name): ______________________</p><p style="margin-top:30px">Signature: ______________________</p>""")


def quotation(x):
    body = "".join(f'<tr><td>{esc(a)}</td><td class="c">{b}</td><td class="r">{c}</td><td class="r">{e}</td></tr>' for a, b, c, e in x["items"])
    return page("o", f"""<div style="font-size:30px;font-weight:700;color:#205a7a">Quotation</div><b style="font-size:18px">{esc(x["from"])}</b>
<p style="margin:18px 0">Prepared for {esc(x["to"])}<br>Quote {x["number"]} &middot; {x["date"]}<br>Prices held until {x["until"]}</p>
<table><tr><th>Proposed work</th><th class="c">Qty</th><th class="r">Each</th><th class="r">Estimate</th></tr>{body}</table>
<p class="r" style="font-size:18px;margin-top:14px">Estimated total: <b>{x["total"]}</b></p>
<p style="margin-top:30px">This is an offer, not a bill. Nothing is owed unless you accept it in writing.</p>
<p style="margin-top:50px">Accepted by: ______________________ &nbsp; Date: ______________</p>""")


def meeting_note(x):
    points = "".join(f"<li>{esc(p)}</li>" for p in x["points"])
    actions = "".join(f"<li>{esc(p)}</li>" for p in x["actions"])
    return page("om", f"""<h1 style="font-size:24px">{esc(x["from"])}: team meeting</h1><p>{x["date"]} &middot; Present: {esc(x["present"])}</p>
<h3>What we talked about</h3><ul>{points}</ul><h3>Who does what</h3><ul>{actions}</ul>
<p style="margin-top:28px">Next meeting in two weeks, same time. Tea is Jovan's turn.</p>""")


LAYOUTS = {"application_form": [form1, form2, form3, form4], "bank_statement": [bank1, bank2, bank3, bank4],
           "payslip": [pay1, pay2, pay3, pay4], "invoice": [invoice1, invoice2, invoice3, invoice4]}
OTHERS = {"delivery_note": delivery_note, "quotation": quotation, "meeting_note": meeting_note}


def source(pages):
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{BASE}{FORM_CSS}{BANK_CSS}{PAY_CSS}{INVOICE_CSS}{OTHER_CSS}'
            f'</style></head><body>{"".join(pages)}</body></html>')
