"""Compare mixed-line decoders, preserving math delimiters and literal text separately."""
import argparse
import json
import re
import tarfile
from pathlib import Path
from statistics import median

import numpy as np
from PIL import ImageFont

from math_assets import SYMBOLS_FILE
from math_samples import parse_ink, records
from mixed_ocr import recognize_mixed
from ocr import InputError, recognize
from probe_context import DEFAULT_FONT, OUTPUT, PAIRS, render
from probe_regions import cases
from symbol_search import INDEX

# Additional regression cases with held-out symbols. The decoder only receives pixels.
CHECKS = [
    ("E", "令□为闭集", "令$E$为闭集"),
    ("x", "设□为实数", "设$x$为实数"),
    ("a", "Let □ be positive.", "Let $a$ be positive."),
    ("a", "I read □ theorem.", "I read a theorem."),
    ("n", "字母□在这里", "字母n在这里"),
    (r"\equiv", "若g(t)□1", r"若$g(t)\equiv1$"),
    (r"\in", "若t□B", r"若$t\in B$"),
    (r"\gamma", "令y=□+2", r"令$y=\gamma+2$"),
    (r"\int", "G=□g dt", r"$G=\int gdt$"),
    (r"\theta", "cos□=1", r"$\cos\theta=1$"),
]


def canon(s):
    # Ignore spacing, comma width, TeX spacing and purely typographic wrappers.
    s = re.sub(r"\\(?:left|right)\b|\\[,!;:]|~", "", s)
    s = re.sub(r"\\(?:mathrm|mathsf|text)\s*\{([^{}]*)\}", r"\1", s)
    return "".join(s.split()).replace("，", ",")


def probe_lines():
    symbols = {k: (label, strokes) for k, label, strokes in records("symbols") if k in PAIRS}
    for name in ("simkai.ttf", "simsun.ttc", "msyh.ttc"):
        font = ImageFont.truetype(str(DEFAULT_FONT.parent / name), 54)
        for k, (math, prose, alt) in PAIRS.items():
            label, strokes = symbols[k]
            for group, a, b, gap, first in cases(k, font):
                raw, _ = render(strokes, a, font, b, gap)
                if group == "sentence":
                    truth = "Let $a$ be a real number." if first else "Take a number $a$."
                elif label in ("E", "a"):
                    truth = (a.replace("□", "$"+label+"$" if first else label) +
                             b.replace("□", label if first else "$"+label+"$"))
                else:
                    math_line = "$"+math.replace("□", label)+"$"
                    text_line = prose.replace("□", alt)
                    truth = "，".join([math_line, text_line] if first else [text_line, math_line])
                yield "development", k, name, truth, raw


def held_ink(labels_to_read):
    with np.load(INDEX, allow_pickle=False) as data:
        labels, ids, held = data["y"], data["keys"], data["held"]
    chosen = {label: ids[held & (labels == label)][:5] for label in labels_to_read}
    wanted = {key for group in chosen.values() for key in group}
    strokes = {}
    with tarfile.open(SYMBOLS_FILE) as archive:
        for item in archive:
            if Path(item.name).stem in wanted:
                key, _, ink = parse_ink(archive.extractfile(item).read())
                strokes[key] = ink
    return chosen, strokes


def check_lines():
    font = ImageFont.truetype(str(DEFAULT_FONT), 54)
    chosen, strokes = held_ink({label for label, _, _ in CHECKS})
    for label, frame, truth in CHECKS:
        for key in chosen[label]:
            raw, _ = render(strokes[key], frame, font)
            yield "check", str(key), frame, truth, raw


def paired_lines():
    """Two occurrences of identical ink per line. Swap the roles in a second line."""
    font = ImageFont.truetype(str(DEFAULT_FONT), 54)
    frames = {
        "A": ("集合□有界", "大写□怎么写"),
        "B": ("若□可积", "字母□的读音"),
        "M": ("取□为上界", "写出大写□"),
        "c": ("Let □ be finite", "print □ here"),
        "f": ("函数□连续", "小写□怎么写"),
        "k": ("Let □ be odd", "type □ here"),
    }
    chosen, strokes = held_ink(frames)
    for label, (math, prose) in frames.items():
        for key in chosen[label]:
            hashes = set()
            for first in (True, False):
                a, b = (math, prose) if first else (prose, math)
                sep = ", " if a.replace("□", "").isascii() else "，"
                raw, digest = render(strokes[key], a+sep, font, b, gap=600)
                hashes.add(digest)
                expected = sep.join(part.replace("□", "$"+label+"$" if part == math else label)
                                    for part in (a, b))
                yield "paired", str(key), a + sep + b, expected, raw
            assert len(hashes) == 1


