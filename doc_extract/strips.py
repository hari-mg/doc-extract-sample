"""The strip of a page shown on the review screen (DESIGN.md): cut around the marked value from the page's picture, so it
works on a scan as well as a PDF. Print that an edge would cut is covered with the page's own paper.
A phone's strip is narrower than the page: a label too far from its value to fit beside it is brought next to it by
taking out the blank between them.
"""
import io

from PIL import Image, ImageDraw

DARKER = 40      # how much darker than the paper counts as print
TALL = 0.17      # a strip's height, as a share of the page's width
NEAR = 0.13      # and the close cut's, which is shown larger
PHONE = 0.62     # the widest a phone's strip is, as a share of the page's width
SPACE = 0.012    # a gap this narrow, as a share of the page's width, lies inside a word
PHRASE = 0.03    # and this narrow, between the words of one label or line
RULE = 0.008     # print no taller than this share of the page is a drawn line, not words


class _Page:
    def __init__(self, picture):
        self.image = Image.open(io.BytesIO(picture)).convert("RGB")
        self.wide, self.high = self.image.size
        grey = self.image.convert("L")
        counts = grey.histogram()
        paper = counts.index(max(counts))
        self.ink = grey.point(lambda v: 255 if v < paper - DARKER else 0)
        self.paper = max(self.image.resize((100, 140), Image.NEAREST).getcolors(14000))[1]
        found = self.ink.getbbox() or (0, 0, self.wide, self.high)
        pad = round(self.wide * 0.02)
        self.left, self.right = max(0, found[0] - pad), min(self.wide, found[2] + pad)

    def runs(self, box, down=True):
        """Stretches of rows (or, with down False, columns) of box that hold print."""
        x0, y0, x1, y1 = box
        out, start = [], None
        for at in range(y0, y1) if down else range(x0, x1):
            inked = self.ink.crop((x0, at, x1, at + 1) if down else (at, y0, at + 1, y1)).getbbox() is not None
            if inked and start is None:
                start = at
            elif not inked and start is not None:
                out.append((start, at))
                start = None
        if start is not None:
            out.append((start, y1 if down else x1))
        return out

    def lanes(self, box, space=SPACE):
        """The columns of box that hold print, joined where only a space lies between."""
        gap, out = self.wide * space, []
        for a, b in self.runs(box, down=False):
            if out and a - out[-1][1] <= gap:
                out[-1] = (out[-1][0], b)
            else:
                out.append((a, b))
        return out


def head_above(picture, top):
    """The line of print just above a height on the page, such as a table's column names. Drawn lines are passed over."""
    page = _Page(picture)
    top = round(top * page.high)
    for a, b in reversed(page.runs((page.left, max(0, top - round(page.high * 0.12)), page.right, max(0, top - 2)))):
        if b - a > page.high * RULE:
            found = page.ink.crop((page.left, a, page.right, b)).getbbox()
            return [(page.left + found[0]) / page.wide, a / page.high, (page.left + found[2]) / page.wide, b / page.high]
    return None


def _span(page, value):
    """The rows of the page a strip holds, the marked value in the middle."""
    high = min(page.high, round(max(page.wide * page.tall, (value[3] - value[1]) * 1.6)))
    top = max(0, min(page.high - high, round((value[1] + value[3]) / 2 - high / 2)))
    return top, top + high


