"""Paired cross-role pen-lift stress test, using human line breaks.

Each line gets at most one synthetic join. Use the shortest end-to-start gap
between consecutive page strokes with different scored roles. A candidate's
gap cannot exceed 1.2 times the lower 80th percentile of positive stroke sizes.
No predictions enter selection. No source IDs, labels or bridge masks enter JS.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess

from evaluate_roles import ROLES, expand

ROOT = Path(__file__).resolve().parent
RUNNER = r"""
const fs=require("node:fs"), vm=require("node:vm");
const ctx=vm.createContext({atob,btoa,TextEncoder,TextDecoder,performance});
const html=fs.readFileSync(process.argv[1],"utf8");
for(const m of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
  if(!m[1].includes("document.getElementById("))vm.runInContext(m[1],ctx);
}
const read=vm.runInContext("InkEngine.read",ctx);
const data=fs.readFileSync(0,"utf8");
function run(mode) {
  return JSON.parse(data).map(row=>read(row,mode,true).flat().flatMap(t=>
    mode==="mixed" && t.parts?.length ? t.parts :
    t.ids.map(i=>[i,0,row[i].length-1,t.role])
  ));
}
process.stdout.write(JSON.stringify({classic:run("classic"),mixed:run("mixed")}));
"""


@dataclass
class Source:
    """The original edge k now runs from merged[offset+k] to merged[offset+k+1]."""
    original_id: int
    role: str
    merged_id: int
    offset: int
    lengths: list


@dataclass
class Row:
    ink: list
    sources: list
    pair: tuple | None  # indices in sources, always in pen order


def distance(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])


def extent(stroke):
    x, y = zip(*(pt[:2] for pt in stroke))
    return max(max(x)-min(x), max(y)-min(y))


def make_row(strokes, ids, labels):
    """Keep original samples unchanged. Insert only interpolated points."""
    ids = sorted(ids)
    ink = [strokes[i] for i in ids]
    sizes = sorted(n for n in map(extent, ink) if n > 0)
    unit = sizes[math.floor(.8 * (len(sizes)-1))] if sizes else 0
    sources = [Source(i, labels[i], k, 0, [distance(a, b) for a, b in zip(s, s[1:])])
               for k, (i, s) in enumerate(zip(ids, ink))]
    choices = []
    for k, (a, b) in enumerate(zip(sources, sources[1:])):
        if b.original_id != a.original_id + 1 or a.role == b.role:
            continue
        if a.role not in ROLES or b.role not in ROLES or not any(a.lengths) or not any(b.lengths):
            continue
        gap = distance(ink[k][-1], ink[k+1][0])
        if gap <= 1.2 * unit:
            choices.append((gap, k))
    if not choices:
        return Row(ink, sources, None)

    gap, k = min(choices)  # the earliest eligible pair wins ties
    first, second = ink[k:k+2]
    n = max(2, math.ceil(16 * gap / unit))
    bridge = [[a + (b-a) * j / n for a, b in zip(first[-1], second[0])] for j in range(1, n)]
    ink[k:k+2] = [first + bridge + second]
    sources[k+1].offset = len(first) + len(bridge)
    for source in sources[k+1:]:
        source.merged_id -= 1
    return Row(ink, sources, (k, k+1))


def prepare(pages, reference):
    rows = []
    for strokes, ref in zip(pages, reference["pages"], strict=True):
        if "sha256" in ref:
            raw = json.dumps(strokes, separators=(",", ":")).encode()
            if sha256(raw).hexdigest() != ref["sha256"]:
                raise ValueError("笔画与参考文件不一致")
        assigned, _ = expand(ref, len(strokes))
        if len(assigned) != len(strokes):
            raise ValueError("逐行评测需要标注所有笔画，可用 ignore 排除题号等")
        for line in ref["lines"]:
            ids = [i for _, *pairs in line["segments"]
                   for a, b in zip(pairs[::2], pairs[1::2]) for i in range(a, b+1)]
            if ids:
                rows.append(make_row(strokes, ids, assigned))
    return rows


def plan(rows):
    pairs = Counter()
    digest = sha256()
    for row in rows:
        digest.update(json.dumps(row.ink, separators=(",", ":"), allow_nan=False).encode())
        if row.pair:
            pairs["->".join(row.sources[k].role for k in row.pair)] += 1
    return dict(lines=len(rows), pairs=sum(pairs.values()), by_direction=dict(pairs),
                input_sha256=digest.hexdigest())


def predictions(rows, bundle):
    """Only the stroke point arrays are serialized to the trusted offline engine."""
    result = subprocess.run(["node", "-e", RUNNER, str(bundle.resolve())],
                            input=json.dumps([row.ink for row in rows], allow_nan=False).encode(),
                            capture_output=True, timeout=300, check=True)
    return json.loads(result.stdout)


def edge_roles(ink, parts):
    # [i,a,b] covers points a through b, so only edge indices a ... b-1.
    edges = [[None] * (len(stroke)-1) for stroke in ink]
    for i, a, b, role in parts:
        if (any(type(j) is not int for j in (i, a, b)) or not 0 <= i < len(ink)
                or not 0 <= a <= b < len(ink[i])):
            raise ValueError("预测点索引越界")
        if any(r is not None for r in edges[i][a:b]):
            raise ValueError("原笔画区间被重复预测")
        edges[i][a:b] = [role if role in ROLES else "unknown"] * (b-a)
    return edges


def score(rows, outputs):
    """Arclength-weighted micro accuracy. Missing/unknown predictions count as misses."""
    total, correct = Counter(), Counter()
    pairs = both = two = split_majorities = false_cuts = unjoined = extra = 0
    for row, parts in zip(rows, outputs, strict=True):
        covered = edge_roles(row.ink, parts)
        sides = []
        for k, src in enumerate(row.sources):
            if src.role not in ROLES or not any(src.lengths):
                continue
            observed = covered[src.merged_id][src.offset:src.offset+len(src.lengths)]
            lengths = Counter()
            for role, length in zip(observed, src.lengths, strict=True):
                if length > 0:
                    lengths[role or "unknown"] += length
            known = set(lengths).intersection(ROLES)
            size, hits = sum(src.lengths), lengths[src.role]
            fields = ["all_lines"]
            if row.pair:
                fields.append("joined_lines")
            if row.pair and k in row.pair:
                fields.extend(["first" if k == row.pair[0] else "second", "joined_sides"])
                majority = next((r for r in known if lengths[r] > size/2), None)
                sides.append((hits > size/2, majority, known))
                extra += len(known) > 1
            else:
                unjoined += 1
                false_cuts += len(known) > 1
            for field in fields:
                total[field] += size
                correct[field] += hits
        if row.pair:
            pairs += 1
            (ok1, mode1, labels1), (ok2, mode2, labels2) = sides
            both += ok1 and ok2
            two += len(labels1 | labels2) > 1
            split_majorities += mode1 is not None and mode2 is not None and mode1 != mode2

    return dict(pairs=pairs, both_majorities_correct=both, two_known_roles=two,
                distinct_majorities=split_majorities, unjoined_scored_strokes=unjoined,
                unjoined_false_cuts=false_cuts, joined_sides_overcut=extra,
                arc_accuracy={k: round(correct[k]/total[k], 6) if total[k] else None
                              for k in ("first", "second", "joined_sides", "joined_lines", "all_lines")})


def evaluate(notebook, reference, bundle, plan_only=False):
    pages = [p["strokes"] for p in json.loads(notebook.read_bytes())["pages"]]
    rows = prepare(pages, json.loads(reference.read_bytes()))
    report = {"plan": plan(rows)}
    if not plan_only:
        report.update({mode: score(rows, parts) for mode, parts in predictions(rows, bundle).items()})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, default=ROOT / "outputs" / "modu-ink.html")
    parser.add_argument("--plan-only", action="store_true", help="Only inspect counts, never run the bundle")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.notebook, args.reference, args.bundle, args.plan_only), indent=2))
