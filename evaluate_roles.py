"""Evaluate zh/en/math roles on handwritten strokes without sending annotations to Node.

Each reference page has lines of {"line": number, "segments": [...]}. Segments
contain a role and one or more inclusive pairs of zero-based stroke indices, in
reading order. Use "ignore" only for explicitly excluded marks. No textual
transcriptions are required.
"""
import argparse
from collections import Counter
import hashlib
from itertools import groupby
import json
from pathlib import Path
import subprocess

ROLES = ("zh", "en", "math")
RUNNER = r"""
const fs = require("node:fs"), vm = require("node:vm");
const html = fs.readFileSync(process.argv[1],"utf8");
const ctx = vm.createContext({atob,btoa,TextEncoder,TextDecoder,performance});
for(const match of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)){
  if(!match[1].includes("document.getElementById("))vm.runInContext(match[1],ctx);
}
const run=vm.runInContext('(strokes)=>inkBatches(strokes,strokes.map((_,i)=>i),"mixed")'+
 '.flatMap(b=>InkEngine.read(b.ids.map(i=>strokes[i]),"mixed",b.oneLine)'+
 '.map(line=>line.map(t=>[t.role,t.ids.map(i=>b.ids[i])])) )',ctx);
const strokes=JSON.parse(fs.readFileSync(0,"utf8"));
const start=performance.now();
const pages=strokes.map(run);
process.stdout.write(JSON.stringify({pages,ms:performance.now()-start}));
"""


def predict(pages, bundle):
    result = subprocess.run(["node", "-e", RUNNER, str(bundle.resolve())], capture_output=True,
                            timeout=180, input=json.dumps(pages, allow_nan=False).encode())
    if result.returncode:
        raise RuntimeError("无法运行离线版的分行与识别脚本")
    return json.loads(result.stdout)


def ranges(indices):
    bounds = []
    for i in sorted(indices):
        if bounds and i == bounds[-1]+1:
            bounds[-1] = i
        else:
            bounds.extend([i, i])
    return bounds


def expand(source, n):
    assigned, segments = {}, []
    for line in source["lines"]:
        for role, *bounds in line["segments"]:
            if role not in (*ROLES, "ignore") or not bounds or len(bounds) % 2:
                raise ValueError("参考类别或范围无效")
            ids = set()
            for a, b in zip(bounds[::2], bounds[1::2]):
                if type(a) is not int or type(b) is not int or not 0 <= a <= b < n:
                    raise ValueError("超出笔画编号范围")
                for i in range(a, b+1):
                    if i in assigned:
                        raise ValueError("参考笔画编号重复")
                    assigned[i] = role
                    ids.add(i)
            if role != "ignore":
                segments.append((line["line"], role, frozenset(ids)))
    return assigned, segments


def predicted(lines, gold, n):
    """Join adjacent equal roles within each predicted line, never reference lines."""
    by_id, spans = {}, []
    for number, line in enumerate(lines, 1):
        parts = []
        for role, ids in line:
            role = role if role in ROLES else "unknown"
            active = set()
            for i in ids:
                if type(i) is not int or not 0 <= i < n or i in by_id:
                    raise ValueError("预测笔画编号重复或无效")
                by_id[i] = role
                if gold.get(i) in ROLES:
                    active.add(i)
            if active:
                if not parts or parts[-1][0] != role:
                    parts.append((role, set()))
                parts[-1][1].update(active)
        spans.extend((number, role, frozenset(ids)) for role, ids in parts)
    return by_id, spans


def score(pages, reference, predictions):
    expected, returned, correct = Counter(), Counter(), Counter()
    count = exact = proposed = ignored = 0
    detail = []
    for number, (strokes, ref, lines) in enumerate(
            zip(pages, reference["pages"], predictions, strict=True), 1):
        if "sha256" in ref:
            raw = json.dumps(strokes, separators=(",", ":")).encode()
            if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
                raise ValueError("笔画与参考文件不一致")
        gold, truth = expand(ref, len(strokes))
        observed, spans = predicted(lines, gold, len(strokes))
        for i, role in gold.items():
            if role == "ignore":
                ignored += 1
                continue
            label = observed.get(i, "unknown")
            expected[role] += 1
            returned[label] += 1
            correct[role] += int(role == label)
        targets = {(role, ids) for _, role, ids in truth}
        actual = {(role, ids) for _, role, ids in spans}
        exact += len(targets & actual)
        count += len(truth)
        proposed += len(spans)

        def describe(seq, other):
            return [dict(line=line, role=role, ranges=ranges(ids), exact=(role, ids) in other)
                    for line, role, ids in seq]
        detail.append(dict(page=number, reference=describe(truth, actual),
                           predicted=describe(spans, targets)))
    results = {}
    for role in ROLES:
        a, b, c = expected[role], returned[role], correct[role]
        results[role] = dict(reference=a, predicted=b, correct=c, recall=c/a if a else None,
                             precision=c/b if b else None, f1=2*c/(a+b) if a+b else None)
    valid = [v["f1"] for v in results.values() if v["reference"]]
    if not valid:
        raise ValueError("缺少可计分的笔画")
    return dict(classes=results, macro_f1=sum(valid)/len(valid), unknown=returned["unknown"],
                ignored=ignored, scored=sum(expected.values()), correct=sum(correct.values()),
                segments=dict(reference=count, predicted=proposed, exact=exact),
                pages=detail)


def evaluate_inputs(pages, reference, bundle):
    out = predict(pages, bundle)
    report = score(pages, reference, out["pages"])
    report["all_segments_matched"] = sum(
        bool(p["reference"]) and all(r["exact"] for r in p["reference"]+p["predicted"])
        for p in report["pages"])
    report["page_count"] = len(pages)
    report["inference_ms"] = round(out["ms"], 2)
    report["bundle_bytes"] = bundle.stat().st_size
    return report


def evaluate(notebook, reference, bundle):
    pages = [p["strokes"] for p in json.loads(notebook.read_bytes())["pages"]]
    return evaluate_inputs(pages, json.loads(reference.read_bytes()), bundle)


def evaluate_controls(bundle):
    from role_samples import variations
    pages, refs = [], []
    for strokes, labels in variations():
        pages.append(strokes)
        segments = []
        start = 0
        for role, group in groupby(labels):
            end = start + len(list(group))
            segments.append([role, start, end - 1])
            start = end
        refs.append({"lines": [{"line": 1, "segments": segments}]})
    return evaluate_inputs(pages, {"pages": refs}, bundle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path, nargs="?")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--controls", action="store_true", help="Run 60 perturbed synthetic lines")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Compact JSON including segment ranges")
    parser.add_argument("--summary", action="store_true", help="Omit per-page segment ranges")
    opts = parser.parse_args()
    if opts.controls:
        if opts.notebook or opts.reference:
            parser.error("--controls does not take a notebook or reference")
        result = evaluate_controls(opts.bundle)
    else:
        if not opts.notebook or not opts.reference:
            parser.error("provide a notebook and --reference or use --controls")
        result = evaluate(opts.notebook, opts.reference, opts.bundle)
    if opts.summary:
        result.pop("pages")
    print(json.dumps(result, indent=None if opts.json else 2, allow_nan=False))
