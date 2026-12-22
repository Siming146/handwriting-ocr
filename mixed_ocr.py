"""Single-line mixed handwriting: locate text, recover isolated ink, decode formula crops."""
from dataclasses import dataclass
from io import BytesIO
import re
from threading import Lock
from time import perf_counter

import cv2
import numpy as np
from PIL import Image, ImageOps

from math_ocr import recognize_math
from ocr import InputError, line_with_positions, read_image
from symbol_search import candidates

LOCK = Lock()
HAN = re.compile(r"[\u3400-\u9fff]")
OPERATORS = re.compile(r"[=≠≡∈∉⊂⊆∑∫∏∞±×÷<>≤≥→∪∩∀∃∂∅∇∝≈]|^√|(?<=\w)[+^*/−](?=\w)")
FUNCTION = re.compile(r"(?i)^(?:sin|cos|tan|lim|log|ln|exp|sup|inf|max|min)\b")
RELATIONS = {r"\in", r"\notin", r"\subset", r"\subseteq", r"\supset", r"\leq", r"\geq",
             r"\neq", r"\approx", r"\equiv", r"\to", r"\cup", r"\cap"}
PUNCT = "，。；：！？、,;:!?"
# Ordinary language cues for a single variable. A topic like 'math' alone is insufficient.
INTRO = re.compile(r"(?:设|令|取|记|若|当|变量|函数|数列|集合|实数|常数|对任意|"
                   r"\b(?:let|where|variable|constant|integer|set|function|number))\s*$", re.I)
PREDICATE = re.compile(r"\s*(?:为|是|满足|可测|可积|收敛|趋于|连续|有界|属于|"
                       r"(?:be|denotes|tends|converges|satisfies|is\s+(?:real|positive|negative|measurable|finite))\b)", re.I)
LITERAL = re.compile(r"(?:字母|拼写|字符|大写|小写|\b(?:letter|spell|type|write))\s*$", re.I)


@dataclass
class Glyph:
    text: str
    x: float
    space: bool = False
    hint: str = ""
    recovered: bool = False
    placeholder: bool = False