def _body(page, x0, x1, value, head):
    """The part of the page from x0 to x1 that a strip shows, with what an edge cuts covered."""
    bx0, by0, bx1, by1 = value
    top, bottom = _span(page, value)
    high = bottom - top
    sheet = _without_cut_words(page, x0, x1, min(top, round(head[1] * page.high) - 4) if head else top, bottom, value)
    body = sheet.crop((x0, top, x1, bottom))
    draw = ImageDraw.Draw(body)
    # Cover what an edge cuts, one column of print at a time, and never the marked value.
    for a, b in page.lanes((x0, top, x1, bottom)):
        for y0, y1 in page.runs((a, max(0, top - round(page.wide * TALL)), b, min(page.high, bottom + round(page.wide * TALL)))):
            cut = y0 < top < y1 or y0 < bottom < y1
            if cut and not (y1 > by0 and y0 < by1 and b > bx0 and a < bx1):
                draw.rectangle([a - x0 - 3, max(y0, top) - top - 3, b - x0 + 2, min(y1, bottom) - top + 2], fill=page.paper)
    if not head:
        _without_orphan_lines(page, draw, x0, x1, top, by0)
    above = 0
    if head and round(head[3] * page.high) <= top + 2:
        a, b = max(0, round(head[1] * page.high) - 4), min(top, round(head[3] * page.high) + 4)
        if b > a:
            above = b - a
            joined = Image.new("RGB", (x1 - x0, above + high), page.paper)
            joined.paste(sheet.crop((x0, a, x1, b)), (0, 0))
            joined.paste(body, (0, above))
            body = joined
    return body, top, above


def _without_orphan_lines(page, draw, x0, x1, top, value):
    """A drawn line at the top of a strip whose words are above it, out of the strip, reads as an empty row."""
    reach = round(page.wide * 0.05)
    for a, b in page.runs((x0, max(0, top - reach), x1, value)):
        if a < top:  # words the edge cuts: covered already
            continue
        if b - a > page.high * RULE or a - reach >= top:  # words that are whole, or too far down to be left behind
            return
        if page.ink.crop((page.left, max(0, a - reach), page.right, top)).getbbox():
            draw.rectangle([0, a - top - 2, x1 - x0, b - top + 1], fill=page.paper)


def _packed(body, box):
    out = io.BytesIO()
    body.save(out, "PNG")
    return {"picture": out.getvalue(), "width": body.width, "height": body.height, "box": [round(v, 5) for v in box] if box else None}


def _strip(page, x0, x1, value, head):
    bx0, by0, bx1, by1 = value
    if bx0 >= x0 and bx1 <= x1 and bx1 - bx0 > (x1 - x0) * 0.9:  # a mark that fills the cut needs room to be drawn in
        more = round((x1 - x0) * 0.05)
        x0, x1 = max(0, min(x0, bx0 - more)), min(page.wide, max(x1, bx1 + more))
    body, top, above = _body(page, x0, x1, value, head)
    inside = bx0 >= x0 and bx1 <= x1
    row = bx1 - bx0 > x1 - x0 and min(bx1, x1) - max(bx0, x0) > page.wide * 0.05  # a whole row is wider than a cut
    edge = round((x1 - x0) * 0.04) if row else 0  # each cut marks its part, and the drawn mark stays inside the cut
    left, right = (max(bx0, x0 + edge), min(bx1, x1 - edge)) if row else (bx0, bx1)
    box = [(left - x0) / body.width, (by0 - top + above) / body.height, (right - x0) / body.width, (by1 - top + above) / body.height]
    return _packed(body, box if inside or row else None)


def _columns(page, value, end, start):
    """Where the label's column ends and the value's begins, so that the lines above and below them stay whole."""
    top, bottom = _span(page, value)
    pad = round(page.wide * 0.02)
    for a, b in page.runs((page.left, top, page.right, bottom)):
        for la, lb in page.lanes((page.left, a, page.right, b), PHRASE):
            if la < end < lb + pad and lb + pad < value[0] - pad:
                end = lb + pad
            if lb > value[0] and value[0] - pad > la - pad > end:
                start = min(start, la - pad)
    return end, start


