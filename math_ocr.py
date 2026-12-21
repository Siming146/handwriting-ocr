"""Handwritten math to LaTeX with Wei Zhuo's screen2tex student, local CPU inference."""
import argparse
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import perf_counter

import numpy as np
import onnxruntime as ort
from PIL import Image

from math_assets import MODEL
from ocr import InputError, MAX_BYTES, read_image
from symbol_search import candidates

LOCK = Lock()


def prepare(image):
    gray = image.convert("L")
    w, h = gray.size
    ratio = min(1, 1000 / math.sqrt(w * h))
    small = gray.resize((max(1, round(w * ratio)), max(1, round(h * ratio))), Image.Resampling.BOX)
    pixels = np.asarray(small, dtype=np.int16)
    bg = int(np.median(np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))))
    padded = np.pad(pixels - bg, ((0, -small.height % 4), (0, -small.width % 4)))
    blocks = padded.reshape(padded.shape[0] // 4, 4, -1, 4)
    active = (np.abs(blocks.mean((1, 3))) > 16) | (np.abs(blocks).max((1, 3)) > 48)
    ys, xs = np.where(active)
    if not len(xs):
        raise InputError("没有检测到笔迹，请写下符号或选择更清晰的图片。")
    x0, y0 = int(xs.min() * 4 / ratio), int(ys.min() * 4 / ratio)
    x1, y1 = int((xs.max()+1) * 4 / ratio), int((ys.max()+1) * 4 / ratio)
    margin = round(0.1 * min(x1-x0, y1-y0)) + 2
    gray = gray.crop((max(x0-margin, 0), max(y0-margin, 0), min(w, x1+margin), min(h, y1+margin)))
    w, h = gray.size
    s = min(1600/w, 1600/h, max(32/h, min(math.sqrt(80000/(w*h)), 3)))
    gray = gray.resize((max(1, round(w*s)), max(1, round(h*s))), Image.Resampling.BILINEAR)
    a = np.pad(np.asarray(gray), ((0, -gray.height % 16), (0, -gray.width % 16)), constant_values=bg)
    if bg < 128:
        a = 255 - a
    return a[None, None].astype(np.float32) / 127.5 - 1


def detokenize(pieces):
    text = bytearray()
    control = False
    for token in pieces:
        if re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", token):
            text.append(int(token[3:5], 16))
        else:
            if control and re.match("[A-Za-z]", token):
                text.append(32)
            text.extend((" " if token == "<sp>" else token).encode())
        control = bool(re.fullmatch(r"\\[a-zA-Z]+", token))
    return text.decode(errors="replace").strip()


@lru_cache(maxsize=1)
def sessions():
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    opts.inter_op_num_threads = 1
    tokens = json.loads((MODEL / "vocab.json").read_bytes())["tokens"]

    def load(part):
        return ort.InferenceSession(str(MODEL / f"{part}.int8.onnx"), sess_options=opts,
                                    providers=["CPUExecutionProvider"])
    return load("encoder"), load("decoder"), tokens


def decode(image):
    pixels = prepare(image)
    enc, dec, vocab = sessions()
    state = {key.name: value for key, value in
             zip(enc.get_outputs(), enc.run(None, {"img": pixels}))}
    for x in dec.get_inputs():
        if x.name.startswith("past_"):
            state[x.name] = np.empty((1, 6, 0, 64), dtype=np.float32)
    token = 1
    pieces = []
    for _ in range(256):
        state["ids"] = np.array([[token]], dtype=np.int64)
        scores, *cache = dec.run(None, state)
        logits = scores[0, -1]
        token = int(logits.argmax())
        if token == 2:
            break
        if token in (0, 1, 3):
            raise InputError("存在无法解码的笔迹，请裁紧图片或分段重试。")
        pieces.append(vocab[token])
        for info, value in zip(dec.get_outputs()[1:], cache):
            state[info.name.replace("present_", "past_")] = value
    else:
        raise InputError("公式过长或出现重复输出，请只保留一条较短公式。")
    latex = detokenize(pieces)
    if not latex:
        raise InputError("未识别出公式，请检查图片。")
    return latex


def recognize_math(raw, mode="formula"):
    if mode not in ("formula", "symbol"):
        raise InputError("请选择公式或单符号模式。")
    with LOCK:
        start = perf_counter()
        image = read_image(raw)
        if mode == "symbol":
            latex, *alternatives = candidates(image)
        else:
            latex, alternatives = decode(image), []
        return {"latex": latex, "alternatives": alternatives, "mode": mode,
                "elapsed_ms": round((perf_counter() - start) * 1000, 1)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="单个手写数学符号或一条公式转 LaTeX")
    parser.add_argument("image", type=Path)
    parser.add_argument("--mode", choices=["formula", "symbol"], default="formula")
    args = parser.parse_args()
    with args.image.open("rb") as f:
        print(json.dumps(recognize_math(f.read(MAX_BYTES + 1), args.mode), ensure_ascii=False))
