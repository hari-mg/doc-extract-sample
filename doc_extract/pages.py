"""Take in and Prepare (SPEC section 3, steps 1 and 2): a PDF, PNG or JPG becomes pictures, and words with their places.

A file is opened in a process of its own, which is stopped when it takes too long. So a file made to hang or crash the
PDF engine stops nothing else, and the engine, which cannot do two things at once, never has to.
"""
import base64
import io
import json
import math
import re
import subprocess
import sys
import tomllib
import unicodedata
from pathlib import Path

from .values import MONEY

ROOT = Path(__file__).resolve().parents[1]
REASONS = ("empty", "type", "too_big", "too_many_pages", "locked", "broken", "too_slow")
_KINDS = ((b"\x89PNG\r\n\x1a\n", "PNG"), (b"\xff\xd8\xff", "JPEG"))


class Refused(ValueError):
    """The file cannot be read. code is one of REASONS; the words for it are in config/words.json."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def settings():
    with open(ROOT / "config" / "settings.toml", "rb") as handle:
        return tomllib.load(handle)["pages"]


def prepare(raw, limits=None):
    """The pages of one file, or Refused. What a page holds is in the first lines of tests/test_pages.py."""
    limits = settings() if limits is None else limits
    if not raw:
        raise Refused("empty")
    if len(raw) > limits["max_bytes"]:
        raise Refused("too_big")
    if _kind(raw) is None:
        raise Refused("type")
    start = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from doc_extract.pages import _work; _work()"
    try:
        run = subprocess.run([sys.executable, "-I", "-B", "-c", start], input=json.dumps(limits).encode() + b"\n" + raw,
                             capture_output=True, timeout=limits["max_seconds"], env={})
    except subprocess.TimeoutExpired:
        raise Refused("too_slow") from None
    if run.returncode < 0:  # the engine itself fell over
        raise Refused("broken")
    if run.returncode:
        raise RuntimeError(run.stderr.decode(errors="replace")[-2000:])
    found = json.loads(run.stdout)
    if "refused" in found:
        raise Refused(found["refused"])
    for page in found["pages"]:
        page["picture"] = base64.b64decode(page["picture"])
    return found


def source_of(prepared):
    """What check_document takes as source: the text of each digital page, None for a scan. A blank page has a text too:
    none, so nothing is found on it."""
    return {page["number"]: {"visible": page["visible"], "hidden": page["hidden"]} if page["digital"] or page["blank"] else None
            for page in prepared["pages"]}


def rows_of(page):
    """A digital page's seen words as a person reads them: what is level is one line, so a table row stays a row, and a
    column is set apart by a wider gap. The text the checks read keeps the PDF's own lines; this is only for showing."""
    rows = []
    for word in sorted((w for w in page["words"] if not w["hidden"]), key=lambda w: w["box"][1] + w["box"][3]):
        middle = (word["box"][1] + word["box"][3]) / 2
        if rows and rows[-1][0]["box"][1] < middle < rows[-1][0]["box"][3]:
            rows[-1].append(word)
        else:
            rows.append([word])
    def line(row):
        row = sorted(row, key=lambda w: w["box"][0])
        tall = max(w["box"][3] - w["box"][1] for w in row) * page["height"]
        gaps = [(word["box"][0] - before["box"][2]) * page["width"] for before, word in zip(row, row[1:])]
        return row[0]["text"] + "".join(("   " if gap > 1.2 * tall else " ") + word["text"] for gap, word in zip(gaps, row[1:]))

    return "\n".join(map(line, rows))


def poor_pages(prepared):
    return {page["number"] for page in prepared["pages"] if page["poor"]}


def _kind(raw):
    """What the file is, by its first bytes; its name proves nothing."""
    if b"%PDF-" in raw[:1024]:
        return "PDF"
    return next((name for start, name in _KINDS if raw.startswith(start)), None)


# ---- everything below runs in the process of its own