def score(value, truth):
    expected = re.findall(r"\$([^$]+)\$", truth)
    actual = re.findall(r"\$([^$]+)\$", value)
    return {
        "full": canon(value) == canon(truth),
        "has_math": bool(expected),
        "detected": bool(actual),
        "math_exact": bool(expected) and list(map(canon, expected)) == list(map(canon, actual))
    }


def roles_match(value, template, truth):
    """In paired Latin-letter trials, ignore letter identity but require both slots and the frame."""
    lead, middle, tail = canon(template).split("□")
    math, prose = r"\$[a-zA-Z]\$", r"[a-zA-Z]"
    first, second = (math, prose) if canon(truth).startswith(lead+"$") else (prose, math)
    pattern = re.escape(lead) + first + re.escape(middle) + second + re.escape(tail)
    return bool(re.fullmatch(pattern, canon(value)))


def personal_lines(path):
    """A private UTF-8 TSV of filenames and human-marked reference lines."""
    for number, row in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not row.strip():
            continue
        name, tab, expected = row.partition("\t")
        if not tab or not name or not expected.strip() or expected.count("$") % 2:
            raise ValueError(f"第 {number} 行需要图片路径、制表符和公式标记成对的参考文字。")
        yield "personal", str(number), name, expected, (path.parent / name).read_bytes()


def evaluate(include_unirec=False, personal=None):
    rows = []
    if personal:
        lines = personal_lines(personal)
    else:
        from itertools import chain
        lines = chain(probe_lines(), check_lines(), paired_lines())
    for group, key, source, truth, raw in lines:
        methods = {}
        try:
            methods["plain"] = recognize(raw, "line")["text"]
        except InputError:
            methods["plain"] = ""
        try:
            pred = recognize_mixed(raw)
            methods["mixed"] = pred["text"]
        except InputError:
            pred = {"elapsed_ms": None}
            methods["mixed"] = ""
        if include_unirec:
            from probe_unirec import recognize_unirec
            try:
                value = recognize_unirec(raw)
                methods["unirec"] = re.sub(r"\\[()\[\]]", "$", value)
            except InputError:
                methods["unirec"] = ""
        rows.append(dict(group=group, key=key, source=source, truth=truth, methods=methods,
                         elapsed_ms=pred["elapsed_ms"]))
    if not rows:
        raise ValueError("未找到待评测的行。")
    for group in dict.fromkeys(r["group"] for r in rows):
        subset = [r for r in rows if r["group"] == group]
        times = [r["elapsed_ms"] for r in subset if r["elapsed_ms"] is not None]
        print(group, len(subset), "median ms", median(times) if times else None)
        for method in rows[0]["methods"]:
            scores = [score(r["methods"][method], r["truth"]) for r in subset]
            if method == "plain":
                # This output has no role labels. Do not score it against marked-up text.
                continue
            print(method, "full", sum(x["full"] for x in scores),
                  "math_exact", sum(x["math_exact"] for x in scores), "/", sum(x["has_math"] for x in scores),
                  "false math", sum(x["detected"] and not x["has_math"] for x in scores))
            if group == "paired":
                pairs, roles = {}, {}
                for r, s in zip(subset, scores):
                    pairs.setdefault(r["key"], []).append(s["full"])
                    ok = roles_match(r["methods"][method], r["source"], r["truth"])
                    roles.setdefault(r["key"], []).append(ok)
                assert all(len(vals) == 2 for vals in pairs.values())
                print(method, "both orders exact", sum(map(all, pairs.values())), "/", len(pairs))
                print(method, "both orders role placement", sum(map(all, roles.values())), "/", len(roles))
    OUTPUT.mkdir(exist_ok=True)
    filename = "mixed-personal.json" if personal else "mixed-lines.json"
    (OUTPUT / filename).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--unirec", action="store_true", help="Run the optional comparison model too")
    parser.add_argument("--personal", type=Path, help="Evaluate only this TSV of labeled note lines")
    args = parser.parse_args()
    if args.unirec:
        from probe_unirec import sessions
        sessions()
    evaluate(args.unirec, args.personal)
