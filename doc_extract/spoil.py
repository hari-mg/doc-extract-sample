"""Spoils one of our own pages for Try a hard page (SPEC section 7). The server makes the picture from a page number and
a setting, and takes no picture from a visitor. The demo's pages draw the same blur for the preview."""
import json
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

GLYPHS = Path(__file__).resolve().parents[1] / "examples" / "files" / "hard"
MOST_TILT = 10  # degrees either way

# None, Light, Medium, Strong: in dots of a page 800 dots wide. Set so that the page check (quality.py) passes Light
# and Medium, where single values may still be misread, and flags the whole page at Strong.
BLUR = (0, 0.8, 1.2, 3)


def blur(image, step):
    if type(step) is not int or not 0 <= step < len(BLUR):
        raise ValueError(f"not a blur step: {step!r}")
    return image.filter(ImageFilter.GaussianBlur(BLUR[step] * image.width / 800)) if step else image


def smudge(image, box):
    """A blot over the number printed at box, which is [left, top, right, bottom] as shares of the page."""
    unit = image.width / 800
    left, top, right, bottom = (share * side for share, side in zip(box, (image.width, image.height) * 2))
    tall = bottom - top
    mask = Image.new("L", image.size)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((left - 7 * unit, top - 6 * unit, right + 7 * unit, bottom + 6 * unit),
                           radius=min(tall / 2 + 6 * unit, 18 * unit), fill=255)
    middle = left + (right - left) * 0.4  # a heavier patch off centre, so that it reads as ink and not as a black bar
    draw.ellipse((middle - (right - left) * 0.3, top - 9 * unit, middle + (right - left) * 0.3, bottom + 8 * unit), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(1.4 * unit))
    out = image.convert("RGB")
    out.paste((43, 43, 43), mask=mask)
    return out


def tilt(image, degrees):
    """Turned as the preview turns it: a positive figure to the right. The page is made larger, so nothing is cut off."""
    if type(degrees) is not int or not -MOST_TILT <= degrees <= MOST_TILT:
        raise ValueError(f"not a tilt: {degrees!r}")
    if not degrees:
        return image
    return image.rotate(-degrees, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=image.getpixel((0, 0)))


@lru_cache(maxsize=1)
def glyphs():
    """{page: {column: where the amount is printed, and the digits printed in its face}}, from examples/make.py."""
    return json.loads((GLYPHS / "glyphs.json").read_text(encoding="utf-8"))


def width(at, text):
    """How wide text is when written with at's digits, in dots of the page."""
    return sum(at["glyphs"][c][1] - at["glyphs"][c][0] for c in text)


def change(image, at, text):
    """Another amount where one is printed, ending where the old one ended. at is one entry of glyphs()."""
    if not text or not all(character in at["glyphs"] for character in text):
        raise ValueError("an amount is digits, commas and a point")
    out = image.copy()
    paper = out.getpixel((max(0, round(at["left"]) - 2), round(at["top"])))
    ImageDraw.Draw(out).rectangle((round(at["left"]) - 1, round(at["top"]), round(at["right"]) + 1, round(at["bottom"])), fill=paper)
    with Image.open(GLYPHS / at["picture"]) as strip:
        strip = strip.convert("RGB")
        x = at["right"] - width(at, text)
        for character in text:
            start, end = at["glyphs"][character]
            out.paste(strip.crop((round(start), 0, round(end), strip.height)), (round(x), round(at["top"])))
            x += end - start
    return out
