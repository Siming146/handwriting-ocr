"""Direct online-ink classification of an isolated mathematical symbol on CPU.

A stroke is a list of [x, y] or [x, y, time, pressure] points, ordered from
pen-down to pen-up. Y increases downwards. The classifier uses xy, order and
pen lifts only. Its training data has no reliable pressure channel.
"""
import base64
from functools import lru_cache
import hashlib
from pathlib import Path
import tarfile
from tempfile import NamedTemporaryFile
from threading import Lock

import numpy as np

from math_assets import ROOT, SYMBOLS_FILE, SYMBOLS_HASH
from math_samples import parse_ink
from ocr import InputError
from symbol_search import INDEX, fit, unit

MODEL = ROOT / "models" / "mw-trajectory-v1.npz"
_BUILD_LOCK = Lock()


def _sample(points):
    """Subdivide one stroke along its arc, avoiding artificial pen-up lines."""
    x, y = points.T
    arc = np.r_[0., np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    length = arc[-1]
    n = min(2048, max(2, round(32 * length)))
    positions = np.linspace(0, length, n + 1)
    u = np.interp(positions, arc, x)
    v = np.interp(positions, arc, y)
    # Give a short tap some weight even if the sampled pen never moved.
    return np.stack([(u[:-1] + u[1:]) / 2, (v[:-1] + v[1:]) / 2,
                     np.diff(u), np.diff(v), np.full(n, max(.1, length) / n)])


def _directions(x, y, dx, dy, weight):
    """Linearly split each directed segment across position and angle bins."""
    gx, gy = np.clip((np.stack((x, y)) + .5) * 4, 0, 4 - 1e-6)
    angle = np.arctan2(dy, dx) * (4 / np.pi)
    ix, iy, ia = [np.floor(k).astype(int) for k in (gx, gy, angle)]
    fx, fy, fa = gx - ix, gy - iy, angle - ia
    base = ix + 5 * iy
    cells = np.stack([base, base + 1, base + 5, base + 6])
    mass = weight * np.stack([(1-fx)*(1-fy), fx*(1-fy), (1-fx)*fy, fx*fy])
    hist = np.bincount((cells * 8 + ia % 8).ravel(), (mass * (1-fa)).ravel(), minlength=200)
    hist += np.bincount((cells * 8 + (ia+1) % 8).ravel(), (mass * fa).ravel(), minlength=200)
    return hist.reshape(25, 8)


def feature(strokes):
    """Return one unit vector without rasterizing any part of the input."""
    try:
        valid_size = 1 <= len(strokes) <= 128 and sum(map(len, strokes)) <= 65536
    except TypeError as exc:
        raise InputError("笔迹坐标格式有误。") from exc
    if not valid_size:
        raise InputError("请只选择一个符号的笔迹。")
    try:
        parts = [np.asarray([p[:2] for p in stroke], dtype=np.float64) for stroke in strokes]
        xy = np.concatenate(parts)
    except (IndexError, TypeError, ValueError, OverflowError) as exc:
        raise InputError("笔迹坐标格式有误。") from exc
    if xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all() or np.abs(xy).max() > 1e9:
        raise InputError("无效的笔迹坐标。")
    size = np.ptp(xy, axis=0)
    center = xy.min(axis=0) + .5 * size
    scale = size.max() or 1.
    # Partial aspect normalization, with a floor for thin operators.
    factors = scale * np.maximum(size / scale, .12) ** .4
    pieces = [_sample((part - center) / factors) for part in parts]
    x, y, dx, dy, weight = np.concatenate(pieces, axis=1)
    hist = _directions(x, y, dx, dy, weight)
    undirected = hist[:, :4] + hist[:, 4:]

    # Preserve pen order separately from the spatial direction statistics.
    steps = np.linspace(0, len(x)-1, 32)
    grid = np.arange(len(x))
    px, py, vx, vy = (np.interp(steps, grid, a) for a in (x, y, dx, dy))
    count = np.zeros(10)
    count[min(len(strokes), 9)] = 1
    descriptor = np.concatenate([
        unit(np.sqrt(hist)), .7 * unit(np.sqrt(undirected)), .4 * unit(np.sqrt(hist.sum(axis=1))),
        .55 * unit(np.stack([px, py])), .35 * unit(np.stack([vx, vy])), .35 * count,
    ])
    return unit(descriptor).astype(np.float32)


def examples(held=False):
    """Read just the chosen split's stroke sequences from the original InkML."""
    if not INDEX.is_file() or not SYMBOLS_FILE.is_file():
        raise InputError("请先运行 math_assets.py 准备 MathWriting 数据和划分。")
    with np.load(INDEX, allow_pickle=False) as data:
        take = data["held"] == held
        keys, labels = data["keys"][take], data["y"][take]
    wanted = dict(zip(keys.tolist(), labels.tolist()))
    digest, ink = hashlib.sha256(), {}
    with tarfile.open(SYMBOLS_FILE) as archive:
        for item in archive:
            raw = archive.extractfile(item).read()
            digest.update(raw)
            if Path(item.name).stem in wanted:
                key, label, strokes = parse_ink(raw)
                if key in ink or wanted.get(key) != label:
                    raise ValueError("Unexpected MathWriting symbol record")
                ink[key] = strokes
    if digest.hexdigest() != SYMBOLS_HASH or len(ink) != len(keys):
        raise ValueError("Unexpected MathWriting symbol archive")
    for key, label in wanted.items():
        yield key, label, ink[key]


def build():
    """Fit the kernel only on reference ink and atomically cache model arrays."""
    with _BUILD_LOCK:
        if MODEL.exists():
            return
        labels, vectors = [], []
        for _, label, strokes in examples():
            vectors.append(feature(strokes))
            labels.append(label)
        vectors = np.stack(vectors)
        classes, weights = fit(vectors, np.asarray(labels), gamma=2., regularization=.03)
        MODEL.parent.mkdir(exist_ok=True, parents=True)
        with NamedTemporaryFile(dir=MODEL.parent, suffix=".npz", delete=False) as f:
            path = Path(f.name)
        try:
            np.savez_compressed(path, vectors=vectors, weights=weights, classes=classes)
            path.replace(MODEL)
        finally:
            path.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def model():
    build()
    with np.load(MODEL, allow_pickle=False) as cache:
        return cache["vectors"], cache["weights"], cache["classes"]


def predict(strokes) -> list[tuple[str, float]]:
    """Return the five highest raw kernel ridge scores. They are not probabilities."""
    query = feature(strokes)
    vectors, weights, classes = model()
    similarities = np.einsum("ij,j->i", vectors, query)
    kernel = np.exp(2. * (similarities - 1.))
    scores = np.einsum("i,ij->j", kernel, weights)
    return [(str(classes[i]), float(scores[i])) for i in np.argsort(-scores)[:5]]


def export_model():
    """Pack rows as signed bytes with one float scale, for web/stroke-model.js."""
    def encode(matrix):
        # Square-root companding protects small signed coefficients when
        # separating visually similar shapes with large opposing weights.
        scale = np.maximum(np.abs(matrix).max(axis=1), 1e-12) / (127 ** 2)
        values = np.copysign(np.sqrt(np.abs(matrix) / scale[:, None]), matrix)
        quantized = np.rint(values).astype(np.int8)
        block = {
            "width": int(matrix.shape[1]),
            "scales": base64.b64encode(scale.astype("<f4")).decode("ascii"),
            "data": base64.b64encode(quantized).decode("ascii"),
        }
        raw = quantized.astype(np.float32)
        return block, raw * np.abs(raw) * scale[:, None]

    vectors, _, classes = model()
    packed, decoded = encode(vectors)
    # Fit against the actual support vectors the browser will use. Reusing
    # the full-precision solve would amplify tiny shifts of similar traces.
    with np.load(INDEX, allow_pickle=False) as data:
        labels = data["y"][~data["held"]]
    names, weights = fit(decoded, labels, gamma=2., regularization=.03)
    if not np.array_equal(names, classes):
        raise ValueError("Incompatible trajectory model and symbol index")
    coefficients, approx = encode(weights)
    # Each class sums 5045 signed coefficients. One extra int8 residual per
    # coefficient limits accumulation of round-off without storing floats.
    coefficients["residual"], _ = encode(weights - approx)
    return {"vectors": packed, "weights": coefficients, "classes": classes.tolist()}


if __name__ == "__main__":
    build()
    print(MODEL)