def _work():
    limits, raw = sys.stdin.buffer.read().split(b"\n", 1)
    limits = json.loads(limits)
    _limit_memory(limits)
    try:
        pages = _pdf_pages(raw, limits) if _kind(raw) == "PDF" else [_picture_page(raw, limits)]
        if all(page["blank"] for page in pages):
            raise Refused("empty")
        out = {"pages": [{"number": n, **page} for n, page in enumerate(pages, 1)]}
    except Refused as refused:
        out = {"refused": refused.code}
    except MemoryError:
        out = {"refused": "too_big"}
    sys.stdout.write(json.dumps(out))


def _limit_memory(limits):
    """A small file can ask for a great deal of memory. Linux can stop that; macOS has no working limit."""
    if sys.platform == "linux":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (limits["max_memory"], limits["max_memory"]))


def _page(image, words, visible, hidden, limits, dots=None):
    from .quality import is_blank, measure, poor
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=3)
    blank = not visible and is_blank(image)
    quality = None if visible or blank else measure(image, dots or max(image.size))
    return {"picture": base64.b64encode(out.getvalue()).decode(), "width": image.width, "height": image.height,
            "digital": bool(visible), "words": words, "visible": visible, "hidden": hidden, "quality": quality,
            "poor": poor(quality, limits) if quality else [], "blank": blank}


def _picture_page(raw, limits):
    from PIL import Image, ImageOps
    try:
        # Only these two: for some other kinds Pillow starts other programs.
        image = Image.open(io.BytesIO(raw), formats=("PNG", "JPEG"))
        if image.width * image.height > limits["max_pixels"]:
            raise Refused("too_big")
        image.load()
        try:
            image = ImageOps.exif_transpose(image)
        except Exception:  # the notes are damaged, not the picture; one left on its side is caught as tilted
            pass
        if image.mode.startswith("I"):  # sixteen bits a dot
            image = image.convert("I").point(lambda v: v * (1 / 256)).convert("L")
        if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
            image = image.convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
        image = image.convert("RGB")
    except (Refused, MemoryError):
        raise
    except Image.DecompressionBombError:
        raise Refused("too_big") from None
    except Exception:  # damage shows up as many kinds of error
        raise Refused("broken") from None
    image.thumbnail((limits["long_side"], limits["long_side"]))
    return _page(image, [], "", "", limits)


def _pdf_pages(raw, limits):
    import pypdfium2 as pdfium
    import pypdfium2.raw as engine
    try:
        document = pdfium.PdfDocument(raw)
    except pdfium.PdfiumError:
        locked = engine.FPDF_GetLastError() in (engine.FPDF_ERR_PASSWORD, engine.FPDF_ERR_SECURITY)
        raise Refused("locked" if locked else "broken") from None
    if len(document) == 0:
        raise Refused("empty")
    if len(document) > limits["max_pages"]:
        raise Refused("too_many_pages")
    try:
        document.init_forms()  # else a filled-in field with no stored picture of itself is not drawn
        return [_pdf_page(document, n, limits) for n in range(len(document))]
    except pdfium.PdfiumError:
        raise Refused("broken") from None


def _pdf_page(document, n, limits):
    import pypdfium2.raw as engine
    page = document[n]
    if engine.FPDFPage_GetAnnotCount(page) > 0:  # filled-in form fields become part of the page
        engine.FPDFPage_Flatten(page, engine.FLAT_NORMALDISPLAY)
        page.close()
        page = document[n]
    scale = min(4, (limits["long_side"] - 0.5) / max(page.get_size()))

    def draw(of):
        return of.render(scale=scale).to_pil().convert("RGB")

    image = draw(page)
    letters, dots = _letters(page, image.size), _scan_dots(page)
    if letters:
        only_text = document[n]
        _keep(engine, only_text, text=True)
        _keep(engine, page, text=False)
        without, only_text_picture = draw(page).convert("L"), draw(only_text).convert("L")
        only_text.close()
        _mark_hidden(letters, image.convert("L"), without, only_text_picture, limits)
        left_over = _left_over(letters, only_text_picture)
    page.close()
    lines = _lines(letters)
    if letters:
        _add_unread(lines, left_over, scale)
    seen, unseen = ([[w for w in line if bool(w[0]["hidden"]) is hidden] for line in lines] for hidden in (False, True))
    return _page(image, [w for line in seen + unseen for w in _words_out(line, image.size)], _text(seen), _text(unseen), limits, dots)


