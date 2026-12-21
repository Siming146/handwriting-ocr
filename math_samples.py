"""Read Google's MathWriting excerpt. Only stroke coordinates go into the image."""
import hashlib
import tarfile
from functools import lru_cache
from io import BytesIO
from xml.etree import ElementTree

from PIL import Image, ImageDraw

from math_assets import EXCERPT, MW_HASH

EXAMPLES = {
    "measure": ("valid", "000453d57c3d334d"),
    "union": ("valid", "00061be0501a1fa8"),
    "moment": ("valid", "012c517a05e2c2d4"),
    "limit": ("valid", "00235ec3dee919dd"),
    "integral": ("symbols", "00c63417d1821a8c"),
    "sigma": ("symbols", "0069933b924e534e"),
    "subset": ("symbols", "00a831c56aa243ce"),
    "element": ("symbols", "024aa54d9b89f58f"),
    "epsilon": ("symbols", "03c090aebf755ef3"),
}


def records(split):
    data = EXCERPT.read_bytes()
    if hashlib.sha256(data).hexdigest() != MW_HASH:
        raise ValueError("MathWriting 摘录校验失败")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".inkml") or f"/{split}/" not in member.name:
                continue
            yield parse_ink(archive.extractfile(member).read())


def parse_ink(data):
    root = ElementTree.fromstring(data)
    meta = {a.get("type"): a.text for a in root.findall("{*}annotation")}
    strokes = [[tuple(map(float, p.split()[:2])) for p in t.text.split(",")]
               for t in root.findall("{*}trace")]
    return meta["sampleId"], meta.get("normalizedLabel", meta["label"]), strokes


def ink_png(strokes):
    xs, ys = zip(*(point for stroke in strokes for point in stroke))
    left, top = min(xs), min(ys)
    width, height = max(xs) - left, max(ys) - top
    scale = min(2, 1700/max(1, width), 850/max(1, height))
    paper = Image.new("L", (round(width*scale)+32, round(height*scale)+32), 255)
    pen = ImageDraw.Draw(paper)
    radius = max(1, round(1.5*scale))
    for stroke in strokes:
        points = [(round((x-left)*scale)+16, round((y-top)*scale)+16) for x, y in stroke]
        pen.line(points, fill=0, width=2*radius, joint="curve")
        for x, y in (points[0], points[-1]):
            pen.ellipse((x-radius, y-radius, x+radius, y+radius), fill=0)
    buf = BytesIO()
    paper.save(buf, format="PNG")
    return buf.getvalue()


@lru_cache(maxsize=10)
def example(name):
    split, wanted = EXAMPLES[name]
    for key, _, strokes in records(split):
        if key == wanted:
            return ink_png(strokes)
    raise KeyError(wanted)
