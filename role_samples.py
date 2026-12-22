"""Synthetic mixed-role controls. Only pass the strokes field to the recognizer.

Chinese reference paths are the local Hanzi Writer median templates. Latin and
math paths below are drawn by hand. The same shape is translated, never redrawn,
when its role changes. These are functional checks, not an accuracy benchmark.
"""
import base64
from functools import lru_cache
import json
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "models" / "hanzi-v1.json"

# Each tuple is one pen-down path through alternating x,y coordinates. The
# baseline is near y=40, lowercase x-height about 24, capitals about 38.
PATHS = {
    "L": [(4, 2, 2, 20, 1, 36, 2, 40, 10, 40, 24, 39)],
    "e": [(1, 30, 10, 28, 18, 24, 18, 19, 14, 16, 8, 17, 3, 23, 1, 31,
           3, 37, 10, 40, 16, 39, 21, 35)],
    "t": [(11, 5, 8, 19, 6, 34, 8, 40, 15, 38), (1, 19, 10, 18, 18, 17)],
    "a": [(19, 21, 15, 17, 9, 17, 3, 23, 1, 33, 4, 39, 10, 39, 17, 33, 20, 22),
          (21, 16, 19, 28, 19, 38, 23, 40)],
    "b": [(5, 1, 3, 16, 1, 38), (2, 26, 8, 19, 14, 17, 20, 21, 21, 30,
                                    17, 37, 10, 40, 3, 37)],
    "r": [(3, 17, 2, 29, 1, 40), (2, 28, 8, 19, 13, 16, 18, 18)],
    "l": [(4, 1, 2, 18, 1, 35, 3, 40, 6, 40)],
    "n": [(3, 17, 2, 29, 1, 40), (2, 28, 8, 19, 15, 17, 20, 20, 20, 31, 19, 40)],
    "u": [(3, 17, 1, 31, 3, 38, 10, 40, 17, 34, 21, 20), (22, 16, 20, 33, 22, 40)],
    "m": [(3, 17, 1, 40), (2, 27, 7, 19, 12, 17, 16, 21, 15, 39),
          (16, 26, 22, 18, 27, 17, 31, 21, 30, 39)],
    "x": [(2, 15, 12, 27, 22, 40), (24, 15, 14, 26, 1, 40)],
    "∈": [(27, 11, 14, 12, 5, 17, 2, 25, 5, 33, 14, 37, 26, 37),
          (3, 25, 14, 24, 26, 24)],
    "E": [(5, 3, 3, 22, 1, 40), (4, 3, 16, 2, 29, 2),
          (3, 21, 14, 20, 23, 20), (1, 40, 16, 39, 28, 39)],
    "=": [(1, 21, 15, 20, 28, 20), (1, 31, 15, 30, 28, 30)],
    "+": [(2, 25, 14, 24, 28, 24), (16, 10, 15, 24, 14, 38)],
    "1": [(1, 13, 7, 8, 12, 5, 11, 18, 10, 40)],
    "2": [(2, 14, 7, 7, 15, 5, 22, 9, 22, 16, 15, 26, 2, 39, 13, 39, 23, 38)],
}

# The first three examples also have a connected handwriting variant. Keep
# the original separated strokes and tighter English spacing in the controls.
CONNECTED = {
    **PATHS,
    "E": [(28, 2, 15, 2, 6, 3, 4, 5, 3, 21, 2, 36, 4, 40, 17, 40, 28, 39),
          (4, 21, 16, 20, 23, 20)],
    "b": [(5, 1, 3, 16, 1, 38, 1, 36, 3, 26, 9, 19, 14, 17, 20, 21, 21, 30, 17, 37, 10, 40, 3, 37)],
    "x": [(1, 17, 5, 16, 9, 20, 14, 32, 20, 39, 24, 38), (23, 15, 14, 25, 4, 39)],
    "∈": [(29, 9, 18, 9, 8, 10, 3, 15, 2, 24, 5, 33, 12, 37, 28, 37), (2, 23, 16, 23, 27, 23)],
}


def path(coords):
    """Round the control polygon using a Catmull-Rom curve through its knots."""
    points = list(zip(coords[::2], coords[1::2], strict=True))
    nodes = [points[0], *points, points[-1]]
    line = []
    for i in range(len(points)-1):
        for t in (0, .25, .5, .75):
            line.append([b + .5*t*((c-a) + t*((2*a-5*b+4*c-d) + t*(-a+3*b-3*c+d)))
                         for a, b, c, d in zip(*nodes[i:i+4])])
    return line + [list(points[-1])]


