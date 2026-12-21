"""Strict string and token-level diagnostics on the 100 MathWriting excerpt test inks."""
from collections import Counter
from io import BytesIO
import json
import re
from statistics import median
import numpy as np
from PIL import Image

from evaluate import edit_distance
from math_assets import ROOT
from math_samples import ink_png, records
from math_ocr import recognize_math
from ocr import InputError
from symbol_search import INDEX, candidates, nearest, rank


def tokenize(latex):
    return re.findall(r"\\[a-zA-Z]+|\\.|[^\s]", latex)


def evaluate(split="test"):
    results = []
    refs = errors = matches = 0
    failures = Counter()
    for key, label, ink in records(split):
        reference = tokenize(label)
        try:
            # Also run the unmodified formula decoder on isolated symbols as a comparison.
            prediction = recognize_math(ink_png(ink), "formula")
        except InputError as exc:
            failures[str(exc)] += 1
            prediction = {"latex": "", "elapsed_ms": None}
        tokens = tokenize(prediction["latex"])
        distance = edit_distance(tokens, reference)
        errors += distance
        refs += len(reference)
        matches += int(distance == 0)
        results.append(dict(id=key, label=label, edits=distance, **prediction))
    times = [r["elapsed_ms"] for r in results[1:] if r["elapsed_ms"] is not None]
    stats = dict(split=split, samples=len(results), exact=matches, ref_tokens=refs, edits=errors,
                 token_error_rate=round(errors/refs, 5), median_ms=median(times) if times else None,
                 failures=dict(failures))
    print(json.dumps(stats, ensure_ascii=False), flush=True)
    folder = ROOT / "outputs"
    folder.mkdir(exist_ok=True)
    (folder / f"mathwriting-{split}.json").write_text(
        json.dumps(dict(summary=stats, results=results), ensure_ascii=False, indent=2), encoding="utf-8")


def symbol_results():
    focus = set(r"""\mu \nu \sigma \epsilon \delta \lambda \Omega \emptyset \in \notin
                    \subset \subseteq \cup \cap \bigcup \bigcap \int \forall \exists
                    \infty \mathbb{R} \sum \rightarrow \le \ge""".split())
    with np.load(INDEX, allow_pickle=False) as data:
        x, y, held, keys = (data[k] for k in ["x", "y", "held", "keys"])
    examples = [(key, label, rank(vector)) for key, label, vector in zip(keys[held], y[held], x[held])]
    baseline = [(key, label, nearest(vector)) for key, label, vector in zip(keys[held], y[held], x[held])]
    excerpt = [(k, label, candidates(Image.open(BytesIO(ink_png(ink)))))
               for k, label, ink in records("symbols")]
    assert not set(keys) & {key for key, _, _ in excerpt}
    assert len(set(keys)) == len(keys)
    summary = {"index_size": int((~held).sum()), "classes": len(set(y[~held]))}
    sets = {"held": examples, "focus": [ex for ex in examples if ex[1] in focus], "excerpt": excerpt}
    sets.update(nearest=baseline, nearest_focus=[ex for ex in baseline if ex[1] in focus])
    for name, rows in sets.items():
        summary[name] = dict(n=len(rows), classes=len({r[1] for r in rows}),
                             top1=sum(int(label == pred[0]) for _, label, pred in rows),
                             top3=sum(int(label in pred) for _, label, pred in rows))
    print(summary, flush=True)
    output = ROOT / "outputs"
    output.mkdir(exist_ok=True)
    (output / "symbol-evaluation.json").write_text(
        json.dumps(dict(summary=summary, examples=examples, excerpt=excerpt),
                   indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    symbol_results()
    evaluate()
    evaluate("symbols")
