"""Fixed-stroke context probe for two local decoders. No images or labels are sent out."""
import argparse
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from math_samples import records
from math_ocr import recognize_math
from ocr import InputError, recognize

# Frame fragments are hypotheses about the role a reader might infer.
# They are not new human annotations for the central stroke.
EQUIV = "02b641d9862ab2e5"
LETTER_A = "01b947ea04229c50"
LETTER_E = "0188824a46c2c28a"
PAIRS = {
    # sample id             math frame          prose frame       visually tempting reading
    EQUIV:              ("f(x)□0",             "共有□项",            "三"),
    "024aa54d9b89f58f": ("x□E",                "A□T",                 "C"),
    "00c63417d1821a8c": ("F=□f dx",            "A□K",                 "S"),
    "016eceed5d406c2b": ("sin□=0",             "D□G",                 "O"),
    "02a62549ac865354": ("x=□+1",             "E□E",                 "Y"),
    "002548066bdfb58d": ("□(E)=0",             "E□E",                 "V"),
    # These two controls have identical expected characters across roles.
    LETTER_A:           ("Let □ be real",       "I ate □ pear",        "a"),
    LETTER_E:           ("设□可测",             "字母□排第五",         "E"),
}
BOX = (364, 12, 436, 108)
DEFAULT_FONT = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "simkai.ttf"
OUTPUT = Path(__file__).resolve().parent / "outputs"
NOTE_EXAMPLES = {
    "note-set": (LETTER_E, "设□可测，", "字母□排第五", 440),
    "note-equality": (EQUIV, "共有□项，", "f(x)□0", 440),
    "note-article": (LETTER_A, "Let□be", "□real number.", 130),
    "note-integral": ("00c63417d1821a8c", "F=□f dx，", "A□K", 440),
}


def render(strokes, frame, font, second=None, gap=440):
    """Give each occurrence a protected area, including the two-roles-on-one-line control."""
    xx, yy = zip(*(pt for stroke in strokes for pt in stroke))
    xmin, ymin = min(xx), min(yy)
    w, h = max(xx) - xmin, max(yy) - ymin
    scale = min(52 / max(1, w), 55 / max(1, h))
    page = Image.new("L", (800 if second is None else 1600, 120), 255)
    pen = ImageDraw.Draw(page)
    positions = [(0, frame)] if second is None else [(0, frame), (gap, second)]
    if second is not None:
        suffix, prefix = frame.split("□")[1], second.split("□")[0]
        if round(font.getlength(suffix) + font.getlength(prefix)) > gap - 76:
            raise ValueError("Contexts overlap between targets")
    for offset, _ in positions:
        for stroke in strokes:
            points = [(offset + round(400 + (x-xmin-w/2)*scale), round(60 + (y-ymin-h/2)*scale))
                      for x, y in stroke]
            pen.line(points, fill=0, width=3, joint="curve")
            if len(points) == 1:
                x, y = points[0]
                pen.ellipse((x-1, y-1, x+1, y+1), fill=0)
    center = page.crop(BOX).tobytes()
    for offset, pattern in positions:
        left, right = pattern.split("□")
        if font.getlength(left) > 362 + offset or font.getlength(right) > page.width - 438 - offset:
            raise ValueError("Context would be clipped by the page")
        pen.text((362+offset, 60), left, font=font, anchor="rm", fill=0)
        pen.text((438+offset, 60), right, font=font, anchor="lm", fill=0)
    for offset, _ in positions:
        x0, y0, x1, y1 = BOX
        if page.crop((x0+offset, y0, x1+offset, y1)).tobytes() != center:
            raise ValueError("Printed context overlaps target")
    buf = BytesIO()
    page.save(buf, "PNG")
    return buf.getvalue(), hashlib.sha256(center).hexdigest()


def note_example(name):
    key, first, second, gap = NOTE_EXAMPLES[name]
    font = ImageFont.truetype(str(DEFAULT_FONT), 54)
    strokes = next(ink for k, _, ink in records("symbols") if k == key)
    return render(strokes, first, font, second, gap)[0]


def observe(blob, size):
    text = recognize(blob, "line", size)
    try:
        formula = recognize_math(blob, "formula")["latex"]
    except InputError as err:
        formula = {"error": str(err)}
    return {"plain": text["text"], "formula": formula}


def run(font_file, size="small"):
    font = ImageFont.truetype(str(font_file), 54)
    symbols = {key: (y, s) for key, y, s in records("symbols") if key in PAIRS}
    rows = []
    for key, (math, prose, alternative) in PAIRS.items():
        label, strokes = symbols[key]
        item = {"id": key, "original": label, "alternative": alternative, "trials": {}}
        for role, frame in [("alone", "□"), ("math", math), ("prose", prose)]:
            raw, digest = render(strokes, frame, font)
            if item.setdefault("center_sha256", digest) != digest:
                raise ValueError("Target pixels changed")
            result = observe(raw, size)
            item["trials"][role] = dict(frame=frame, **result)
            print(label, role, frame, repr(result["plain"]), repr(result["formula"]), flush=True)
        rows.append(item)
    control = next(r for r in rows if r["id"] == EQUIV)
    for name, left, right in [("text_first", "共有□项，", "f(x)□0"),
                              ("math_first", "f(x)□0，", "共有□项")]:
        raw, digest = render(symbols[EQUIV][1], left, font, second=right)
        if digest != control["center_sha256"]:
            raise ValueError("Target pixels changed in mixed line")
        result = observe(raw, size)
        control["trials"][name] = dict(frame=left+right, **result)
        print(name, repr(result["plain"]), repr(result["formula"]), flush=True)
    return {"font": font_file.name, "face_sha256": hashlib.sha256(font_file.read_bytes()).hexdigest(),
            "text_size": size, "region": BOX, "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="固定目标笔迹，比较数学、自然语言和无上下文条件")
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    parser.add_argument("--size", choices=["small", "medium"], default="small")
    opts = parser.parse_args()
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / f"context-{opts.size}-{opts.font.stem}.json").write_text(
        json.dumps(run(opts.font, opts.size), indent=2, ensure_ascii=False), encoding="utf-8")