def _scan_dots(page):
    """How many dots the pictures on the page would have along its longer side, on average over the paper they cover; a
    scan may be cut into strips. None when there is no picture."""
    import pypdfium2.raw as engine
    dots = area = 0
    for item in page.get_objects(filter=[engine.FPDF_PAGEOBJ_IMAGE], max_depth=5):
        left, bottom, right, top = item.get_bounds()
        sides, across = (right - left, top - bottom), item.get_px_size()
        if min(sides) > 0:
            # a picture put in sideways has its sides the other way round, so the way that fits better counts
            fits = max(min(a / b for a, b in zip(turned, sides)) for turned in (across, across[::-1]))
            dots, area = dots + fits * sides[0] * sides[1], area + sides[0] * sides[1]
    return round(dots / area * max(page.get_size())) if area else None


# ---- letters, and which of them can be seen

UNREAD = "\ufffd"  # stands for something printed whose letter the file does not tell; the checks trust no figure beside it


def _letters(page, size):
    """Every letter with its place on the picture and along its line of writing. The engine's own spaces and line
    breaks are left out: they come from a guess at the layout that can go wrong for a whole page."""
    import ctypes
    import pypdfium2.raw as engine
    text, out, space = page.get_textpage(), [], False
    x, y, ix, iy = ctypes.c_double(), ctypes.c_double(), ctypes.c_int(), ctypes.c_int()
    colours, matrix = [ctypes.c_uint() for _ in range(4)], engine.FS_MATRIX()

    def on_picture(px, py):
        engine.FPDF_PageToDevice(page, 0, 0, size[0] * 64, size[1] * 64, 0, px, py, ix, iy)
        return ix.value / 64, iy.value / 64

    for n in range(text.count_chars()):
        code = engine.FPDFText_GetUnicode(text, n)
        letter = chr(code) if code < 0x110000 else UNREAD
        if engine.FPDFText_IsGenerated(text, n) == 1:
            continue
        left, bottom, right, top = text.get_charbox(n)
        if letter == "\xad" or engine.FPDFText_IsHyphen(text, n) == 1:
            letter = "-"
        elif letter.isspace() or unicodedata.category(letter) in ("Cc", "Cf"):
            space = True  # if it does print something, _add_unread finds that
            continue
        elif unicodedata.category(letter) in ("Co", "Cn", "Cs"):
            letter = UNREAD
        engine.FPDFText_GetCharOrigin(text, n, x, y)
        engine.FPDFText_GetMatrix(text, n, matrix)
        wide = text.get_charbox(n, loose=True)
        angle = math.atan2(matrix.b, matrix.a)
        across, up = math.cos(angle), math.sin(angle)
        corners = [cx * across + cy * up for cx in (wide[0], wide[2]) for cy in (wide[1], wide[3])]
        drawn = engine.FPDFText_GetTextObject(text, n)
        mode = engine.FPDFTextObj_GetTextRenderMode(drawn) if drawn else 0
        colour = engine.FPDFText_GetStrokeColor if mode in (1, 5) else engine.FPDFText_GetFillColor
        colour(text, n, *colours)
        here, there = on_picture(0, 0), on_picture(100 * across, 100 * up)
        run, fall = there[0] - here[0], there[1] - here[1]
        way = (0 if run > 0 else 2) if abs(run) >= abs(fall) else (1 if fall > 0 else 3)
        points = [on_picture(cx, cy) for cx in (left, right) for cy in (bottom, top)]
        box = (min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points))
        out.append({"text": letter, "space": space, "turn": round(math.degrees(angle)) % 360,
                    "size": engine.FPDFText_GetFontSize(text, n) * math.hypot(matrix.c, matrix.d) or 1.0,
                    "from": min(corners), "to": max(corners), "along": x.value * across + y.value * up, "line": y.value * across - x.value * up, "way": way, "box": box, "shape": box,
                    "run": ctypes.cast(drawn, ctypes.c_void_p).value if drawn else None, "joined": 0,
                    "colour": tuple(c.value for c in colours[:3]), "inked": mode not in (3, 7), "hidden": None})
        space = False
    text.close()
    _share_joined(out)
    return out