def _joined(page, left, right, value, wide):
    """The label's column and the value's side by side. Between them each line of the page has its usual colour in what
    is taken out, so paper stays paper and a drawn line runs on."""
    one, top, _ = _body(page, left[0], left[1], value, None)
    two, _, _ = _body(page, right[0], right[1], value, None)
    gap = max(round(page.wide * 0.04), wide - one.width - two.width)
    body = Image.new("RGB", (one.width + gap + two.width, one.height), page.paper)
    body.paste(one, (0, 0))
    body.paste(two, (one.width + gap, 0))
    out = page.image.crop((left[1], top, right[0], top + one.height))
    for y in range(out.height):
        row = sorted(out.crop((0, y, out.width, y + 1)).get_flattened_data(), key=sum)
        body.paste(row[len(row) // 2], (one.width, y, one.width + gap, y + 1))
    at = one.width + gap - right[0]
    box = [(value[0] + at) / body.width, (value[1] - top) / body.height, (value[2] + at) / body.width, (value[3] - top) / body.height]
    return _packed(body, box)


def _without_cut_words(page, x0, x1, top, bottom, value):
    """The page with the words a side edge would cut painted out: a strip shows a word whole or not at all."""
    sheet = page.image.copy()
    draw = ImageDraw.Draw(sheet)
    vx0, vy0, vx1, vy1 = value
    for a, b in page.runs((page.left, max(0, top), page.right, min(page.high, bottom))):
        if not page.high * RULE < b - a <= page.wide * TALL / 2:  # a drawn line, or a drawing: not a line of words
            continue
        for la, lb in page.lanes((page.left, a, page.right, b), PHRASE):
            if (la < x0 < lb or la < x1 < lb) and not (lb > vx0 and la < vx1 and b > vy0 and a < vy1):
                draw.rectangle([la - 3, a - 3, lb + 2, b + 2], fill=page.paper)  # with its faint fringe
    return sheet


def _whole_words(page, x0, x1, value):
    """Move a side edge that falls inside print out of it, towards the middle of the strip."""
    band = (page.left, max(0, value[1] - 4), page.right, min(page.high, value[3] + 4))
    for a, b in page.lanes(band):
        if a < x1 < b:
            x1 = max(x0 + 1, a - 4)
        if a < x0 < b:
            x0 = min(x1 - 1, b + 4)
    return x0, x1


def cut(picture, box, head=None, narrow=False):
    """One strip, or for a phone's table row two, so that no figure is off the edge. box and head are shares of the page."""
    page = _Page(picture)
    page.tall = NEAR if narrow else TALL
    value = [round(box[0] * page.wide), round(box[1] * page.high), round(box[2] * page.wide), round(box[3] * page.high)]
    pad, least = round(page.wide * 0.02), round(page.wide * 0.6)
    x0, x1 = min(page.left, max(0, value[0] - pad)), max(page.right, min(page.wide, value[2] + pad))
    if x1 - x0 < least:
        x0 = max(0, min(page.wide - least, (x0 + x1 - least) // 2))
        x1 = x0 + least
    if not narrow:
        return [_strip(page, x0, x1, value, head)]
    most = round(page.wide * PHONE)
    if x1 - x0 <= most:
        return [_strip(page, x0, x1, value, head)]
    if head:  # a table row: its names at the left and its figures at the right
        part = min(most, round((x1 - x0) * 0.62))
        sides = [_whole_words(page, x0, x0 + part, value), _whole_words(page, x1 - part, x1, value)]
        return [_strip(page, a, b, value, head) for a, b in sides]
    # One value: it, and as much of its own line to the left as fits, so that its label is with it.
    band = (page.left, max(0, value[1] - 4), value[0], min(page.high, value[3] + 4))
    words = page.lanes(band, PHRASE)
    right = min(page.wide, value[2] + pad)
    wide = round(page.wide * 0.5)
    if words and value[2] + pad - words[-1][0] > most - pad:  # its label is too far off to fit beside it
        start, end = words[-1]
        ends, begins = _columns(page, value, min(end + pad, value[0] - pad), value[0] - pad)
        part, figure = (max(0, start - pad), ends), (begins, right)
        if part[1] < figure[0] and part[1] - part[0] + figure[1] - figure[0] + page.wide * 0.04 <= most:
            return [_joined(page, part, figure, value, most)]
        each = min(most, max(wide, end - start + 2 * pad, value[2] - value[0] + 2 * pad))
        label = max(0, min(page.wide - each, start - pad))
        return [_strip(page, label, label + each, value, None), _strip(page, max(0, right - each), right, value, None)]
    left = min([a for a, _ in words if value[2] + pad - a <= most - pad] or [value[0]]) - pad
    if right - left < wide:
        left = right - wide
    return [_strip(page, max(0, left), right, value, head)]
