"""Score actual browser grouping AND character guesses on raw CROHME 2012 ink."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from statistics import median
from xml.etree import ElementTree
from zipfile import ZipFile

from build_tablet import ROOT
from train_ink_groups import splits

SYMBOLS = dict(zip(r"""\alpha \beta \sqrt \rightarrow \times \sum \int \pi \leq \geq
                    \theta \infty \neq \lt \} \{ \pm \div \forall \phi \in \gt \gamma
                    \exists \ldots \log \sin \cos \lim \tan -""".split(),
                   "α β √ → × ∑ ∫ π ≤ ≥ θ ∞ ≠ < } { ± ÷ ∀ ϕ ∈ > γ ∃ … log sin cos lim tan −".split(),
                   strict=True))


def labeled(archive, test):
    """Join by exact sequence only after the training-first deduplication."""
    def key(strokes):
        return json.dumps(strokes, separators=(",", ":"))

    by_ink = {key(ink): index for index, (ink, _) in enumerate(test)}
    results = [None] * len(test)
    with ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            if not name.startswith("ICFHR_package/CROHME2012_data/testDataGT/") or not name.endswith(".inkml"):
                continue
            root = ElementTree.fromstring(z.read(name))
            lines = {}
            for trace in root.findall("{*}trace"):
                identity = trace.get("id", trace.get("{http://www.w3.org/XML/1998/namespace}id"))
                lines[identity] = [list(map(float, entry.split()[:2]))
                                   for entry in trace.text.split(",") if entry.strip()]
            index = by_ink.pop(key(list(lines.values())), None)
            if index is None:
                continue
            ids = list(lines)
            gold = {}
            for e in root.iterfind(".//{*}traceGroup"):
                refs = e.findall("{*}traceView")
                if refs:
                    group = tuple(sorted(ids.index(ref.get("traceDataRef")) for ref in refs))
                    label = e.findtext('{*}annotation[@type="truth"]').strip()
                    gold[group] = SYMBOLS.get(label, label)
            assert set(gold) == test[index][1]
            results[index] = gold
    assert all(results)
    return results


def evaluate(path, no_context=False):
    _, rows = splits(path)
    labels = labeled(path, rows)
    script = """
    const fs=require("node:fs"), vm=require("node:vm");
    for (const file of ["models/ink-data.js","web/stroke-model.js","web/ink-groups.js","web/ink-context.js",
                        "web/han-shape.js","web/ink-sums.js","web/roles.js","web/fragment-field.js",
                        "web/fragments.js","web/decode.js"])
      vm.runInThisContext(fs.readFileSync(file, "utf8"),{filename:file});
    if(process.argv[1]==="without") vm.runInThisContext("INK_DATA.context=null;");
    const records = JSON.parse(fs.readFileSync(0, "utf8"));
    const predictions = records.map(ink=>{
      const start=performance.now();
      const tokens=InkEngine.read(ink,"mixed").flat().map(t=>[t.ids,t.value,t.role]);
      return {tokens,ms:performance.now()-start};
    });
    process.stdout.write(JSON.stringify(predictions));
    """
    result = subprocess.run(["node", "-e", script, "without" if no_context else "with"],
                            cwd=ROOT, text=True, capture_output=True, check=True,
                            encoding="utf-8", input=json.dumps([ink for ink, _ in rows]))
    predictions = json.loads(result.stdout)
    total = proposed = correct = all_ok = aligned = 0
    errors = Counter()
    for expected, rec in zip(labels, predictions, strict=True):
        observed = {tuple(sorted(ids)): glyph for ids, glyph, _ in rec["tokens"]}
        assert sorted(i for group in observed for i in group) == sorted(i for group in expected for i in group)
        total += len(expected)
        proposed += len(observed)
        all_ok += int(expected == observed)
        aligned += len(set(expected) & set(observed))
        for group, label in expected.items():
            if observed.get(group) == label:
                correct += 1
            elif group in observed:
                errors[label, observed[group]] += 1
    summary = dict(expressions=len(labels), true_symbols=total, proposed=proposed, aligned=aligned,
                   correct=correct, f1=round(2*correct/(total+proposed), 5), every_symbol_correct=all_ok,
                   median_ms=round(median(r["ms"] for r in predictions[1:]), 2),
                   confusions=errors.most_common(10))
    print(json.dumps(summary, ensure_ascii=False))
    filename = "tablet-no-context.json" if no_context else "tablet-evaluation.json"
    (ROOT/"outputs"/filename).write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=ROOT/"data"/"ICFHR_package.zip")
    parser.add_argument("--no-context", action="store_true", help="Disable only the extra formula classifier")
    opts = parser.parse_args()
    evaluate(opts.archive, opts.no_context)
