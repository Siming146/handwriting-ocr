"""Optional on-computer cross-check of a single ordered line. No disk writes."""
import json
import re
from io import BytesIO

from PIL import Image, ImageDraw
from ocr import InputError, recognize
from math_ocr import recognize_math


def normalized_line(strokes, height=66, pen_width=4):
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
    return out.getvalue()


def review(raw):
    try:
        strokes = json.loads(raw)
    except (ValueError, RecursionError, UnicodeError) as err:
        raise InputError("无法读取笔迹坐标。") from err
    line = normalized_line(strokes)
    text = recognize(line, "line", "medium")["text"]
    formula = ""
    # When the line consists mostly of symbols, offer the math decoder separately.
    if len(re.findall(r"[\u3400-\u9fff]", text)) <= 2:
        try:
            formula = recognize_math(normalized_line(strokes, 112, 4))["latex"]
        except InputError:
            pass
    return {"text": text, "formula": formula}
