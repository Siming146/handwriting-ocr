"""Evaluate real isolated MathWriting trace sequences on the frozen symbol split."""
import argparse
import json
from statistics import median
import subprocess
from time import perf_counter

from math_assets import ROOT
from trajectory import examples, export_model, model, predict


FOCUS = set(r"""\mu \nu \sigma \epsilon \delta \lambda \Omega \emptyset \in \notin
                \subset \subseteq \cup \cap \bigcup \bigcap \int \forall \exists
                \infty \mathbb{R} \sum \rightarrow \le \ge""".split())


def node_results(inks):
    """Exercise the actual int8-packed browser implementation without a canvas."""
    script = """
        const blob = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
        globalThis.INK_DATA = {model: blob.model};
        require('./web/stroke-model.js');
        const rows = blob.inks.map(ink => {
            const start = performance.now();
            const labels = predictInk(ink).map(item => item[0]);
            return {labels, ms: performance.now() - start};
        });
        process.stdout.write(JSON.stringify(rows));
    """
    payload = json.dumps({"model": export_model(), "inks": inks})
    run = subprocess.run(["node", "-e", script], input=payload, cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", check=True)
    return json.loads(run.stdout)


def stats(rows, method):
    return {"n": len(rows), "classes": len({r["label"] for r in rows}),
            **{f"top{k}": sum(r["label"] in r[method][:k] for r in rows) for k in (1, 3, 5)}}


def evaluate(node=False):
    vectors, _, classes = model()
    tests = list(examples(held=True))
    rows, times = [], []
    for key, label, strokes in tests:
        start = perf_counter()
        labels = [name for name, _ in predict(strokes)]
        times.append(1000 * (perf_counter() - start))
        rows.append({"key": key, "label": label, "python": labels})
    summary = {"references": len(vectors), "classes": len(classes),
               "python_median_ms": round(median(times[1:]), 3)}
    methods = ["python"]
    if node:
        js = node_results([strokes for _, _, strokes in tests])
        for row, result in zip(rows, js, strict=True):
            row["node"] = result["labels"]
        summary["node_median_ms"] = round(median(r["ms"] for r in js[1:]), 3)
        summary["top1_agreement"] = sum(r["python"][0] == r["node"][0] for r in rows)
        methods.append("node")
    focus = [r for r in rows if r["label"] in FOCUS]
    for method in methods:
        summary[method] = {"held": stats(rows, method), "focus": stats(focus, method)}
    print(json.dumps(summary, ensure_ascii=False))
    folder = ROOT / "outputs"
    folder.mkdir(exist_ok=True)
    (folder / "trajectory-evaluation.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", action="store_true", help="Also run web/stroke-model.js in Node")
    evaluate(parser.parse_args().node)