def _share_joined(letters):
    """One printed shape can stand for two or three letters, such as ffi: each gets its part of the place."""
    start = 0
    for n in range(1, len(letters) + 1):
        a = letters[start]
        if n < len(letters) and all(letters[n][key] == a[key] for key in ("run", "shape", "from")):
            continue
        count, wide, (left, top, right, bottom) = n - start, a["to"] - a["from"], a["shape"]
        for k, b in enumerate(letters[start:n] if count > 1 else ()):
            b.update({"from": a["from"] + wide * k / count, "to": a["from"] + wide * (k + 1) / count, "joined": start + 1,
                      "box": (left + (right - left) * k / count, top, left + (right - left) * (k + 1) / count, bottom)})
        start = n


def _keep(engine, page, text):
    """Leaves only the text on the page in memory, all in black, or everything but the text."""
    def clear(count, get, remove, holder, depth):
        for n in reversed(range(count(holder))):
            item = get(holder, n)
            kind = engine.FPDFPageObj_GetType(item)
            if kind == engine.FPDF_PAGEOBJ_FORM and depth < 20:
                clear(engine.FPDFFormObj_CountObjects, engine.FPDFFormObj_GetObject, engine.FPDFFormObj_RemoveObject, item, depth + 1)
            elif (kind == engine.FPDF_PAGEOBJ_TEXT) is not text:
                remove(holder, item)
            elif text:
                engine.FPDFPageObj_SetFillColor(item, 0, 0, 0, 255)
                engine.FPDFPageObj_SetStrokeColor(item, 0, 0, 0, 255)
    clear(engine.FPDFPage_CountObjects, engine.FPDFPage_GetObject, engine.FPDFPage_RemoveObject, page.raw, 0)


def _mark_hidden(letters, image, behind, only_text, limits):
    """Says for each letter why a person cannot see it, or None. A letter is seen when it changes how light the picture is
    where it stands, by enough, and over nearly all of its own shape. The pictures are in greys."""
    from PIL import ImageChops
    change, ink, least = ImageChops.difference(image, behind), ImageChops.invert(only_text), limits["least_contrast"]
    for a in letters:
        left, top, right, bottom = a["shape"]
        box = (math.floor(left), math.floor(top), max(math.ceil(right), math.floor(left) + 1), max(math.ceil(bottom), math.floor(top) + 1))
        if not a["inked"]:
            a["hidden"] = "no_ink"
        elif right <= 0 or bottom <= 0 or left >= image.width or top >= image.height:
            a["hidden"] = "off_page"
        elif a["size"] < limits["least_size"]:
            a["hidden"] = "tiny"
        else:
            low, high = behind.crop(box).getextrema()
            red, green, blue = a["colour"]
            light = (299 * red + 587 * green + 114 * blue) / 1000
            if max(abs(low - light), abs(high - light)) < least:
                a["hidden"] = "colour"
            elif _covered(change.crop(box), ink.crop(box), right - left, bottom - top, least):
                a["hidden"] = "covered"
    _mark_overlaps([a for a in letters if not a["hidden"]])
    for a in letters:  # the engine's places for slanted letters are too rough to say which belong together
        if not a["hidden"] and 5 < a["turn"] % 90 < 85:
            a["hidden"] = "slanted"


def _covered(change, ink, wide, high, least):
    from PIL import ImageChops
    most = change.getextrema()[1]
    if most < least:
        return True
    seen = change.point(lambda v: 255 if v >= 0.3 * most else 0)
    left, top, right, bottom = seen.getbbox()
    if right - left < 0.8 * wide - 1.5 or bottom - top < 0.8 * high - 1.5:  # cut away: its own shape is cut too
        return True
    own = ink.point(lambda v: 255 if v >= 128 else 0)
    lost = ImageChops.subtract(own, seen).histogram()[255]
    return lost > 0.15 * own.histogram()[255]


