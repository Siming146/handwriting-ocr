"""Train on the official CROHME 2012 split, then measure exact stroke-set F1.

Requires scikit-learn 1.5.1 for training only. Pass a local path to the original
ICFHR_package.zip. No part of the archive is extracted or executed.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import perf_counter
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np

import ink_groups as ig

DIGEST = "7d5638bfa4ca942af954cff55a1fc0059f5ca66a09372c952c9cd4656d7004c2"
ROOT = Path(__file__).resolve().parent


def parse_expression(xml):
    doc = ET.fromstring(xml)
    lines = {}
    for trace in doc.findall("{*}trace"):
        key = trace.get("id", trace.get("{http://www.w3.org/XML/1998/namespace}id"))
        if key is None or key in lines:
            raise ValueError("Invalid trace id")
        lines[key] = [list(map(float, entry.split()[:2]))
                      for entry in trace.text.split(",") if entry.strip()]
    # The same set of strokes can be annotated twice in the XML.
    gold = set()
    ids = list(lines)
    for elem in doc.iterfind(".//{*}traceGroup"):
        refs = elem.findall("{*}traceView")
        if refs:
            gold.add(tuple(sorted(ids.index(ref.get("traceDataRef")) for ref in refs)))
    if not gold or sorted(k for g in gold for k in g) != list(range(len(ids))):
        raise ValueError("Missing or repeated stroke assignments")
    return list(lines.values()), gold


def splits(path):
    """Drop duplicate ordered point sequences within and across splits, train first."""
    content = path.read_bytes()
    if sha256(content).hexdigest() != DIGEST:
        raise ValueError("Expected the original CROHME 2012 ICFHR_package.zip")
    seen = set()

    def read(zip_file, folder):
        records = []
        for name in sorted(zip_file.namelist()):
            if not name.startswith(folder) or not name.endswith(".inkml"):
                continue
            ink, gold = parse_expression(zip_file.read(name))
            fingerprint = sha256()
            for line in ink:
                fingerprint.update(len(line).to_bytes(4, "big"))
                fingerprint.update(np.asarray(line, dtype="<f4").tobytes())
            if fingerprint.digest() not in seen:
                records.append((ink, gold))
                seen.add(fingerprint.digest())
        return records

    base = "ICFHR_package/CROHME2012_data/"
    with ZipFile(BytesIO(content)) as package:
        with ZipFile(BytesIO(package.read(base + "trainData/trainData.zip"))) as train:
            return read(train, ""), read(package, base + "testDataGT/")


def export(model):
    """Flatten sklearn's numeric trees. Both children of leaves point to the leaf."""
    roots, feature, value, left, right = [], [], [], [], []
    for (tree,) in model._predictors:
        base = len(feature)
        roots.append(base)
        for index, node in enumerate(tree.nodes):
            if node["is_leaf"]:
                feature.append(-1)
                value.append(round(float(node["value"]), 8))
                left.append(base + index)
                right.append(base + index)
            else:
                feature.append(node["feature_idx"])
                value.append(np.floor(node["num_threshold"]))
                left.append(base + int(node["left"]))
                right.append(base + int(node["right"]))
    return dict(bias=model._baseline_prediction.item(), roots=np.asarray(roots, np.int32),
                feature=np.asarray(feature, np.int16), value=np.asarray(value),
                left=np.asarray(left, np.int32), right=np.asarray(right, np.int32))


def train(samples):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from threadpoolctl import threadpool_limits
    x, y = [], []
    for ink, groups in samples:
        i, j, rows = ig.features(ink)
        owner = np.empty(len(ink), dtype=int)
        for number, members in enumerate(groups):
            owner[list(members)] = number
        x.append(rows)
        y.append(owner[i] == owner[j])
    x, y = np.vstack(x), np.concatenate(y)
    with threadpool_limits(limits=2):
        clf = HistGradientBoostingClassifier(max_depth=6, max_leaf_nodes=25, max_iter=85,
                                             random_state=42, early_stopping=False)
        clf.fit(x, y)
        packed = export(clf)
        probe = x[::101]
        if not np.allclose(clf.decision_function(probe), ig.margins(packed, probe), atol=1e-5):
            raise RuntimeError("Exported predictor disagrees with training model")
    ig.MODEL.parent.mkdir(exist_ok=True)
    np.savez_compressed(ig.MODEL, **packed)
    ig._read_model.cache_clear()
    return len(x)


def evaluate(samples):
    hits = truth = predicted = perfect = 0
    times = []
    for ink, gold in samples:
        start = perf_counter()
        result = {tuple(s) for s in ig.group(ink)}
        times.append((perf_counter() - start) * 1000)
        truth += len(gold)
        predicted += len(result)
        hits += len(result & gold)
        perfect += result == gold
    return dict(test_lines=len(samples), truth=truth, predicted=predicted, exact_groups=hits,
                group_f1=2*hits/(truth+predicted), all_groups_correct=perfect,
                median_ms=float(np.median(times)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=ROOT/"data"/"ICFHR_package.zip")
    args = parser.parse_args()
    train_set, test_set = splits(args.archive)
    start = perf_counter()
    pairs = train(train_set)
    result = dict(train_lines=len(train_set), pairs=pairs, model_bytes=ig.MODEL.stat().st_size,
                  training_seconds=perf_counter()-start, **evaluate(test_set))
    print(result)
    out = ROOT / "outputs" / "ink-groups.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
