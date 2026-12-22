"""Optional on-computer cross-check of a single ordered line. No disk writes."""
from bisect import bisect_right
import json
import math
import re
from io import BytesIO

from PIL import Image, ImageDraw
from ocr import InputError, read_image
from math_ocr import recognize_math
from mixed_ocr import HAN, read_positions

_RELATIONS = {"=": "=", "<": "<", ">": ">", "∈": r"\\in\b", "∉": r"\\notin\b",
              "≤": r"\\leq?\b", "≥": r"\\geq?\b", "≠": r"\\neq?\b", "⊆": r"\\subseteq\b"}
_WORD = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")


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
    """Keep adjacent equations, separating Chinese and English prose before decoding."""
    # Stop at ordinary words even in phrases like "if x=1 then ...".
    breaks = re.compile(r"[\u3400-\u9fff]|(?<![a-zA-Z{])[a-zA-Z]{2,}(?![a-zA-Z}])")
    previous = 0
    for start, stop in [(m.start(), m.end()) for m in breaks.finditer(text)] + [(len(text), len(text))]:
        chunk = text[previous:start]
        offset = previous
        previous = stop
        part = chunk.strip(" \t\r\n，。！？：；,;:!?.、")
        if len(part) < 2 or "$" in part:
            continue
        if not re.search(r"[=≠∈∉≤≥⊂⊆∑∫∞∪∩∀∃∇⊕⊥≈<>]|\{[^{}]+\}", part):
            continue
        # Avoid consuming prose that happens to sit next to an equation.
        if re.search(r"[a-zA-Z]{4,}", part):
            continue
        first = offset + chunk.index(part)
        if re.search(r"[a-zA-Z]{2,}\s*$", text[:first]):
            prefix = re.match(r"[aAI]\s+(?=[a-zA-Z0-9])", part)
            if prefix:
                first += prefix.end()
                part = part[prefix.end():]
        yield len("".join(text[:first].split())), len("".join(text[:first+len(part)].split()))


def _formula(strokes):
    if not strokes:
        return ""
    try:
        return recognize_math(normalized_line(strokes, 112, 4))["latex"]
    except InputError:
        return ""


def _aligned(strokes, plain, chars, left, scale):
    """Assign each whole stroke once. The browser maps these local indices to page IDs."""
    if not chars or "$" in plain:
        return "", []
    offsets = [m.start() for m in re.finditer(r"\S", plain)]
    compact = "".join(c.text for c in chars)
    if (len(chars) != len(offsets) or compact != "".join(plain.split())
            or any(not math.isfinite(c.x) for c in chars)
            or any(a.x >= b.x for a, b in zip(chars, chars[1:]))):
        return "", []
    cuts = [(a.x+b.x)/2 for a, b in zip(chars, chars[1:])]
    groups = [[] for _ in chars]
    for i, stroke in enumerate(strokes):
        xs = [pt[0] for pt in stroke]
        x = 12 + ((min(xs) + max(xs)) / 2 - left) * scale
        groups[bisect_right(cuts, x)].append(i)

    def members(a, b):
        return sorted(i for group in groups[a:b] for i in group)

    runs = list(_math_runs(plain))
    formulas = {}
    chunks, previous = [], 0
    for a, b in (runs if len(runs) <= 6 else []):
        part = [strokes[i] for i in members(a, b)]
        latex = _formula(part)
        if not latex or "$" in latex or r"\text" in latex or HAN.search(latex):
            continue
        # Don't silently substitute a different variable in a short braced sequence.
        original = compact[a:b]
        variables = re.sub(r"\\[a-zA-Z]+", "", latex)
        if ("=" in original and "=" not in latex or
                any(v not in variables for v in re.findall(r"\{([a-zA-Z])", original))):
            continue
        if re.fullmatch(r"[a-zA-Z0-9][=<>∈∉≤≥≠⊆][a-zA-Z0-9]", original):
            if re.sub(r"[^a-zA-Z0-9]", "", variables) != original[0]+original[-1]:
                continue
        relations = [op for op in _RELATIONS if op in original]
        if any(op not in latex and not re.search(_RELATIONS[op], latex) for op in relations):
            continue
        chunks.extend((plain[previous:offsets[a]], "$" + latex + "$"))
        previous = offsets[b-1]+1
        # Require an independently reproduced relation before suggesting a role.
        if relations:
            formulas[a] = (b, latex)
    mixed = "".join(chunks) + plain[previous:] if chunks else ""
    glyphs = []
    i = 0
    while i < len(chars):
        pos = offsets[i]
        data = {"space": pos > 0 and plain[pos-1].isspace()}
        if i in formulas:
            end, value = formulas[i]
            data["role"] = "math"
        else:
            # Group at actual OCR word boundaries, retaining one-letter articles and variables.
            word = _WORD.match(plain, pos)
            value = word[0] if word else chars[i].text
            end = i + len(value)
        ids = members(i, end)
        if not ids:
            return mixed, []
        glyphs.append(dict(data, value=value, ids=ids))
        i = end
    return mixed, glyphs


def mixed_candidate(strokes, plain, chars, left, scale):
    return _aligned(strokes, plain, chars, left, scale)[0]


def review(raw):
    try:
        strokes = json.loads(raw)
    except (ValueError, RecursionError, UnicodeError) as err:
        raise InputError("无法读取笔迹坐标。") from err
    line, left, scale = _render(strokes, 66, 4)
    text, chars = read_positions(read_image(line), "medium")
    mixed, glyphs = _aligned(strokes, text, chars, left, scale)
    result = {"text": text, "formula": ""}
    if glyphs:
        result["glyphs"] = glyphs
    if mixed and mixed.startswith("$") and mixed.endswith("$") and mixed.count("$") == 2:
        result["formula"] = mixed[1:-1]
    elif mixed:
        result["mixed"] = mixed
    elif len(HAN.findall(text)) <= 2 and not re.search(r"[a-zA-Z]{2,}\s+[a-zA-Z]", text):
        result["formula"] = _formula(strokes)
    return result