@lru_cache(maxsize=1)
def hanzi():
    groups, _ = json.loads(TEMPLATES.read_bytes())
    result = {}
    for count, (letters, encoded) in groups.items():
        data, width = base64.b64decode(encoded), 10 * int(count)
        for i, letter in enumerate(letters):
            result[letter] = data[i*width:(i+1)*width]
    return result


def draw(letter, paths):
    if letter in paths:
        return [path(s) for s in paths[letter]]
    data = hanzi()[letter]
    return [[[x/6, y/6] for x, y in zip(data[i:i+10:2], data[i+1:i+10:2])]
            for i in range(0, len(data), 10)]


def line(words, demo=False):
    strokes, labels, glyphs = [], [], []
    cursor = 10
    for role, word in words:
        for i, letter in enumerate(word):
            if strokes:
                cursor += 24 if not i else {"zh": 9, "en": 9 if demo else 5, "math": 11}[role]
            shape = draw(letter, CONNECTED if demo else PATHS)
            xs = [x for s in shape for x, _ in s]
            offset = cursor - min(xs)
            ids = list(range(len(strokes), len(strokes) + len(shape)))
            glyphs.append({"text": letter, "role": role, "ids": ids})
            labels.extend([role] * len(shape))
            strokes.extend([[[round(x + offset, 3), round(y + 8, 3)] for x, y in s] for s in shape])
            cursor += round(max(xs) - min(xs))
    return dict(strokes=strokes, labels=labels, glyphs=glyphs, reference=" ".join(w for _, w in words),
                kind="demo" if demo else "control")


def examples():
    """Return three pen demos and nine fixed controls with per-stroke roles."""
    zh, en, math = "zh", "en", "math"
    proof = (zh, "证明")
    letter = ((zh, "字母"), (en, "E"))
    measurable = ((zh, "设"), (math, "E"), (zh, "可测"))
    definition = ((en, "Let"), (math, "a"), (en, "be"), (en, "a"), (en, "real"), (en, "number"))
    phrases = [
        (proof, (en, "Let"), (math, "x∈E")),
        (*measurable, *letter),
        definition,
        (*letter, *measurable),
        ((zh, "字母"), (en, "x"), (zh, "设"), (math, "x∈E")),
        ((zh, "设"), (math, "x∈E"), (zh, "字母"), (en, "x")),
        (proof, *definition, (zh, "且"), (math, "x∈E")),
        ((zh, "字母"), (en, "a"), (zh, "令"), (math, "a=1+2")),
        (proof, (en, "Let"), (math, "a=1"), (zh, "则"), (math, "a+1=2")),
    ]
    return [line(words, demo=True) for words in phrases[:3]] + [line(words) for words in phrases]


def joined_demo():
    """One contact crosses from a Chinese character to the next English word."""
    sample = line([("zh", "证明"), ("en", "Let"), ("math", "x∈E")])
    i = next(g["ids"][0] for g in sample["glyphs"] if g["role"] == "en")
    strokes = sample["strokes"]
    first, second = strokes[i-1:i+1]
    bridge = [[a+(b-a)*j/12 for a, b in zip(first[-1], second[0])] for j in range(1, 12)]
    return strokes[:i-1]+[first+bridge+second]+strokes[i+1:]


def variations(repeats=5):
    """Perturb spacing, baseline, scale, slant and point positions, preserving IDs."""
    state = 20030213

    def noise():
        # Reproduce the same 32-bit sequence as the browser-side development probe.
        nonlocal state
        state = (1664525 * state + 1013904223) % 2**32
        return state / 2**32 - .5

    for sample in examples():
        for _ in range(repeats):
            out = [None] * len(sample["strokes"])
            for glyph in sample["glyphs"]:
                ids = glyph["ids"]
                xs = [x for i in ids for x, _ in sample["strokes"][i]]
                cx = (min(xs) + max(xs)) / 2
                dx, dy = 6 * noise(), 10 * noise()
                sx, sy, slope = 1 + .28 * noise(), 1 + .30 * noise(), .34 * noise()
                for i in ids:
                    out[i] = [[cx + dx + (x - cx)*sx + (y - 30)*slope + noise(),
                               dy + 30 + (y - 30)*sy + noise()] for x, y in sample["strokes"][i]]
            yield out, sample["labels"]
