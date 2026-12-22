"""Evaluate zh/en/math roles on handwritten strokes without sending annotations to Node.

Each reference page has lines of {"line": number, "segments": [...]}. Segments
contain a role and one or more inclusive pairs of zero-based stroke indices, in
reading order. Use "ignore" only for explicitly excluded marks. No textual
transcriptions are required. Arc accuracy weights each original XY edge by
its length, using its parent stroke's reference role (no sub-stroke labels).
"""
import argparse
from collections import Counter
import hashlib
from itertools import groupby
import json
import math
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
const run=vm.runInContext(`(strokes,oneLine,mode)=>{
  const ids=strokes.map((_,i)=>i), lines=[], parts=[];
  const batches=oneLine ? [{ids,oneLine}] : inkBatches(strokes,ids,"mixed");
  for(const b of batches){
    const ink=b.ids.map(i=>strokes[i]);
    for(const line of InkEngine.read(ink,mode,b.oneLine)){
      const detailed=line.some(t=>Array.isArray(t.parts));
      for(const t of line){
        const ranges=detailed ? t.parts : t.ids.map(i=>[i,0,ink[i].length-1,t.role]);
        for(const [i,a,z,role] of ranges){
          if(!Number.isInteger(i))throw Error("Invalid fragment ID");
          parts.push([b.ids[i],a,z,role]);
        }
      }
      const tokens=detailed ? InkFragments.project(line,ink) : line;
      lines.push(tokens.map(t=>[t.role,t.ids.map(i=>b.ids[i])]));
    }
  }
  return {lines,parts};
}`,ctx);
const strokes=JSON.parse(fs.readFileSync(0,"utf8"));
const start=performance.now();
const rows=strokes.map(row=>run(row,process.argv[2]==="lines",process.argv[3]));
process.stdout.write(JSON.stringify({pages:rows.map(r=>r.lines),parts:rows.map(r=>r.parts),
                                     ms:performance.now()-start}));
