"""Evaluate local corrected handwriting notebooks without feeding labels to the decoder."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
from time import perf_counter

# Evaluate the inline model from the selected build, not the current checkout.
# No notebook paths, corrections or row assignments are sent to the Node process.
RUNNER = r"""
const fs = require('node:fs'), vm = require('node:vm');
const html = fs.readFileSync(process.argv[1],'utf8');
const context = vm.createContext({atob, btoa, TextEncoder, TextDecoder, performance});
for (const m of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
  if (m[1].includes('document.getElementById(')) continue; // skip the UI
  vm.runInContext(m[1],context);
}
const run = vm.runInContext('(strokes)=>{const ids=strokes.map((_,i)=>i);'+
  'return inkBatches(strokes,ids,"mixed").flatMap(b=>'+
  'InkEngine.read(b.ids.map(i=>strokes[i]),"mixed",b.oneLine).map(line=>['+
  'line.flatMap(t=>t.ids.map(i=>b.ids[i])),line.map(t=>(t.prefix||"")+t.value+(t.suffix||"")).join("")]));}',context);
const inputs = JSON.parse(fs.readFileSync(0,'utf8'));
const start = performance.now();
const pages = inputs.map(run);
process.stdout.write(JSON.stringify({pages,ms:performance.now()-start}));
"""

HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
SYMBOLS = dict(sum="∑", int="∫", prod="∏", infty="∞", forall="∀", exists="∃",
               le="≤", ge="≥", neq="≠", subset="⊂", subseteq="⊆", cup="∪", cap="∩",
               perp="⊥", rightarrow="→", equals="=", member="∈", notin="∉")
TEX = {**SYMBOLS, "in":"∈", "leq":"≤", "geq":"≥", "ne":"≠", "to":"→"}


def counts(text):
    norm = re.sub(r"\\([a-zA-Z]+)", lambda m: TEX.get(m[1], ""), text)
    return Counter(norm)


def compare(a, b):
    """Two independent character comparisons, Levenshtein edits and LCS length."""
    prev, seq = list(range(len(b)+1)), [0]*(len(b)+1)
    for i, x in enumerate(a, 1):
        edits, common = [i], [0]
        for j, y in enumerate(b, 1):
            edits.append(min(prev[j]+1, edits[-1]+1, prev[j-1]+(x != y)))
            common.append(seq[j-1]+1 if x == y else max(seq[j], common[-1]))
        prev, seq = edits, common
    return prev[-1], seq[-1]


def key(page, indices, size):
    ids = frozenset(indices)
    if not ids or len(ids) != len(indices) or any(type(k) is not int or not 0 <= k < size for k in ids):
        raise ValueError("行笔画编号有误")
    return page, ids


def auto_text(record):
    # Use the desktop app's default selection without edits or manual overrides.
    text, formula, mixed = (record.get(name, "") for name in ("text", "formula", "mixed"))
    if mixed:
        return mixed
    if formula and not re.search(r"[\u3400-\u9fff]|[a-zA-Z]{4,}", text):
        return formula
    return text or formula


def rows(pages, *, reference):
    result = {}
    for number, page in enumerate(pages):
        used = set()
        for label, data in page.get("reviews", {}).items():
            ids = [int(v) for v in label.split(",")]
            k = key(number, ids, len(page["strokes"]))
            if used.intersection(ids):
                raise ValueError("同一笔画在多个行标注中重复")
            used.update(ids)
            value = data.get("choice") if reference else auto_text(data)
            if not isinstance(value, str):
                raise ValueError("缺少有效的参考转写或自动识别结果")
            result[k] = value
    return result


def predict(strokes, bundle):
    start = perf_counter()
    child = subprocess.run(["node", "-e", RUNNER, str(bundle.resolve())], timeout=180,
                           input=json.dumps(strokes, allow_nan=False).encode(), capture_output=True)
    if child.returncode:
        raise ValueError("离线版执行失败，请检查 Node 版本及文件中是否包含完整推理脚本")
    output = json.loads(child.stdout)
    result = {}
    for number, (lines, page) in enumerate(zip(output["pages"], strokes, strict=True)):
        seen = set()
        for ids, value in lines:
            k = key(number, ids, len(page))
            if seen.intersection(ids):
                raise ValueError("模型重复分配笔画")
            seen.update(ids)
            result[k] = value
    return result, dict(inference_ms=round(output["ms"], 2),
                        elapsed_ms=round(1000*(perf_counter()-start), 2),
                        bundle_bytes=bundle.stat().st_size)


def ratio(a, b):
    return round(a/b, 6) if b else None


def score(truth, predictions):
    # An unmatched row is counted against the empty string, on both sides.
    ref = pred = hits = edits = exact = plain_n = false_lines = false_han = 0
    other = other_err = 0
    leaked = 0
    targets, proposed, matched = Counter(), Counter(), Counter()
    for k in truth.keys() | predictions.keys():
        a, b = truth.get(k, ""), predictions.get(k, "")
        if k in truth and k in predictions and "".join(a.split()) == "".join(b.split()):
            exact += 1
        x, y = HAN.findall(a), HAN.findall(b)
        distance, common = compare(x, y)
        ref += len(x)
        pred += len(y)
        edits += distance
        hits += common
        ia, ib = ("".join(HAN.sub("", s).split()) for s in (a, b))
        other += len(ia)
        other_err += compare(ia, ib)[0]
        if ia or k not in truth:
            leaked += len(y)-common
        if k in truth and not x:
            plain_n += 1
            false_lines += bool(y)
            false_han += len(y)
        x_counts, y_counts = counts(a), counts(b)
        targets.update(x_counts)
        proposed.update(y_counts)
        matched.update(x_counts & y_counts)
    aligned = len(truth.keys() & predictions.keys())
    return {
        "lines": dict(reference=len(truth), predicted=len(predictions), aligned=aligned,
                      coverage=ratio(aligned, len(truth)), exact=exact,
                      missing=len(truth)-aligned, extra=len(predictions)-aligned,
                      reference_strokes=sum(len(k[1]) for k in truth),
                      predicted_strokes=sum(len(k[1]) for k in predictions)),
        "han": dict(reference=ref, predicted=pred, lcs=hits, extra=pred-hits, missing=ref-hits,
                    precision=ratio(hits, pred), recall=ratio(hits, ref),
                    f1=ratio(2*hits, ref+pred), edits=edits, cer=ratio(edits, ref)),
        "non_han": dict(reference=other, edits=other_err, cer=ratio(other_err, other),
                        unmatched_han_on_non_han_or_mixed_lines=leaked,
                        lines_without_han=plain_n, lines_with_false_han=false_lines,
                        extra_han=false_han),
        "symbols": {name: dict(reference=targets[g], predicted=proposed[g], matched=matched[g])
                    for name, g in SYMBOLS.items() if targets[g] or proposed[g]},
    }


def evaluate(reference, bundle, auto=None):
    pages = json.loads(reference.read_bytes())["pages"]
    truth = rows(pages, reference=True)
    if not truth:
        raise ValueError("未找到包含校对结果的行")
    strokes = [p["strokes"] for p in pages]
    predictions, perf = predict(strokes, bundle)
    report = dict(pages=len(pages), strokes=sum(map(len, strokes)), **perf,
                  offline=score(truth, predictions))
    if auto is not None:
        saved = json.loads(auto.read_bytes())["pages"]
        if [p["strokes"] for p in saved] != strokes:
            raise ValueError("自动复核文件和参考笔迹的原始笔画或顺序不一致")
        report["auto"] = score(truth, rows(saved, reference=False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--auto", type=Path)
    parser.add_argument("--json", action="store_true", help="Compact summary only")
    args = parser.parse_args()
    summary = evaluate(args.reference, args.bundle, args.auto)
    print(json.dumps(summary, indent=None if args.json else 2, allow_nan=False))