def _left_over(letters, only_text):
    """Printed text that no letter accounts for: a font can call a minus or a digit a space, or give it no letter at all."""
    from PIL import ImageDraw
    ink = only_text.point(lambda v: 255 if v < 128 else 0)
    draw, shapes = ImageDraw.Draw(ink), [a["shape"] for a in letters]
    for left, top, right, bottom in shapes:
        draw.rectangle((left - 1, top - 1, right + 1, bottom + 1), fill=0)
    for left, top, right, bottom in shapes:  # bold made by printing twice: the second print still touches the letter
        near = (math.floor(left - 3), math.floor(top - 3), math.ceil(right + 3), math.ceil(bottom + 3))
        if ink.crop(near).getbbox():
            by = 1 + 0.1 * (bottom - top)
            for x, y in ((left - 2, None), (right + 2, None), (None, top - 2), (None, bottom + 2)):
                band = (x - 1, top, x + 1, bottom) if y is None else (left, y - 1, right, y + 1)
                if ink.crop(tuple(round(v) for v in band)).histogram()[255] >= 0.25 * max(band[2] - band[0], band[3] - band[1]):
                    draw.rectangle((left - by, top - by, right + by, bottom + by), fill=0)
                    break
    return ink


def _add_unread(lines, left_over, scale):
    """Puts UNREAD where such print stands beside a word on its line."""
    if left_over.getbbox() is None:
        return
    for line in lines:
        shapes = [[pick(a["shape"][n] for a in word) for n, pick in enumerate((min, min, max, max))] for word in line]
        if not line:
            continue
        far, out = 12 * line[0][0]["size"] * scale, []
        turn = line[0][0]["way"]
        for n in range(len(line) + 1):
            one, two = shapes[n - 1] if n else None, shapes[n] if n < len(line) else None
            if _ink_between(left_over, one, two, turn, far):
                near = line[n][0] if two else line[n - 1][-1]
                at = near["from"] - 0.3 * near["size"] if two else near["to"] + 0.3 * near["size"]
                out.append([{**near, "text": UNREAD, "from": at, "to": at}])
            if two:
                out.append(line[n])
        line[:] = out


def _ink_between(left_over, one, two, way, far):
    """way: 0 to 3, the side of the picture the writing runs to: right, down, left, up."""
    if way in (2, 3):
        one, two = two, one
    low, high = (0, 2) if way in (0, 2) else (1, 3)  # along the line
    top, bottom = (1, 3) if way in (0, 2) else (0, 2)
    start = one[high] if one else two[low] - far
    end = two[low] if two else one[high] + far
    near = [s for s in (one, two) if s]
    box = [0, 0, 0, 0]
    box[low], box[high], box[top], box[bottom] = start, end, min(s[top] for s in near), max(s[bottom] for s in near)
    box = [max(0, math.floor(box[0])), max(0, math.floor(box[1])), min(left_over.width, math.ceil(box[2])), min(left_over.height, math.ceil(box[3]))]
    return box[0] < box[2] and box[1] < box[3] and left_over.crop(box).histogram()[255] >= 2


