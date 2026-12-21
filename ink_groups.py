"""Group chronological strokes into candidate mathematical symbols, using only XY and order."""
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parent / "models" / "stroke-pairs-v1.npz"
WINDOW = 6


def _geometry(strokes):
    """Each row describes one stroke. Dots have zero extent and path length."""
    rows = []
    for stroke in strokes:
        xy = np.asarray([p[:2] for p in stroke], dtype=np.float64)
        if xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all():
            raise ValueError("每一笔都需要至少一组有效坐标。")
        path = np.hypot(*np.diff(xy, axis=0).T).sum()
        rows.append((*xy.min(0), *xy.max(0), *xy[0], *xy[-1], path))
    return np.asarray(rows)


def features(strokes):
    """Pair features in the same order as web/ink-groups.js. No pen-up line is drawn."""
    n = len(strokes)
    a = _geometry(strokes)
    lo, hi = a[:, :2], a[:, 2:4]
    span = hi - lo
    size = span.max(1)
    positive = size[size > 0]
    unit = np.median(positive) if len(positive) else 1.
    center = (hi + lo) * .5
    i = np.repeat(np.arange(n), WINDOW)
    j = i + np.tile(np.arange(1, WINDOW+1), n)
    i, j = i[j < n], j[j < n]

    pair_unit = np.maximum(np.maximum(size[i], size[j]), unit * .05)[:, None]
    shift = center[j] - center[i]
    overlap = np.minimum(hi[i], hi[j]) - np.maximum(lo[i], lo[j])
    jump = a[j, 4:6] - a[i, 6:8]
    # Direction and arc length distinguish a stroke from a loop with the same bounds.
    shape = np.column_stack((span, a[:, 6:8] - a[:, 4:6], a[:, 8]))
    rows = np.column_stack((
        j-i, shift/unit, overlap/unit, jump/unit, span[i]/unit, span[j]/unit,
        shift/pair_unit, overlap/pair_unit, jump/pair_unit,
        shape[i]/pair_unit, shape[j]/pair_unit,
        (a[i, 4:6] - a[j, 4:6])/pair_unit, (a[i, 6:8] - a[j, 6:8])/pair_unit,
    ))
    # Integer features make tree comparisons reproducible in JavaScript.
    return i, j, np.floor(np.clip(rows, -100, 100) * 1000 + .5).astype(np.int32)


@lru_cache(maxsize=1)
def _read_model(path):
    with np.load(path, allow_pickle=False) as data:
        return {k: data[k] for k in ("bias", "roots", "feature", "value", "left", "right")}


def export_groups():
    """Small JSON-compatible tree ensemble for standalone browser inference."""
    if not MODEL.is_file():
        return None
    return {k: v.tolist() for k, v in _read_model(MODEL).items()}


def margins(model, rows):
    """Evaluate every sample and tree together, stopping at leaves (feature = -1)."""
    branches = np.broadcast_to(model["roots"], (len(rows), len(model["roots"])))
    ids = np.arange(len(rows))[:, None]
    while True:
        f = model["feature"][branches]
        if (f < 0).all():
            return model["bias"] + model["value"][branches].sum(1)
        lower = rows[ids, f] <= model["value"][branches]
        branches = np.where(lower, model["left"][branches], model["right"][branches])


def _geometric(rows):
    """Conservative fallback for aligned bars, crossing strokes and detached dots."""
    step, dx, dy, ox, oy = rows[:, :5].T
    w, h, u, v = rows[:, 7:11].T
    bars = ((w > 4*h) & (u > 4*v) & (ox > .65*np.maximum(w, u)) &
            (np.abs(dy) < .68*np.maximum(w, u)))
    cross = ((ox >= 0) & (oy >= 0) & (np.abs(dx) < 320) & (np.abs(dy) < 320))
    dot = ((np.maximum(u, v) < 160) & (h > 550) & (np.abs(dx) < 200) &
           (dy < 0) & (oy > -480))
    return ((step == 1000) & (bars | cross)) | dot


def group(strokes):
    """Return disjoint sets of original zero-based stroke indices, in first-pen order."""
    if not len(strokes):
        return []
    i, j, rows = features(strokes)
    linked = margins(_read_model(MODEL), rows) > 0 if MODEL.is_file() else _geometric(rows)
    neighbors = [[] for _ in strokes]
    for left, right in zip(i[linked].tolist(), j[linked].tolist()):
        neighbors[left].append(right)
        neighbors[right].append(left)
    groups, visited = [], set()
    for start in range(len(strokes)):
        if start in visited:
            continue
        component = [start]
        visited.add(start)
        for node in component:
            for other in neighbors[node]:
                if other not in visited:
                    component.append(other)
                    visited.add(other)
        groups.append(sorted(component))
    return groups
