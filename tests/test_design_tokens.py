"""The look comes only from DESIGN.md. Run: python3 -m unittest discover -s tests -v"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def read_tokens(text):
    """The front matter as {'colors.light.ink': '#0B2320', ...}. Two-space indents, scalars only."""
    out, path = {}, []
    for line in text.split("---\n")[1].splitlines():
        m = re.match(r"( *)([\w-]+):\s*(.*)$", line)
        if not m:
            continue
        depth, key, value = len(m[1]) // 2, m[2], m[3].strip()
        path = path[:depth] + [key]
        if value:
            quoted = re.match(r"(['\"])(.*)\1$", value)
            out[".".join(path)] = quoted[2] if quoted else value
    return out


def luminance(hex_colour):
    parts = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def squash(value):
    return re.sub(r"\s+", "", value).lower().replace("'", '"')


def strays(css, tokens):
    """Everything in the css that DESIGN.md does not list."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    listed = lambda prefix: {squash(v) for k, v in tokens.items() if k.startswith(prefix)}
    colours, sizes, radii = listed("colors."), listed("typography.scale."), listed("rounded.")
    fonts = {squash(v) for k, v in tokens.items() if k.endswith("fontFamily")}
    times = {squash(v) for k, v in tokens.items() if k.endswith("duration")}
    firsts = {f.split(",")[0] for f in fonts}
    faces = re.findall(r"@font-face\s*\{(.*?)\}", css, re.S)
    css = re.sub(r"@font-face\s*\{.*?\}", "", css, flags=re.S)  # names one family to load, not a stack to show
    found = [f"colour {c}" for c in re.findall(r"#[0-9a-fA-F]{3,8}\b(?![^{}]*\{)", css) if c.lower() not in colours]
    found += [f"colour {c}" for c in re.findall(r"\b(?:rgb|hsl|oklch|lab|lch|color)a?\([^)]*\)", css)]
    for name, value in re.findall(r"([\w-]+)\s*:\s*([^;{}]+)", css):
        v = squash(value)
        if name.startswith("--") or v.startswith("var(") or v in {"inherit", "0", "none"}:
            if not name.startswith("--"):
                continue
        if name == "font":
            found.append("font shorthand")
        elif name == "font-family" and v not in fonts:
            found.append(f"font {value.strip()}")
        elif name == "font-size" and v not in sizes:
            found.append(f"size {value.strip()}")
        elif name.startswith("border") and name.endswith("radius") and v not in radii:
            found.append(f"radius {value.strip()}")
        elif name in {"mix-blend-mode", "box-shadow"}:
            found.append(name)
        elif re.match(r"(animation|transition)", name):
            found += [f"time {t}" for t in re.findall(r"(?<![\w.])\d*\.?\d+m?s\b", value) if t not in times]
    for face in faces:
        family = re.search(r"font-family\s*:\s*([^;}]+)", face)
        if not family or squash(family[1]) not in firsts:
            found.append(f"font face {family[1].strip() if family else 'with no family'}")
    return found


TEXT = (ROOT / "DESIGN.md").read_text()
TOKENS = read_tokens(TEXT)


class Contrast(unittest.TestCase):
    rows = re.findall(r"^\| ([\w-]+) on ([\w-]+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|", TEXT, flags=re.M)

    def test_every_row_is_true_and_enough(self):
        self.assertEqual(len(self.rows), 7)
        for front, back, light, dark, need in self.rows:
            for theme, written in (("light", light), ("dark", dark)):
                with self.subTest(pair=f"{front} on {back}", theme=theme):
                    real = contrast(TOKENS[f"colors.{theme}.{front}"], TOKENS[f"colors.{theme}.{back}"])
                    self.assertAlmostEqual(real, float(written), delta=0.011)
                    self.assertGreaterEqual(real, float(need))

    def test_the_first_blue_would_have_failed(self):
        self.assertLess(contrast("#00A0BE", TOKENS["colors.light.tint"]), 3)


class Checker(unittest.TestCase):
    def test_good_css_is_quiet(self):
        good = """:root{--ink:#0B2320;--first:#008faa}
        #add{color:var(--ink)} .v{font-family:"Atkinson Hyperlegible Next", Verdana, sans-serif;font-size:1.25rem;
        border-radius:99px;transition:color 150ms ease} .w{border-radius:0;font-size:inherit}"""
        self.assertEqual(strays(good, TOKENS), [])

    def test_each_stray_is_caught(self):
        for css, word in {
            ".a{color:#123456}": "colour", ":root{--x:#abc}": "colour", ".a{color:rgba(0,0,0,.5)}": "colour",
            ".a{font-family:Arial}": "font", ".a{font:16px Arial}": "font shorthand", ".a{font-size:17px}": "size",
            ".a{border-radius:12px}": "radius", ".a{border-top-left-radius:5px}": "radius",
            ".a{transition:color .3s}": "time", ".a{animation:x 2s}": "time",
            ".a{mix-blend-mode:multiply}": "mix-blend-mode", ".a{box-shadow:0 1px 2px #0B2320}": "box-shadow",
        }.items():
            with self.subTest(css=css):
                self.assertTrue(any(s.startswith(word) for s in strays(css, TOKENS)), strays(css, TOKENS))


    def test_a_loaded_face_must_be_a_listed_family(self):
        self.assertEqual(strays('@font-face{font-family:"Host Grotesk";src:url("fonts/a.woff2")}', TOKENS), [])
        self.assertEqual(strays('@font-face{font-family:"Arial";src:url("fonts/a.woff2")}', TOKENS), ['font face "Arial"'])


class Pages(unittest.TestCase):
    def test_the_pages_use_only_listed_values(self):
        files = sorted(WEB.rglob("*.css")) if WEB.exists() else []
        if not files:
            self.skipTest("web/ is not built yet")
        for file in files:
            with self.subTest(file=file.name):
                self.assertEqual(strays(file.read_text(), TOKENS), [])


if __name__ == "__main__":
    unittest.main()