def line_image(image):
    gray = image.convert("L")
    if gray.width > 2400 or gray.height > 1200:
        gray.thumbnail((2400, 1200), Image.Resampling.LANCZOS)
    a = np.asarray(gray)
    if np.ptp(a) < 20:
        raise InputError("没有检测到清晰的笔迹。")
    if np.median(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])) < 128:
        gray = ImageOps.invert(gray)
    _, mask = cv2.threshold(np.asarray(gray), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    x, y, w, h = cv2.boundingRect(mask)
    if not w or not h:
        raise InputError("请写一行文字或公式。")
    pad = max(4, int(h * .20))
    if w > 64 * (h + 2*pad):
        raise InputError("笔迹过长或过细，请分段识别。")
    cropped = ImageOps.expand(gray.crop((x, y, x+w, y+h)), pad, fill=255)
    return cropped, np.pad(mask[y:y+h, x:x+w], pad), h


def read_positions(line, size="small"):
    # RapidOCR's word_cols are CTC time indices, not pixel coordinates.
    result = line_with_positions(line, size)
    if not result.txts or not result.txts[0].strip():
        return "", []
    plain = result.txts[0]
    if not getattr(result, "word_results", None) or result.word_results[0] is None:
        return plain, []
    info = result.word_results[0]
    columns = [x for group in info.word_cols for x in group]
    chars = list(re.finditer(r"\S", plain))
    if len(columns) != len(chars) or not info.line_txt_len:
        return plain, []
    glyphs = [Glyph(m.group(), (c+.5) * line.width / info.line_txt_len,
                    m.start() > 0 and plain[m.start()-1].isspace()) for c, m in zip(columns, chars)]
    return plain, glyphs


def isolated_ink(line, mask, height, glyphs):
    """Recover a separated glyph the text decoder omitted. Never use sample IDs or labels."""
    runs = np.diff(np.r_[0, mask.any(axis=0), 0])
    starts, ends = np.flatnonzero(runs == 1), np.flatnonzero(runs == -1)
    for i, (left, right) in enumerate(zip(starts, ends)):
        if right-left < .12*height or right-left > 1.6*height:
            continue
        before = left-ends[i-1] if i else height
        after = starts[i+1]-right if i+1 < len(starts) else height
        if min(before, after) < max(3, .12*height):
            continue
        if cv2.boundingRect(mask[:, left:right])[3] < .48*height:
            continue
        near = [c for c in glyphs if left-.09*height <= c.x <= right+.09*height]
        if len(near) > 1:
            continue
        prefix = "".join(c.text for c in glyphs if c.x < left-.09*height)
        suffix = "".join(c.text for c in glyphs if c.x > right+.09*height)
        variable_slot = INTRO.search(prefix) and PREDICATE.match(suffix)
        if (near and HAN.match(near[0].text) and near[0].text not in "一二三"
                and not variable_slot and not LITERAL.search(prefix)):
            continue
        crop = line.crop((int(left)-2, 0, int(right)+2, line.height))
        choices = candidates(crop)
        guess = choices[0]
        # Prefer a letter in an explicit letter slot or a gap between two English words.
        if not near and (LITERAL.search(prefix) or (
                re.search("[a-zA-Z]{2}$", prefix) and re.match("[a-zA-Z]{2}", suffix)
                and min(before, after) > .4*height)):
            guess = next((s for s in choices if re.fullmatch("[a-zA-Z]", s)), guess)
        if near:
            near[0].hint = guess
            if (variable_slot and HAN.match(near[0].text) and re.fullmatch("[A-Za-z]", guess)
                    and min(before, after) > .18*height):
                near[0].text = guess
                near[0].recovered = True
            elif (len(choices) > 1 and choices[1] in RELATIONS and INTRO.search(prefix[:-1])
                  and re.search("[a-zA-Z0-9]$", prefix) and re.match("[a-zA-Z0-9]", suffix)):
                near[0].hint = choices[1]
        elif (guess in RELATIONS and re.search(r"[a-zA-Z0-9)]$", prefix)
              and re.match(r"[a-zA-Z0-9(]", suffix)):
            # The placeholder only sets the crop boundaries. Re-read the original pixels.
            glyphs.append(Glyph("=", (left+right)/2, hint=guess, recovered=True, placeholder=True))
        elif re.fullmatch(r"[a-zA-Z0-9]", guess) and glyphs:
            glyphs.append(Glyph(guess, (left+right)/2, hint=guess, recovered=True))
        glyphs.sort(key=lambda item: item.x)


def single_variable(left, right):
    if LITERAL.search(left):
        return False
    return bool(INTRO.search(left) or PREDICATE.match(right))


def classify(chars):
    """Return non-overlapping math intervals, measured in non-space characters."""
    compact = "".join(c.text for c in chars)
    spaced = "".join((" " if c.space else "") + c.text for c in chars)
    offsets = [m.start() for m in re.finditer(r"\S", spaced)]
    regions = []
    start = None
    depth = 0
    for i in range(len(chars)+1):
        char = chars[i].text if i < len(chars) else ""
        if char and char in "(（[{":
            depth += 1
        if char and char in ")）]}":
            depth = max(0, depth-1)
        delimiter = not char or (char in PUNCT and not depth)
        if HAN.match(char):
            # A horizontal operator embedded between formula operands can look like a numeral.
            delimiter = not (char in "一二三" and i and i+1 < len(chars)
                             and re.match(r"[\w)]", compact[i-1], re.ASCII)
                             and re.match(r"[\w(]", compact[i+1], re.ASCII))
        if not delimiter and char != ".":
            if start is None:
                start = i
            continue
        if char == "." and i and i+1 < len(chars) and compact[i-1].isdigit() and compact[i+1].isdigit():
            continue
        if start is None:
            continue
        a, b = start, i
        start = None
        expr = compact[a:b]
        # Word boundaries come from the text decoder. Trim prose next to an explicit relation.
        ops = [m.start() for m in OPERATORS.finditer(expr)]
        ops.extend(j for j in range(1, len(expr)-1) if expr[j] in "一二三")
        if len(expr) == 3 and chars[a+1].hint in RELATIONS:
            if not expr.isupper() or expr[1] == expr[2] or chars[a].hint == r"\times":
                ops.append(1)
        equation = None
        if ops or FUNCTION.match(expr):
            left, right = min(ops or [0])+a, max(ops or [0])+a
            words = spaced[offsets[a]:offsets[b-1]+1]
            original_a = a
            for word in re.finditer(r"[a-zA-Z]{2,}", words):
                lo = original_a + len(words[:word.start()].replace(" ", ""))
                hi = lo + len(word.group())
                if FUNCTION.match(word.group()) or re.fullmatch(r"d[A-Za-z]", word.group()):
                    continue
                if hi <= left and hi < b and chars[hi].space:
                    a = hi
                elif lo > right and chars[lo].space:
                    b = lo
                    break
            if a < b:
                equation = (a, b)
                regions.append(equation)
            # There may be another variable in the prose that surrounds this equation.
            a, b = original_a, i
        for j in range(a, b):
            if equation and equation[0] <= j < equation[1]:
                continue
            c = chars[j]
            if not re.match(r"[A-Za-zα-ωΑ-Ω]", c.text):
                continue
            separate = (j == a or c.space) and (j+1 == b or chars[j+1].space)
            if separate and single_variable(spaced[:offsets[j]], spaced[offsets[j]+1:]):
                regions.append((j, j+1))
    return sorted(regions)


def correct_spacing(glyphs):
    """Separate pen-written standalone letters from adjacent Latin words."""
    for j, c in enumerate(glyphs):
        if (0 < j < len(glyphs)-1 and c.space and c.text.isupper() and c.hint
                and glyphs[j-1].text.isupper() and glyphs[j+1].text.isupper()
                and not glyphs[j+1].space):
            c.space = False
        if not re.fullmatch("[A-Za-z]", c.hint):
            continue
        if (c.text in "{[(" and j and j+1 < len(glyphs)
                and HAN.match(glyphs[j-1].text) and HAN.match(glyphs[j+1].text)):
            c.text = c.hint
            c.recovered = True
        if not c.recovered and c.hint.lower() != c.text.lower():
            continue
        if j and j+1 < len(glyphs) and glyphs[j-1].text.islower() and glyphs[j+1].text.islower():
            if not c.recovered and not c.text.isupper():
                continue
        elif not c.recovered:
            continue
        if j and glyphs[j-1].text.isascii() and glyphs[j-1].text.isalpha():
            c.space = True
        if j+1 < len(glyphs) and glyphs[j+1].text.isascii() and glyphs[j+1].text.isalpha():
            glyphs[j+1].space = True
        if c.recovered or c.text.isupper():
            c.text = c.hint


def boundary(mask, glyphs, i):
    if i == 0:
        return 0
    if i == len(glyphs):
        return mask.shape[1]
    left, right = glyphs[i-1].x, glyphs[i].x
    mid = int((left+right)/2)
    cols = np.arange(int(left)+1, int(right))
    if not len(cols):
        return mid
    density = (mask[:, cols] > 0).sum(axis=0)
    return int(cols[np.argmin(density + np.abs(cols-mid)*.05)])


def as_png(image):
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


STRUCTURE = re.compile(r"\\(?:int|sum|prod|frac|sqrt|lim|bigcup|bigcap|in|subseteq|forall|exists)\b|[=<>^_]")


def standalone(line, plain, glyphs):
    """A CTC text decoder often drops 2-D equations or reduces them to one digit."""
    if not plain:
        return True
    if HAN.search(plain) or len(plain.split()) >= 3:
        return False
    if len(glyphs) <= 1 and line.width < 1.8 * line.height:
        return False
    return len(glyphs) < 4 or not re.fullmatch(r"[a-zA-Z]+[.?!]?", plain.strip())


def recognize_mixed(raw):
    with LOCK:
        start = perf_counter()
        line, mask, h = line_image(read_image(raw))
        plain, chars = read_positions(line)
        if len(plain.strip()) <= 1 and (line.width < 1.7 * line.height or plain.strip() in ("一", "二", "三")):
            choices = candidates(line)
            keep_han = bool(HAN.search(plain))
            return {"text": plain if keep_han else "$"+choices[0]+"$", "plain": plain,
                    "alternatives": ["$"+c+"$" for c in (choices if keep_han else choices[1:])],
                    "warnings": ["单个字形缺少上下文，已列出数学候选。"],
                    "elapsed_ms": round((perf_counter()-start)*1000, 1)}
        if plain and not chars:
            return {"text": plain, "plain": plain, "warnings": ["定位不稳定，仅保留文字结果。"],
                    "elapsed_ms": round((perf_counter()-start)*1000, 1)}
        isolated_ink(line, mask, h, chars)
        correct_spacing(chars)
        regions = classify(chars)
        if not regions and standalone(line, plain, chars):
            try:
                math = recognize_math(as_png(line))["latex"]
            except InputError:
                if not plain:
                    raise
                math = ""
            if math and (not plain or (STRUCTURE.search(math) and r"\text" not in math)):
                return {"text": "$"+math+"$", "plain": plain,
                        "warnings": ["按整条公式识别，请核对结构。"],
                        "elapsed_ms": round((perf_counter()-start)*1000, 1)}
        if len(regions) > 12:
            raise InputError("这行的公式过多，请分段识别。")
        chunks, warnings = [], []

        def text(part):
            return "".join((" " if c.space else "") + c.text for c in part if not c.placeholder)

        previous = 0
        for left, right in regions:
            chunks.append(text(chars[previous:left]))
            if chars and chars[left].space:
                chunks.append(" ")
            if right-left == 1 and chars[left].text.isalpha():
                value = chars[left].text
            else:
                lo = boundary(mask, chars, left)
                hi = boundary(mask, chars, right)
                crop = ImageOps.expand(line.crop((lo, 0, hi, line.height)), 6, fill=255)
                try:
                    value = recognize_math(as_png(crop))["latex"]
                except InputError:
                    if not chars:
                        raise
                    value = ""
                    warnings.append("有公式未能解码，已保留文字候选。")
            if value and "$" not in value:
                chunks.append("$"+value+"$")
            else:
                chunks.append(text(chars[left:right]).lstrip())
            previous = right
        chunks.append(text(chars[previous:]))
        if any(c.recovered for c in chars):
            warnings.append("已用单符号模型复核独立笔迹，请核对。")
        value = "".join(chunks).strip()
        if not value:
            raise InputError("没有辨认出内容，请将笔迹裁成单行。")
        return {"text": value, "plain": plain, "warnings": warnings,
                "elapsed_ms": round((perf_counter()-start)*1000, 1)}
