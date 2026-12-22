"""Optional on-computer cross-check of a single ordered line. No disk writes."""
import json
import re
from io import BytesIO

from PIL import Image, ImageDraw
from ocr import InputError, read_image
from math_ocr import recognize_math
from mixed_ocr import HAN, read_positions


def _render(strokes, height, pen_width):
    if not isinstance(strokes, list) or not 1 <= len(strokes) <= 360:
        raise InputError("请一次复核一行笔迹。")
    xy = []
    for s in strokes:
        if not isinstance(s, list) or not s or len(xy)+len(s) > 70_000:
            raise InputError("笔迹为空或过长。")
        for point in s:
            if (not isinstance(point, list) or len(point) != 2
                    or not all(type(u) in (int, float) and -1e6 <= u <= 1e6 for u in point)):
                raise InputError("笔迹坐标无效。")
            xy.append(point)
    xs, ys = zip(*xy)
    left, top = min(xs), min(ys)
    w, h = max(xs)-left, max(ys)-top
    scale = min(height/max(h, .001), 2300/max(w, .001))
    page = Image.new("L", (int(w*scale)+24, int(h*scale)+24), 255)
    draw = ImageDraw.Draw(page)
    for s in strokes:
        points = [(12+(x-left)*scale, 12+(y-top)*scale) for x, y in s]
        draw.line(points, fill=0, width=pen_width, joint="curve")
        x, y = points[0]
        r = pen_width/2
        draw.ellipse((x-r, y-r, x+r, y+r), fill=0)
    out = BytesIO()
    page.save(out, format="PNG")
    return out.getvalue(), left, scale


def normalized_line(strokes, height=66, pen_width=4):
    return _render(strokes, height, pen_width)[0]


def _math_runs(text):
    """Keep multi-part equations together even when OCR emits punctuation inside."""
    for match in re.finditer(r"[^\u3400-\u9fff]+", text):
        part = match[0].strip("，。！？：；,;:!?.、")
        if len(part) < 2 or "$" in part:
            continue
        if not re.search(r"[=≠∈∉≤≥⊂⊆∑∫∞∪∩∀∃∇⊕⊥≈<>]|\{[^{}]+\}", part):
            continue
        # Avoid consuming prose that happens to sit next to an equation.
        if re.search(r"[a-zA-Z]{4,}", part):
            continue
        start = match.start() + match[0].index(part)
        yield start, start + len(part)


def _formula(strokes):
    if not strokes:
        return ""
    try:
        return recognize_math(normalized_line(strokes, 112, 4))["latex"]
    except InputError:
        return ""


def mixed_candidate(strokes, plain, chars, left, scale):
    """Use OCR for text locations, then decode only complete strokes in math spans."""
    if not chars or not HAN.search(plain) or "$" in plain:
        return ""
    offsets = [m.start() for m in re.finditer(r"\S", plain)]
    compact = "".join(c.text for c in chars)
    if compact != "".join(plain.split()) or any(a.x >= b.x for a, b in zip(chars, chars[1:])):
        return ""
    runs = list(_math_runs(compact))
    if not runs or len(runs) > 6:
        return ""
    # Horizontal centers in the same coordinates as the OCR time steps.
    centers = []
    for stroke in strokes:
        xs = [pt[0] for pt in stroke]
        centers.append(12 + ((min(xs) + max(xs)) / 2 - left) * scale)
    chunks, previous = [], 0
    for a, b in runs:
        lo = (chars[a-1].x + chars[a].x) / 2 if a else float("-inf")
        hi = (chars[b-1].x + chars[b].x) / 2 if b < len(chars) else float("inf")
        part = [stroke for x, stroke in zip(centers, strokes) if lo <= x < hi]
        latex = _formula(part)
        if not latex or "$" in latex or r"\text" in latex or HAN.search(latex):
            continue
        # Don't silently substitute a different variable in a short braced sequence.
        original = compact[a:b]
        variables = re.sub(r"\\[a-zA-Z]+", "", latex)
        if ("=" in original and "=" not in latex or
                any(v not in variables for v in re.findall(r"\{([a-zA-Z])", original))):
            continue
        chunks.extend((plain[previous:offsets[a]], "$" + latex + "$"))
        previous = offsets[b-1]+1
    return "".join(chunks) + plain[previous:] if chunks else ""


def review(raw):
    try:
        strokes = json.loads(raw)
    except (ValueError, RecursionError, UnicodeError) as err:
        raise InputError("无法读取笔迹坐标。") from err
    line, left, scale = _render(strokes, 66, 4)
    text, chars = read_positions(read_image(line), "medium")
    mixed = mixed_candidate(strokes, text, chars, left, scale)
    result = {"text": text, "formula": ""}
    if mixed:
        result["mixed"] = mixed
    elif len(HAN.findall(text)) <= 2:
        result["formula"] = _formula(strokes)
    return result
