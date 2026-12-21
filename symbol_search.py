"""Isolated symbol recognition with a kernel ridge classifier on HOG features."""
from collections import defaultdict
from functools import lru_cache
import hashlib
from io import BytesIO
import tarfile

import cv2
import numpy as np
from PIL import Image

from math_assets import ROOT, SYMBOLS_FILE, SYMBOLS_HASH
from math_samples import records, ink_png, parse_ink
from ocr import InputError

INDEX = ROOT / "models" / "mw-symbols-v1.npz"
CLASSIFIER = ROOT / "models" / "mw-kernel-v1.npz"


def unit(x):
    return x.ravel() / max(float(np.linalg.norm(x)), 1e-6)


def feature(image):
    gray = np.asarray(image.convert("L"))
    border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
    ink = (255-gray) if np.median(border) > 127 else gray
    if np.ptp(ink) < 20:
        raise InputError("没有检测到清晰的笔迹。")
    _, mask = cv2.threshold(ink, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    x, y, w, h = cv2.boundingRect(mask)
    if not w or not h:
        raise InputError("请写下一个数学符号。")
    # Partially normalize aspect ratio without turning thin strokes into squares.
    scale = 32 / max(w, h)
    width, height = [max(2, round(32 * (side * scale / 32)**0.75)) for side in (w, h)]
    line = cv2.resize(mask[y:y+h, x:x+w], (width, height), interpolation=cv2.INTER_AREA)
    a = np.zeros((40, 40), dtype=np.float32)
    left, top = (40-width)//2, (40-height)//2
    a[top:top+height, left:left+width] = line / 255.
    a = cv2.GaussianBlur(a, (5, 5), 0.9)
    dx = cv2.Sobel(a, cv2.CV_32F, 1, 0)
    dy = cv2.Sobel(a, cv2.CV_32F, 0, 1)
    mag, angle = cv2.cartToPolar(dx, dy)
    bins = angle * (8/np.pi)
    low = np.floor(bins).astype(np.int32)
    mix = bins - low
    hist = np.zeros((40, 40, 8), np.float32)
    np.put_along_axis(hist, (low % 8)[..., None], (mag * (1-mix))[..., None], axis=2)
    np.put_along_axis(hist, ((low+1) % 8)[..., None], (mag * mix)[..., None], axis=2)
    pooled = cv2.resize(hist, (5, 5), interpolation=cv2.INTER_AREA)
    return unit(np.concatenate([unit(np.sqrt(pooled)), 0.72 * unit(cv2.resize(a, (10, 10),
                                                        interpolation=cv2.INTER_AREA))]))


def build_index():
    if INDEX.exists():
        return
    excluded = {key for key, _, _ in records("symbols")}
    classes = defaultdict(list)
    digest = hashlib.sha256()
    with tarfile.open(SYMBOLS_FILE) as archive:
        for item in archive:
            raw = archive.extractfile(item).read()
            digest.update(raw)
            key, label, strokes = parse_ink(raw)
            if key not in excluded:
                classes[label].append((key, strokes))
    if digest.hexdigest() != SYMBOLS_HASH:
        raise ValueError("Unexpected MathWriting symbol data")
    keys, features, labels, holdout = [], [], [], []
    for label, group in sorted(classes.items()):
        # Deterministic split within class. Singletons can only be references.
        group.sort(key=lambda pair: hashlib.sha256(pair[0].encode()).digest())
        n = min(len(group)-1, max(1, round(len(group)*0.2)))
        for i, (key, strokes) in enumerate(group):
            with Image.open(BytesIO(ink_png(strokes))) as image:
                features.append(feature(image))
            keys.append(key)
            labels.append(label)
            holdout.append(i < n)
    INDEX.parent.mkdir(exist_ok=True)
    np.savez_compressed(INDEX, keys=keys, x=features, y=labels, held=holdout)


@lru_cache(maxsize=1)
def index():
    with np.load(INDEX, allow_pickle=False) as data:
        mask = ~data["held"]
        return data["x"][mask], data["y"][mask]


def nearest(query):
    vectors, labels = index()
    scores = np.einsum("ij,j->i", vectors, query)
    best = []
    for pos in np.argsort(-scores):
        label = str(labels[pos])
        if label not in best:
            best.append(label)
            if len(best) == 3:
                break
    return best


def fit(vectors, labels, gamma=2.0, regularization=0.03):
    """Only reference rows enter the kernel matrix. Each class has its own output."""
    classes, y = np.unique(labels, return_inverse=True)
    kernel = vectors @ vectors.T
    kernel -= 1
    kernel *= gamma
    np.exp(kernel, out=kernel)
    kernel[np.diag_indices(len(vectors))] += regularization
    weights = np.linalg.solve(kernel, np.eye(len(classes), dtype=np.float32)[y])
    return classes, weights


def build_classifier():
    build_index()
    if CLASSIFIER.exists():
        return
    classes, weights = fit(*index())
    np.savez_compressed(CLASSIFIER, classes=classes, weights=weights,
                        index_hash=hashlib.sha256(INDEX.read_bytes()).hexdigest())


@lru_cache(maxsize=1)
def classifier():
    build_classifier()
    with np.load(CLASSIFIER, allow_pickle=False) as data:
        if str(data["index_hash"]) != hashlib.sha256(INDEX.read_bytes()).hexdigest():
            raise ValueError("Symbol references have changed. Rebuild the classifier.")
        return data["classes"], data["weights"]


def rank(query):
    classes, weights = classifier()
    vectors, _ = index()
    similarity = np.einsum("ij,j->i", vectors, query)
    kernel = np.exp(2.0 * (similarity - 1))
    scores = np.einsum("i,ij->j", kernel, weights)
    return classes[np.argsort(-scores)[:3]].tolist()


def candidates(image):
    return rank(feature(image))
