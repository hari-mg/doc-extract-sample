"""Small PDFs written by hand, so that a test can say exactly what is inside one."""
import hashlib
import zlib

_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def text(words, x=60, y=700, size=12, how=""):
    """One piece of text. how: more drawing commands before it, such as "1 g" for white."""
    words = words.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"q BT {how} /F1 {size} Tf 1 0 0 1 {x} {y} Tm ({words}) Tj ET Q\n"


def grey_picture(name="Im1", shade=128, width=8, height=8):
    data = bytes([shade]) * (width * height)
    return {name: (f"/Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceGray /BitsPerComponent 8", data)}


def pdf(*pages, box=(0, 0, 595, 842), page_extra="", things=None, states="", annots=(), password=None, form="", means=None, names="", font="Helvetica"):
    """pages: the drawing commands of each. things: {name: (dictionary, data)} for pictures and forms.
    form: a text field's own entries, such as "/V (x)", with no picture of it stored.
    means: {letter: hex} what the font says a letter stands for. names: glyphs put in other places."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, None]
    says = ""
    if means:
        pairs = "\n".join(f"<{ord(letter):02X}> <{code}>" for letter, code in means.items())
        objects.append(("", ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def 1 begincodespacerange <00> <FF> "
                             f"endcodespacerange\n{len(means)} beginbfchar\n{pairs}\nendbfchar endcmap end end").encode()))
        says = "/ToUnicode 4 0 R"
    objects[2] = (f"<< /Type /Font /Subtype /Type1 /BaseFont /{font} /Encoding "
                  f"<< /BaseEncoding /WinAnsiEncoding /Differences [{names}] >> {says} >>")

    def add(head, data=None):
        objects.append((head, data) if data is not None else head)
        return len(objects)

    named = {name: add(head, data) for name, (head, data) in (things or {}).items()}
    marks = [add(head, data) for head, data in annots]
    resources = (f"<< /Font << /F1 3 0 R >> /XObject << {' '.join(f'/{n} {i} 0 R' for n, i in named.items())} >> "
                 f"/ExtGState << {states} >> >>")
    kids, notes = [], []
    for mark in marks:
        notes.append(add(f"<< /Type /Annot /Subtype /Widget /FT /Tx /T (f{mark}) /V (x) /F 4 /Rect [60 600 260 620] /AP << /N {mark} 0 R >> >>"))
    if form:
        notes.append(add(f"<< /Type /Annot /Subtype /Widget /FT /Tx /T (f) /DA (/F1 12 Tf 0 g) /F 4 /Rect [60 600 260 620] {form} >>"))
        objects[0] = f"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [{notes[-1]} 0 R] /DR << /Font << /F1 3 0 R >> >> /DA (/F1 12 Tf 0 g) >> >>"
    for content in pages:
        body = add("", content.encode("latin-1"))
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [{' '.join(map(str, box))}] /Resources {resources} "
                        f"/Contents {body} 0 R /Annots [{' '.join(f'{n} 0 R' for n in notes)}] {page_extra} >>"))
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>"
    key, lock = _lock(password) if password is not None else (None, "")
    out, places = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n", []
    for n, item in enumerate(objects, 1):
        places.append(len(out))
        if isinstance(item, tuple):
            data = zlib.compress(item[1])
            if key:
                data = _rc4(hashlib.md5(key + n.to_bytes(3, "little") + b"\0\0").digest()[:10], data)
            out += f"{n} 0 obj\n<< {item[0]} /Resources {resources} /Filter /FlateDecode /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream\nendobj\n"
        else:
            out += f"{n} 0 obj\n{item}\nendobj\n".encode("latin-1")
    table = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{at:010} 00000 n \n" for at in places)
    return out + (f"{table}trailer\n<< /Size {len(objects) + 1} /Root 1 0 R {lock} >>\nstartxref\n{len(out)}\n%%EOF\n").encode("latin-1")


def _rc4(key, data):
    box, j, out = list(range(256)), 0, bytearray()
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) % 256
        box[i], box[j] = box[j], box[i]
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + box[i]) % 256
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) % 256])
    return bytes(out)


def _lock(password):
    """The oldest PDF lock (40-bit). An empty password opens without asking, as many bank statements do."""
    padded = (password.encode() + _PAD)[:32]
    owner = _rc4(hashlib.md5((b"owner" + _PAD)[:32]).digest()[:5], padded)
    key = hashlib.md5(padded + owner + (0xFFFFFFFC).to_bytes(4, "little") + b"made-up").digest()[:5]
    return key, (f"/ID [<{b'made-up'.hex()}> <{b'made-up'.hex()}>] /Encrypt << /Filter /Standard /V 1 /R 2 /P -4 "
                 f"/O <{owner.hex()}> /U <{_rc4(key, _PAD).hex()}> >>")