def _mark_overlaps(letters):
    """Two different letters in one place: no telling which one a person sees, so neither is trusted."""
    grid = {}
    for n, a in enumerate(letters):
        left, top, right, bottom = a["box"]
        for cell in {(int(cx) // 24, int(cy) // 24) for cx in (left, (left + right) / 2, right) for cy in (top, (top + bottom) / 2, bottom)}:
            grid.setdefault(cell, []).append(n)
    done = set()
    for near in grid.values():
        for i, m in enumerate(near):
            for n in near[i + 1:]:
                a, b = letters[m], letters[n]
                if (m, n) in done or _neighbours(a, b) or any(unicodedata.category(c["text"][0]) in ("Mn", "Sk", "Lm") for c in (a, b)):
                    continue
                done.add((m, n))
                wide = min(a["box"][2], b["box"][2]) - max(a["box"][0], b["box"][0])
                high = min(a["box"][3], b["box"][3]) - max(a["box"][1], b["box"][1])
                least = min(max(1, (c["box"][2] - c["box"][0]) * (c["box"][3] - c["box"][1])) for c in (a, b))
                if wide > 0 and high > 0 and wide * high > 0.5 * least and a["text"] != b["text"]:
                    a["hidden"] = b["hidden"] = "overlap"


def _neighbours(a, b):
    """Two letters of one piece of text that the font itself sets one after the other: in italics their places overlap."""
    steps = abs(a["along"] - b["along"]) / max(a["size"], b["size"])
    return a["run"] == b["run"] and abs(a["line"] - b["line"]) < 0.01 and steps > (0.3 if a["text"].isdigit() and b["text"].isdigit() else 0.15)


# ---- letters into words, words into lines, lines into text

_BEFORE = re.compile(rf"[-\u2010-\u2015\u2212\u02d7(+{UNREAD}]?\s*{MONEY}?\s*[-\u2010-\u2015\u2212\u02d7(+{UNREAD}]?")  # belongs to the figure after it
_AFTER = re.compile(rf"[-\u2010-\u2015\u2212\u02d7){UNREAD}]+|DR|Dr|dr|DB|CR|Cr|OD")  # belongs to the figure before it


def _lines(letters):
    """[[word]] from top to bottom, for each direction of writing. A word is a list of letters, all seen or all hidden."""
    lines = []
    for turn in sorted({a["turn"] for a in letters}):
        row = []
        for a in sorted((a for a in letters if a["turn"] == turn), key=lambda a: -a["line"]):
            if row and row[0]["line"] - a["line"] > 0.35 * min(row[0]["size"], a["size"]):
                lines.append(_line(row))
                row = []
            row.append(a)
        lines.append(_line(row))
    _join_raised_cents(lines)
    return lines


def _line(letters):
    """The words of one line. A word that touches a hidden letter is hidden whole: it would read as another, shorter figure.
    Each word hidden can touch the next, so this goes on until none is left."""
    letters = sorted(letters, key=lambda a: a["from"])
    while True:
        last = None
        for a in letters:
            if last and bool(a["hidden"]) != bool(last["hidden"]):
                gap, size = a["from"] - last["to"], max(a["size"], last["size"])
                # Two prints in one place make the engine drop letters there, and a figure can be set loosely: so look further.
                further = "overlap" in (a["hidden"], last["hidden"]) or _in_figure(a) and _in_figure(last)
                if gap <= 0.17 * size and not a["space"] or further and gap <= size:
                    (last if a["hidden"] else a)["touched"] = a["hidden"] or last["hidden"]
            if not last or a["to"] >= last["to"] or a["hidden"]:
                last = a
        words = _words([a for a in letters if not a["hidden"]])
        lost = [word for word in words if any(a.get("touched") for a in word)]
        if not lost:
            break
        for word in lost:
            why = next(a["touched"] for a in word if a.get("touched"))
            for a in word:
                a["hidden"] = why
    _mark_boxed(words)
    unseen = [a for a in letters if a["hidden"]]
    for why in sorted({a["hidden"] for a in unseen}):  # apart, so that a hidden text stays readable under another
        words += _words([a for a in unseen if a["hidden"] == why])
    return sorted(words, key=lambda word: word[0]["from"])


def _words(letters):
    """A gap says whether two letters are one word. Between two parts of a figure it must say so clearly, and the parts
    must be set alike: if not, UNREAD goes between them, so that neither the whole nor a part passes as the figure."""
    words, last = [], None
    for a in letters:
        gap, size = (a["from"] - last["to"], max(a["size"], last["size"])) if last else (0, 1)
        if last and a["text"] == last["text"] and abs(a["along"] - last["along"]) < 0.12 * size and abs(a["from"] - last["from"]) < 0.12 * size and not (a["joined"] and a["joined"] == last["joined"]):
            last["hidden"] = last["hidden"] and a["hidden"]
            last["touched"] = last.get("touched") or a.get("touched")
            continue  # bold made by printing twice
        # A swash capital's box reaches back over the space before it; its starting point does not.
        reach = max(gap, a["along"] - last["to"]) if last and not _in_figure(a) else gap
        if last and not a["space"] and reach <= 0.17 * size:
            alike = min(a["size"], last["size"]) > 0.88 * size and abs(a["line"] - last["line"]) < 0.08 * size
            if _in_figure(a) and _in_figure(last) and not (alike and (a["run"] == last["run"] or gap <= 0.04 * size)):
                words[-1].append({**last, "text": UNREAD})
            words[-1].append(a)
        else:
            words.append([a])
        last = a
    return words


def _in_figure(a):
    return a["text"].isdigit() or a["text"] in ".,"


def _mark_boxed(words):
    """Digits standing on their own side by side, as in the boxes of a form or in print set very wide, are parts of one
    figure as far as anyone can tell."""
    boxed = set()
    for n, (one, two) in enumerate(zip(words, words[1:])):
        if len(one) == len(two) == 1 and _in_figure(one[0]) and _in_figure(two[0]) and two[0]["from"] - one[0]["to"] < 2 * one[0]["size"]:
            boxed |= {n, n + 1}
    for n in boxed:
        words[n].append({**words[n][0], "text": UNREAD})


def _join_raised_cents(lines):
    """250 with a small raised 50 after it is not 250: the two are marked, so that neither passes. The point can be with
    either part, and the small one can hold more than digits."""
    figures = [word for line in lines for word in line if any(a["text"].isdigit() for a in word)]
    for word in figures:
        a = word[-1]
        if not _in_figure(a) or re.search(r"[.,]\d\d$", _spell(word)):
            continue
        for small in figures:
            b = small[0]
            if b["turn"] == a["turn"] and b["size"] < 0.88 * a["size"] \
                    and -0.1 * a["size"] < b["from"] - a["to"] < 0.3 * a["size"] and 0 < b["line"] - a["line"] < a["size"]:
                word.append({**b, "text": UNREAD})
                small.insert(0, {**b, "text": UNREAD})
                break


def _between(a, b):
    """Two spaces between two figures in columns of their own, so that 8 beside 124.50 does not read as 8 124.50.
    No space is wider than a digit, so a gap that is wider is not a space."""
    digit = max(a["to"] - a["from"], b["to"] - b["from"])
    apart = a["text"][-1].isdigit() and b["text"].isdigit() and a["run"] != b["run"] and b["from"] - a["to"] > 1.15 * digit
    return "  " if apart else " "


def _spell(word):
    return "".join(a["text"] for a in word)


def _text(lines):
    """The words in reading order, one line a line. Text far apart on one line is kept apart, so that a sentence that
    wraps inside its column stays whole; a sign or currency far from its figure is not, because it changes the figure."""
    blocks = []
    for line in filter(None, lines):
        parts = []
        for word in line:
            last = parts[-1][-1] if parts else None
            far = last is not None and word[0]["from"] - last[-1]["to"] > max(word[0]["size"], last[-1]["size"])
            if last is None or far and not _BEFORE.fullmatch(" ".join(map(_spell, parts[-1]))) and not _BEFORE.fullmatch(_spell(last)) \
                    and not _AFTER.fullmatch(_spell(word)):
                parts.append([word])
            else:
                parts[-1].append(word)
        for part in parts:
            a = part[0][0]
            above = next((b for b in blocks if b["turn"] == a["turn"] and abs(b["from"] - a["from"]) < 0.4 * a["size"]
                          and 0 < b["line"] - a["line"] < 1.6 * a["size"] and 0.8 < b["size"] / a["size"] < 1.25), None)
            if above is None:
                above = {"lines": []}
                blocks.append(above)
            above.update({key: a[key] for key in ("turn", "from", "line", "size")})
            above["lines"].append(_spell(part[0]) + "".join(_between(one[-1], two[0]) + _spell(two) for one, two in zip(part, part[1:])))
    return "\n".join("\n".join(block["lines"]) for block in blocks)


def _words_out(line, size):
    return [{"text": _spell(word), "hidden": word[0]["hidden"],
             "box": [round(pick(a["box"][n] for a in word) / size[n % 2], 5) for n, pick in enumerate((min, min, max, max))]}
            for word in line]
