"""Check the compiled tablet recognizer using public ink and a synthetic pen-lift control.

Use --bundle only with a trusted local build. The inline recognition scripts run
under Node. No files are written. The Chinese controls are the reference shapes
themselves, not an estimate of natural handwriting accuracy.
"""
import argparse
import base64
import json
from pathlib import Path
import re
import subprocess

from evaluate_tablet import ROOT, SYMBOLS
from trajectory import examples

# Match the tablet's displayed glyph inventory. Unknown LaTeX remains literal.
DISPLAY = {
    **SYMBOLS,
    **dict(zip(
        r"""\mu \nu \sigma \Sigma \delta \epsilon \varepsilon \zeta \eta \vartheta \iota \kappa
        \lambda \xi \rho \tau \upsilon \varphi \chi \psi \omega \Gamma \Delta \Theta \Lambda \Xi
        \Pi \Omega \Phi \Psi \iint \oint \notin \ni \subset \subseteq \supset \supseteq \cup \cap
        \bigcap \bigcup \partial \prod \approx \equiv \le \ge \ne \emptyset \mp \leftarrow
        \Rightarrow \leftrightarrow \cdot \bullet \circ \prime \vee \wedge \sim \frac \overline
        \underline \dot \backslash \angle \hat \tilde \nabla \perp \neg \propto \Leftrightarrow
        \mathbb{R} \mathbb{N} \mathbb{Z} \mathbb{Q} \mathbb{C} \mathbb{E} \mathbb{P}""".split(),
        "μ ν σ Σ δ ε ε ζ η ϑ ι κ λ ξ ρ τ υ φ χ ψ ω Γ Δ Θ Λ Ξ Π Ω Φ Ψ ∬ ∮ ∉ ∋ ⊂ ⊆ ⊃ ⊇ ∪ ∩ "
        "⋂ ⋃ ∂ ∏ ≈ ≡ ≤ ≥ ≠ ∅ ∓ ← ⇒ ↔ · • ∘ ′ ∨ ∧ ∼ − − − · \\ ∠ ^ ~ ∇ ⊥ ¬ ∝ ⇔ ℝ ℕ ℤ ℚ ℂ 𝔼 ℙ".split(), strict=True))
}

RUNNER = r"""
const fs = require("node:fs"), vm = require("node:vm");
const html = fs.readFileSync(process.argv[1], "utf8");
for (const [, code] of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
  if (!code.includes("document.getElementById(")) vm.runInThisContext(code);
}
const {math, chinese} = JSON.parse(fs.readFileSync(0, "utf8"));
const symbols = math.map(ink => InkEngine.read(ink, "mixed", true).flat().map(t => [t.ids,t.value]));
function one(ink) {
  const tokens = InkEngine.read(ink, "single", true).flat();
  if (tokens.length !== 1) throw new Error("Expected a single token");
  const t = tokens[0];
  return [t.value, [...new Set([t.value,...t.options])]];
}
const controls = chinese.map(ink => [
  one(ink), one([ink[0].slice(0,3),ink[0].slice(2),...ink.slice(1)])
]);
process.stdout.write(JSON.stringify({symbols,controls}));
"""


def templates():
    """Decode the same fixed five-coordinate controls regardless of tested bundle."""
    by_count, _ = json.loads((ROOT / "models" / "hanzi-v1.json").read_bytes())
    for count, (labels, encoded) in by_count.items():
        data, stride = base64.b64decode(encoded), int(count) * 10
        if len(data) != stride * len(labels):
            raise ValueError("Unexpected Chinese template format")
        for j, label in enumerate(labels):
            piece = data[j*stride:(j+1)*stride]
            yield label, [list(zip(piece[k:k+10:2], piece[k+1:k+10:2])) for k in range(0, stride, 10)]


def evaluate(bundle):
    items = list(examples(held=True))
    controls = list(templates())
    payload = {"math": [ink for _, _, ink in items], "chinese": [ink for _, ink in controls]}
    run = subprocess.run(["node", "-e", RUNNER, str(bundle.resolve())], input=json.dumps(payload),
                         text=True, encoding="utf-8", stdout=subprocess.PIPE, check=True)
    out = json.loads(run.stdout)
    han_rows = han_tokens = tokens = whole = correct = unmapped = 0
    for (_, label, ink), group in zip(items, out["symbols"], strict=True):
        glyphs = [s for _, s in group]
        hits = sum(bool(re.search(r"[\u3400-\u9fff]", value)) for value in glyphs)
        tokens += len(group)
        han_tokens += hits
        han_rows += hits > 0
        unmapped += label.startswith("\\") and label not in DISPLAY
        if len(group) == 1 and sorted(group[0][0]) == list(range(len(ink))):
            whole += 1
            correct += glyphs[0] == DISPLAY.get(label, label)
    result = {"math_mixed": dict(samples=len(items), tokens=tokens, han_samples=han_rows,
                                 han_tokens=han_tokens, whole_groups=whole,
                                 correct_display=correct, literal_latex_samples=unmapped)}
    for index, condition in enumerate(("original", "split_first")):
        top1 = top5 = recall = 0
        for (label, _), pair in zip(controls, out["controls"], strict=True):
            first, choices = pair[index]
            top1 += label == first
            top5 += label in choices[:5]
            recall += label in choices
        result[condition] = dict(templates=len(controls), top1=top1, top5=top5, any_candidate=recall)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=ROOT / "outputs" / "modu-ink.html")
    print(json.dumps(evaluate(parser.parse_args().bundle), indent=2))
