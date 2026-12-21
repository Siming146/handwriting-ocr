"""Optional CROHME 2012 symbol model for trajectories taken from math lines.

Only the official training sub-archive is read. Training and export require NumPy,
the existing trajectory code and the local ICFHR_package.zip for initial training.
"""
import argparse
import base64
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import perf_counter
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np

from train_ink_groups import DIGEST, ROOT, parse_expression

MODEL = ROOT / "models" / "ink-context-v1.npz"
CACHE = ROOT / "outputs" / "ink-context-training-v1.npz"


def training_rows(path):
    """Match train_ink_groups.splits' training order and point-based deduplication."""
    content = path.read_bytes()
    if sha256(content).hexdigest() != DIGEST:
        raise ValueError("Expected the original CROHME 2012 ICFHR_package.zip")
    seen = set()
    with ZipFile(BytesIO(content)) as archive:
        packed = archive.read("ICFHR_package/CROHME2012_data/trainData/trainData.zip")
    with ZipFile(BytesIO(packed)) as train:
        for filename in sorted(f for f in train.namelist() if f.endswith(".inkml")):
            xml = train.read(filename)
            ink, groups = parse_expression(xml)
            fingerprint = sha256()
            for line in ink:
                fingerprint.update(len(line).to_bytes(4, "big"))
                fingerprint.update(np.asarray(line, dtype="<f4").tobytes())
            if fingerprint.digest() in seen:
                continue
            seen.add(fingerprint.digest())
            root = ET.fromstring(xml)
            ids = {t.get("id", t.get("{http://www.w3.org/XML/1998/namespace}id")): i
                   for i, t in enumerate(root.findall("{*}trace"))}
            labels = {}
            for g in root.iterfind(".//{*}traceGroup"):
                refs = tuple(sorted(ids[t.get("traceDataRef")] for t in g.findall("{*}traceView")))
                if refs:
                    key = g.find("{*}annotation").text.strip()
                    if labels.setdefault(refs, key) != key:
                        raise ValueError("Ambiguous label")
            if set(labels) != groups:
                raise ValueError("The CROHME group and symbol annotation sets differ")
            yield ink, labels


def geometry(strokes):
    bounds = []
    for line in strokes:
        xy = np.asarray(line, dtype=float)[:, :2]
        bounds.append([*xy.min(0), *xy.max(0)])
    bounds = np.asarray(bounds)
    size = np.max(bounds[:, 2:] - bounds[:, :2], axis=1)
    unit = np.median(size[size > 0]) if np.any(size > 0) else 1.
    axis = np.median((bounds[:, 1] + bounds[:, 3]) / 2)
    return bounds, unit, axis


def extra(parts, ids):
    bounds, unit, axis = parts
    local = bounds[list(ids)]
    left, top = local[:, :2].min(axis=0)
    right, bottom = local[:, 2:].max(axis=0)
    w, h = right-left, bottom-top
    x, y = (left+right)/2, (top+bottom)/2
    size = max(w, h)
    scale = max(size, .01 * unit)
    out = [w/unit, h/unit, (y-axis)/unit, w/scale, h/scale, size/unit,
           min(ids) == 0, max(ids) == len(bounds)-1]
    for j in (min(ids)-1, max(ids)+1):
        if 0 <= j < len(bounds):
            a, b, c, d = bounds[j]
            out.extend([((a+c)/2-x)/unit, ((b+d)/2-y)/unit, (c-a)/unit, (d-b)/unit])
        else:
            out.extend([0., 0., 0., 0.])
    return np.clip(out, -4, 4)


def dataset(path):
    if not CACHE.exists():
        from trajectory import feature

        features, labels, lines = [], [], []
        for line, (ink, groups) in enumerate(training_rows(path)):
            parts = geometry(ink)
            for ids, label in sorted(groups.items()):
                shape = feature([ink[j] for j in ids])
                features.append(np.r_[shape, extra(parts, ids)])
                labels.append(label)
                lines.append(line)
        if len(set(lines)) != 1338 or len(set(labels)) != 75:
            raise ValueError("Unexpected CROHME training split")
        CACHE.parent.mkdir(exist_ok=True)
        np.savez_compressed(CACHE, features=np.asarray(features, np.float32), labels=labels, lines=lines)
    with np.load(CACHE, allow_pickle=False) as d:
        return d["features"], d["labels"], d["lines"]


def train(x, labels, epochs=24):
    """A single ReLU layer and a 75-way softmax, trained with minibatch Adam."""
    rng = np.random.default_rng(42)
    classes, y = np.unique(labels, return_inverse=True)
    center = x.mean(axis=0)
    inverse = 1 / np.maximum(x.std(axis=0), .02)
    x = np.clip((x - center) * inverse, -5, 5)
    h = 160
    w1 = rng.normal(0, (2 / x.shape[1]) ** .5, (x.shape[1], h)).astype("f")
    w2 = rng.normal(0, (1 / h) ** .5, (h, len(classes))).astype("f")
    b1, b2 = np.zeros(h, "f"), np.zeros(len(classes), "f")
    params = [w1, b1, w2, b2]
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    step = 0
    for epoch in range(epochs):
        order = rng.permutation(len(y))
        rate = .0004 + .0025 * (.5 + .5 * np.cos(np.pi * epoch / epochs))
        for start in range(0, len(order), 256):
            step += 1
            ids = order[start:start+256]
            batch = x[ids]
            hidden = np.maximum(0, batch @ w1 + b1)
            hidden *= (rng.random(hidden.shape, dtype=np.float32) > .15) / .85
            logits = hidden @ w2 + b2
            grad = np.exp(logits - logits.max(axis=1, keepdims=True))
            grad /= grad.sum(axis=1, keepdims=True)
            grad[np.arange(len(ids)), y[ids]] -= 1
            grad /= len(ids)
            back = (grad @ w2.T) * (hidden > 0) / .85
            gradients = (batch.T @ back, back.sum(axis=0), hidden.T @ grad, grad.sum(axis=0))
            lr = rate * np.sqrt(1 - .999 ** step) / (1 - .9 ** step)
            for p, g, m, v in zip(params, gradients, first, second):
                m *= .9
                m += .1 * g
                v *= .999
                v += .001 * g * g
                p -= lr * m / (np.sqrt(v) + 1e-8)
    return dict(classes=classes, center=center, inverse=inverse, w1=w1, w2=w2, b1=b1, b2=b2)


def export_context():
    """Export signed int8 weight matrices and per-column scales for the browser."""
    if not MODEL.is_file():
        return None

    def packed(w):
        scale = np.maximum(np.abs(w).max(axis=0), 1e-8) / 127
        array = np.rint(w / scale).astype("i1")
        return {"data": base64.b64encode(array).decode("ascii"), "scales": scale.tolist()}

    with np.load(MODEL, allow_pickle=False) as d:
        return {k: packed(d[k]) if k in ("w1", "w2") else d[k].tolist() for k in d.files}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=ROOT/"data"/"ICFHR_package.zip")
    args = parser.parse_args()
    start = perf_counter()
    x, y, lines = dataset(args.archive)
    print("train lines", len(set(lines)), "training symbols", len(y), "classes", len(set(y)),
          "feature seconds", round(perf_counter()-start, 2), flush=True)
    start = perf_counter()
    params = train(x, y)
    MODEL.parent.mkdir(exist_ok=True)
    np.savez_compressed(MODEL, **params)
    print("fit seconds", round(perf_counter()-start, 2), "weight bytes", MODEL.stat().st_size)