"""


def predict(pages, bundle, *, one_line=False, classic=False):
    args = ["node", "-e", RUNNER, str(bundle.resolve()), "lines" if one_line else "pages",
            "classic" if classic else "mixed"]
    result = subprocess.run(args, capture_output=True,
                            timeout=180, input=json.dumps(pages, allow_nan=False).encode())
    if result.returncode:
        raise RuntimeError("无法运行离线版的分行与识别脚本")
    return json.loads(result.stdout)


def reference_line_predictions(pages, reference, bundle, *, classic=False):
    """Isolate line splitting. Include ignored ink but withhold all role labels."""
    rows, mapping = [], []
    for page, (strokes, ref) in enumerate(zip(pages, reference["pages"], strict=True)):
        assigned, _ = expand(ref, len(strokes))
        if len(assigned) != len(strokes):
            raise ValueError("分行对照需要为每笔指定所在行，题号等可标为 ignore")
        for line in ref["lines"]:
            ids = sorted(i for _, *pairs in line["segments"]
                         for a, b in zip(pairs[::2], pairs[1::2]) for i in range(a, b+1))
            if ids:
                rows.append([strokes[i] for i in ids])
                mapping.append((page, ids))
    out = predict(rows, bundle, one_line=True, classic=classic)
    predicted_pages = [[] for _ in pages]
    predicted_parts = [[] for _ in pages]
    for (page, ids), lines, parts in zip(mapping, out["pages"], out["parts"], strict=True):
        for line in lines:
            predicted_pages[page].append([(role, [ids[i] for i in local]) for role, local in line])
        predicted_parts[page].extend([ids[i], a, b, role] for i, a, b, role in parts)
    return {"pages": predicted_pages, "parts": predicted_parts, "ms": out["ms"]}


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


def confusion_table(pairs):
    """Counts indexed by reference role and then predicted role."""
    return {role: {label: pairs[role, label] for label in (*ROLES, "unknown")}
            for role in ROLES}


def line_counts(truth, spans):
    """Compare nonempty line memberships after ignore filtering, independently of roles."""
    def membership(segments):
        lines = {}
        for line, _, ids in segments:
            lines.setdefault(line, set()).update(ids)
        return {frozenset(ids) for ids in lines.values()}

    def fragmented(source, dest):
        owner = {i: row for row, ids in enumerate(dest) for i in ids}
        return sum(len({owner[i] for i in ids if i in owner}) > 1 for ids in source)

    reference, predicted = membership(truth), membership(spans)
    return dict(reference=len(reference), predicted=len(predicted),
                exact=len(reference & predicted), split=fragmented(reference, predicted),
                merged=fragmented(predicted, reference))


def arc_counts(strokes, gold, parts):
    """Validate all edges, even on ignored strokes. Only XY contributes length."""
    by_stroke = [[] for _ in strokes]
    for i, start, end, label in parts:
        if (type(i) is not int or not 0 <= i < len(strokes)
                or type(start) is not int or type(end) is not int
                or not 0 <= start <= end < len(strokes[i])
                or (start == end and len(strokes[i]) != 1)):
            raise ValueError("轨迹片段编号或端点无效")
        by_stroke[i].append((start, end, label if label in ROLES else "unknown"))

    counts = Counter(checked_strokes=len(strokes))
    for i, (stroke, pieces) in enumerate(zip(strokes, by_stroke)):
        # [a,b] covers the edges a,...,b-1. Consecutive pieces share one point.
        pieces.sort()
        if (not pieces or pieces[0][0] != 0 or pieces[-1][1] != len(stroke)-1
                or (len(stroke) == 1 and len(pieces) != 1)
                or any(left[1] != right[0] for left, right in zip(pieces, pieces[1:]))):
            raise ValueError(f"第 {i} 号笔画的轨迹片段有遗漏或重叠")
        counts["checked_edges"] += len(stroke)-1
        cross = len({label for _, _, label in pieces if label in ROLES}) > 1
        counts["all_cross_role_strokes"] += cross
        role = gold.get(i)
        if role not in ROLES:
            continue
        counts["cross_role_strokes"] += cross
        # Sum in the same edge order for every decoder, irrespective of cuts.
        total = correct = 0.0
        for start, end, label in pieces:
            for j in range(start, end):
                length = math.dist(stroke[j][:2], stroke[j+1][:2])
                total += length
                if label == role:
                    correct += length
        counts[role, "total"] += total
        counts[role, "correct"] += correct
    return counts


def arc_report(counts):
    def metric(roles):
        total = math.fsum(counts[r, "total"] for r in roles)
        correct = math.fsum(counts[r, "correct"] for r in roles)
        return dict(total=total, correct=correct, accuracy=correct/total if total else None)

    return dict(**metric(ROLES), classes={r: metric([r]) for r in ROLES},
                cross_role_strokes=counts["cross_role_strokes"],
                all_cross_role_strokes=counts["all_cross_role_strokes"],
                checked_strokes=counts["checked_strokes"], checked_edges=counts["checked_edges"])


def score(pages, reference, predictions, parts=None):
    if parts is not None and len(parts) != len(pages):
        raise ValueError("预测轨迹片段页数与原始笔迹不一致")
    arcs = Counter()
    expected, returned, correct = Counter(), Counter(), Counter()
    pairs, totals = Counter(), Counter()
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
        page_pairs = Counter()
        for i, role in gold.items():
            if role == "ignore":
                ignored += 1
                continue
            label = observed.get(i, "unknown")
            page_pairs[role, label] += 1
            expected[role] += 1
            returned[label] += 1
            correct[role] += int(role == label)
        targets = {(role, ids) for _, role, ids in truth}
        actual = {(role, ids) for _, role, ids in spans}
        exact += len(targets & actual)
        count += len(truth)
        proposed += len(spans)
        page_lines = line_counts(truth, spans)
        pairs.update(page_pairs)
        totals.update(page_lines)

        def describe(seq, other):
            return [dict(line=line, role=role, ranges=ranges(ids), exact=(role, ids) in other)
                    for line, role, ids in seq]
        detail.append(dict(page=number, reference=describe(truth, actual),
                           predicted=describe(spans, targets), lines=page_lines,
                           confusion=confusion_table(page_pairs)))
        if parts is not None:
            page_arcs = arc_counts(strokes, gold, parts[number-1])
            detail[-1]["arc"] = arc_report(page_arcs)
            arcs.update(page_arcs)
    results = {}
    for role in ROLES:
        a, b, c = expected[role], returned[role], correct[role]
        results[role] = dict(reference=a, predicted=b, correct=c, recall=c/a if a else None,
                             precision=c/b if b else None, f1=2*c/(a+b) if a+b else None)
    valid = [v["f1"] for v in results.values() if v["reference"]]
    if not valid:
        raise ValueError("缺少可计分的笔画")
    report = dict(classes=results, macro_f1=sum(valid)/len(valid), unknown=returned["unknown"],
                  ignored=ignored, scored=sum(expected.values()), correct=sum(correct.values()),
                  confusion=confusion_table(pairs), lines=dict(totals),
                  segments=dict(reference=count, predicted=proposed, exact=exact),
                  pages=detail)
    if parts is not None:
        report["arc"] = arc_report(arcs)
    return report


def evaluate_inputs(pages, reference, bundle, *, reference_lines=False, classic=False, include_parts=False):
    out = (reference_line_predictions(pages, reference, bundle, classic=classic)
           if reference_lines else predict(pages, bundle, classic=classic))
    report = score(pages, reference, out["pages"], out["parts"])
    report["mode"] = "classic" if classic else "mixed"
    report["reference_lines"] = reference_lines
    report["all_segments_matched"] = sum(
        bool(p["reference"]) and all(r["exact"] for r in p["reference"]+p["predicted"])
        for p in report["pages"])
    report["page_count"] = len(pages)
    report["inference_ms"] = round(out["ms"], 2)
    report["bundle_bytes"] = bundle.stat().st_size
    if include_parts:
        report["parts"] = out["parts"]
    return report


def evaluate(notebook, reference, bundle, *, reference_lines=False, html=None, classic=False, compare=False):
    pages = [p["strokes"] for p in json.loads(notebook.read_bytes())["pages"]]
    ref = json.loads(reference.read_bytes())
    report = evaluate_inputs(pages, ref, bundle, reference_lines=reference_lines,
                             classic=classic, include_parts=bool(html))
    if html:
        old = (evaluate_inputs(pages, ref, bundle, reference_lines=reference_lines,
                               classic=True) if compare else None)
        write_html(pages, report, html, old)
        report.pop("parts")
    return report


def write_html(pages, report, path, old=None):
    """Keep only coordinate pairs. Do not include transcriptions or notebook metadata."""
    template = (Path(__file__).parent / "web" / "role-report.html").read_text(encoding="utf-8")
    xy = [[[[round(x, 2), round(y, 2)] for x, y, *_ in s] for s in page] for page in pages]
    data = json.dumps(dict(ink=xy, report=report, old=old), separators=(",", ":"), allow_nan=False)
    with path.open("x", encoding="utf-8") as f:
        f.write(template.replace("/*ROLE_DATA*/null", data.replace("<", r"\u003c")))


def evaluate_controls(bundle, *, classic=False):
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
    return evaluate_inputs(pages, {"pages": refs}, bundle, classic=classic)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path, nargs="?")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--controls", action="store_true", help="Run 60 perturbed synthetic lines")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--classic", action="store_true", help="Use the bundle's classic stroke decoder")
    parser.add_argument("--compare", action="store_true", help="Include classic predictions in the HTML")
    parser.add_argument("--reference-lines", action="store_true", help="Diagnostic only, supply line boundaries")
    parser.add_argument("--html", type=Path, help="Create a new local report containing private handwriting")
    parser.add_argument("--json", action="store_true", help="Compact JSON including segment ranges")
    parser.add_argument("--summary", action="store_true", help="Omit per-page segment ranges")
    opts = parser.parse_args()
    if opts.compare and (not opts.html or opts.classic):
        parser.error("--compare requires --html and the default model")
    if opts.controls:
        if opts.notebook or opts.reference or opts.reference_lines or opts.html:
            parser.error("--controls cannot be combined with notebook or report options")
        result = evaluate_controls(opts.bundle, classic=opts.classic)
    else:
        if not opts.notebook or not opts.reference:
            parser.error("provide a notebook and --reference or use --controls")
        result = evaluate(opts.notebook, opts.reference, opts.bundle,
                          reference_lines=opts.reference_lines, html=opts.html, classic=opts.classic,
                          compare=opts.compare)
    if opts.summary:
        result.pop("pages")
    print(json.dumps(result, indent=None if opts.json else 2, allow_nan=False))
