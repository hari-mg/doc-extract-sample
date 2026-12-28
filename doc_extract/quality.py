"""How well a scanned page can be read (SPEC section 5, Page quality). Measures only; the limits are in the settings file."""
import math

from PIL import Image, ImageChops, ImageFilter, ImageStat

LONG_SIDE = 1400  # every page is measured at one size


def is_blank(image):
    """Evenly one shade. A very dark or very faint page is not blank: it is measured, and flagged."""
    low, high = image.convert("L").getextrema()
    return high - low < 12


def measure(image, dots=None):
    grey = image.convert("L")
    scale = LONG_SIDE / max(grey.size)
    grey = grey.resize([max(1, round(side * scale)) for side in grey.size], Image.Resampling.BICUBIC)
    sharp, light, darkest = _sharp(grey), _light(grey), _print(grey)
    return {"sharp": round(sharp, 3), "light": round(light, 3), "print": round(darkest, 3), "tilt": _tilt(grey), "dots": dots or max(image.size)}


def poor(quality, limits):
    blurred = quality["sharp"] < limits["least_sharp"]  # which makes print faint as well
    return [code for code, bad in (("small", quality["dots"] < limits["least_dots"]), ("faint", not blurred and quality["print"] < limits["least_print"]), ("blurred", blurred), ("dark", quality["light"] < limits["least_light"]),
                                   ("tilted", abs(quality["tilt"]) > limits["most_tilt"])) if bad]


def _sharp(grey):
    """How steep the strongest edges are, 0 to 1: the biggest step over two dots, as a part of the full step from paper
    to ink around it. Only strong edges count, less the grain on bare paper, so grain does not pass for detail. The page is measured in
    parts and one of its worst parts counts, because a photo is often blurred on one side only."""
    grey = grey.filter(ImageFilter.GaussianBlur(0.7))
    around = ImageChops.subtract(_spread(grey, ImageFilter.MaxFilter(3)), _spread(grey, ImageFilter.MinFilter(3)))
    step = ImageChops.lighter(ImageChops.difference(grey, ImageChops.offset(grey, 2, 0)), ImageChops.difference(grey, ImageChops.offset(grey, 0, 2)))
    step = _spread(step, ImageFilter.MaxFilter(3))
    grain, grain_step, parts = _brightest(around, 0.9), _brightest(step, 0.9), []  # at least a tenth of a page is bare paper
    for box in _parts(grey, 3, 6):
        near, steep = around.crop(box), step.crop(box)
        top = _brightest(near, 0.01)
        if top < max(30, 2.5 * grain):  # nothing printed on this part
            continue
        strong = near.point(lambda v: 255 if v >= 0.7 * top else 0)
        parts.append(max(0, ImageStat.Stat(steep, strong).mean[0] - grain_step) / (ImageStat.Stat(near, strong).mean[0] - grain))
    return min(1.0, sorted(parts)[len(parts) // 5]) if parts else 0.0


def _spread(image, by_three):
    """The brightest (or darkest) of the 9 by 9 dots around each dot; four small steps are much faster than one big one."""
    for _ in range(4):
        image = image.filter(by_three)
    return image


def _brightest(image, share):
    """The level that this share of the dots reaches."""
    counts, left, level = image.histogram(), image.width * image.height * share, 255
    while level and left > counts[level]:
        left -= counts[level]
        level -= 1
    return level


def _parts(image, across, down):
    across, down = min(across, image.width), min(down, image.height)  # a very thin page has fewer parts
    return [(x * image.width // across, y * image.height // down, (x + 1) * image.width // across, (y + 1) * image.height // down)
            for y in range(down) for x in range(across)]


def _light(grey):
    """How bright the paper is where the page is at its darkest, 0 to 1. One fifth is left out, for a dark heading."""
    levels = [_brightest(grey.crop(box), 0.1) for box in _parts(grey, 8, 8)]
    return sorted(levels)[len(levels) // 5] / 255


def _print(grey):
    """How much darker the print is than its paper, 0 to 1, where it is darkest."""
    grey = grey.filter(ImageFilter.GaussianBlur(0.7))
    paper = _brightest(grey, 0.5)
    darker = ImageChops.subtract(_spread(grey, ImageFilter.MaxFilter(3)), grey)
    return min(1.0, (_brightest(darker, 0.0002) - _brightest(darker, 0.5)) / paper) if paper else 0.0


def _tilt(grey):
    """Degrees the lines of text are turned, counter-clockwise: the angle at which the rows of the page stand out most.
    A page upside down looks the same as one the right way up."""
    small = grey.resize([max(1, side // 2) for side in grey.size], Image.Resampling.BOX)
    ink = ImageChops.subtract(small.filter(ImageFilter.MaxFilter(9)), small)

    def stands_out(angle):
        rows = list(ink.rotate(-angle, Image.Resampling.BILINEAR).resize((1, ink.height), Image.Resampling.BOX).tobytes())
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    best = max(range(-12, 13), key=stands_out)
    best = max((best + n / 4 for n in range(-3, 4)), key=stands_out)
    best = float(best) if stands_out(best) > 1.1 * stands_out(0) else 0.0
    wide = math.ceil(math.hypot(*ink.size))  # further round, on a square that no corner leaves
    square = Image.new("L", (wide, wide))
    square.paste(ink, ((wide - ink.width) // 2, (wide - ink.height) // 2))
    ink = square.resize((wide // 2, wide // 2), Image.Resampling.BOX)
    far = max((*range(-88, -12, 2), *range(14, 91, 2)), key=stands_out)
    return float(far) if stands_out(far) > 2 * stands_out(best) else best
