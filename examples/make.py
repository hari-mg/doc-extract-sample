"""Prints the made-up documents of the example loan files, with the Chrome on this Mac. A scan is the same page turned
into a picture, a little turned and soft.

.venv/bin/python -B examples/make.py   (only when a page changes; the files are kept in the repo)
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def printed(key, scan, folder, then=""):
    page = folder / f"{key}.html"
    page.write_text(f"<!doctype html><meta charset=utf-8><style>{(HERE / 'page.css').read_text()}</style><body><script>"
                    f"{(HERE / 'documents.js').read_text()}\n{(HERE / 'hard.js').read_text()}\nconst d=document;d.body.innerHTML=DOCS[{json.dumps(key)}].html;"
                    + ("" if scan else "d.body.firstChild.classList.remove('scan');") + then + "</script>", encoding="utf-8")
    out = folder / f"{key}.pdf"
    subprocess.run([CHROME, "--headless", "--no-pdf-header-footer", f"--user-data-dir={folder}/chrome",
                    f"--print-to-pdf={out}", page.as_uri()], check=True, capture_output=True, timeout=90)
    return out


def scanned(pdf, target):
    import pypdfium2
    from PIL import ImageFilter
    document = pypdfium2.PdfDocument(pdf)
    image = document[0].render(scale=2.3).to_pil().convert("RGB")
    paper = image.getpixel((4, 4))
    image = image.rotate(0.4, resample=2, fillcolor=paper).filter(ImageFilter.GaussianBlur(0.6))
    if target.suffix == ".pdf":
        image.save(target, "PDF", resolution=170, quality=82)
    else:
        image.save(target, "JPEG", quality=82)


SCALE = 2.3  # dots a point, of the pictures under Try a hard page
GLYPHS = "0123456789,."


def _with_glyphs(key, value, box, folder):
    """The page printed again with the amount at box (shares of the page) replaced by every digit, comma and point."""
    swap = (f"const want={json.dumps(value)},box={json.dumps(box)};for(const e of d.querySelectorAll('.pg *')){{"
            "if(e.children.length||e.textContent!==want)continue;const r=e.getBoundingClientRect(),"
            "x=(r.left+r.width/2)/800,y=(r.top+r.height/2)/1131;if(x>box[0]-.02&&x<box[2]+.02&&y>box[1]-.005&&y<box[3]+.005){"
            f"e.style.whiteSpace='pre';e.textContent={json.dumps(' '.join(GLYPHS))};break;}}}}")
    return printed(key, False, folder, swap)


def _boxes(pdf, wanted):
    """The character boxes, in dots of the picture, of each place where wanted is printed (spaces aside)."""
    import pypdfium2
    page = pypdfium2.PdfDocument(pdf)[0]
    text, height = page.get_textpage(), page.get_height()
    found = [(n, c) for n in range(text.count_chars()) if not (c := text.get_text_range(n, 1)).isspace() and c]
    joined, out, start = "".join(c for _, c in found), [], 0
    while (start := joined.find(wanted, start)) >= 0:
        boxes = [text.get_charbox(found[start + n][0], loose=True) for n in range(len(wanted))]
        out.append([(l * SCALE, (height - t) * SCALE, r * SCALE, (height - b) * SCALE) for l, b, r, t in boxes])
        start += 1
    return out


def glyphs(temporary, pages, target):
    """For each amount a visitor may change: where it is printed and its digits, so the server can write another one."""
    import pypdfium2
    sys.path.insert(0, str(HERE.parent))
    sys.path.insert(0, str(HERE))
    import build
    out = {}
    for page in pages:
        if not page["change"]:
            continue
        _, places = build.spoiled(page)
        for column in page["change"]:
            box, value = places[("values", column)]["box"], page["values"][column]
            clean = pypdfium2.PdfDocument(target / f"{page['id']}.pdf")[0].render(scale=SCALE).to_pil()
            here = lambda b: box[0] - .02 < (b[0][0] + b[-1][2]) / 2 / clean.width < box[2] + .02 and \
                box[1] - .005 < (b[0][1] + b[0][3]) / 2 / clean.height < box[3] + .005
            old = next(b for b in _boxes(target / f"{page['id']}.pdf", value) if here(b))
            pdf = _with_glyphs(page["id"], value, box, temporary)
            (new,) = _boxes(pdf, GLYPHS)
            picture = pypdfium2.PdfDocument(pdf)[0].render(scale=SCALE).to_pil().convert("RGB")
            left, top, bottom = new[0][0], min(b[1] for b in new), max(b[3] for b in new)
            name = f"glyphs-{page['id']}-{column}.png"
            picture.crop((round(left), round(top), round(new[-1][2]) + 1, round(bottom))).save(target / name)
            out.setdefault(page["id"], {})[column] = {
                "picture": name, "left": round(old[0][0], 2), "right": round(old[-1][2], 2),
                "top": round(min(b[1] for b in old)), "bottom": round(max(b[3] for b in old)),
                "glyphs": {c: [round(b[0] - round(left), 2), round(b[2] - round(left), 2)] for c, b in zip(GLYPHS, new)}}
            print("glyphs", page["id"], column)
    (target / "glyphs.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


def hard(temporary):
    """The pages of Try a hard page: the PDF, which says where each value is printed, and a clean picture of it to spoil."""
    import pypdfium2
    target = HERE / "files" / "hard"
    target.mkdir(parents=True, exist_ok=True)
    for page in json.loads((HERE / "hard.json").read_text(encoding="utf-8")):
        pdf = printed(page["id"], False, temporary)
        (target / f"{page['id']}.pdf").write_bytes(pdf.read_bytes())
        pypdfium2.PdfDocument(pdf)[0].render(scale=2.3).to_pil().convert("RGB").save(target / f"{page['id']}.jpg", "JPEG", quality=88)
        print("hard", page["id"])


def main():
    if "--hard" in sys.argv:  # only the pages to spoil; the loan files stay as they were read
        with tempfile.TemporaryDirectory() as temporary:
            return hard(Path(temporary))
    if "--glyphs" in sys.argv:  # only the digits for changing an amount; no page is printed again
        with tempfile.TemporaryDirectory() as temporary:
            return glyphs(Path(temporary), json.loads((HERE / "hard.json").read_text(encoding="utf-8")), HERE / "files" / "hard")
    files = json.loads((HERE / "files.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as temporary:
        for file in files:
            target = HERE / "files" / file["id"]
            target.mkdir(parents=True, exist_ok=True)
            for doc in file["documents"]:
                pdf = printed(doc["page"], doc["scan"], Path(temporary))
                if doc["scan"]:
                    scanned(pdf, target / doc["name"])
                else:
                    (target / doc["name"]).write_bytes(pdf.read_bytes())
                print(file["id"], doc["name"])


if __name__ == "__main__":
    main()
