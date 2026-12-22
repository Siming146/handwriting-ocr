"""Run the tablet's JavaScript sources on typed token controls and unlabelled ink."""
import json
import shutil
import subprocess
import unittest

from build_tablet import DATA, ROOT, SCRIPTS, TEMPLATES
from role_samples import examples


def run_js(scripts, body, payload):
    source = r"""
    const fs=require("node:fs"), vm=require("node:vm");
    for(const file of process.argv.slice(1))
        vm.runInThisContext(fs.readFileSync(file,"utf8"),{filename:file});
    const inputs=JSON.parse(fs.readFileSync(0,"utf8"));
    """ + body
    result = subprocess.run(["node", "-e", source, *scripts], cwd=ROOT, input=json.dumps(payload),
                            capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "Node required for browser role tests")
class RoleRouting(unittest.TestCase):
    def test_spelling_and_variable_context(self):
        cases = {
            "Let a be a real number": [("en", "Let"), ("math", "a"), ("en", "be a real number")],
            "字母 E": [("zh", "字母"), ("en", "E")],
            "设 E 可测": [("zh", "设"), ("math", "E"), ("zh", "可测")],
            "字母 E 设 E 可测": [("zh", "字母"), ("en", "E"), ("zh", "设"), ("math", "E"), ("zh", "可测")],
            "ε": [("unknown", "ε")],
            "x": [("unknown", "x")],
            "Cauchy-Schwarz": [("en", "Cauchy-Schwarz")],
            "Cauchy − Schwarz 不等式": [("en", "Cauchy−Schwarz"), ("zh", "不等式")],
            "Let x∈E": [("en", "Let"), ("math", "x∈E")],
            "证明 Let x∈E": [("zh", "证明"), ("en", "Let"), ("math", "x∈E")],
            "": [],
        }
        body = r"""
        const output=inputs.map(sentence=>{
            const tokens=[];
            for(let i=0;i<sentence.length;i++){
                if(sentence[i]===" ")continue;
                tokens.push({value:sentence[i],space:sentence[i-1]===" ",ids:[tokens.length]});
            }
            const roles=InkRoles.classify(tokens);
            tokens.forEach((t,i)=>{t.role=roles[i];});
            const segments=InkRoles.segments(tokens);
            return {roles,spans:segments.map(r=>[r.role,r.text]),ids:segments.flatMap(r=>r.ids)};
        });
        process.stdout.write(JSON.stringify(output));
        """
        outputs = run_js(["web/roles.js"], body, list(cases))
        for (text, spans), result in zip(cases.items(), outputs, strict=True):
            with self.subTest(text=text):
                labels = [role for role, word in spans for c in word if c != " "]
                self.assertEqual(result["roles"], labels)
                self.assertEqual(result["ids"], list(range(len(labels))))
                self.assertEqual(result["spans"], [list(run) for run in spans])

    def test_review_alignment(self):
        # A word written after the formula can appear first in reading order.
        output = run_js(["web/roles.js"], r"""
        const members=[2,4,7,9,12];
        const glyphs=[{ids:[3,4],value:"Let"},{ids:[0,1,2],value:"x∈E",role:"math"}];
        const runs=InkRoles.segments([{ids:[12,9],value:"LeT",role:"en"},
          {ids:[2,4,7],value:"X∈E",role:"math",edited:true}]);
        const read=gs=>InkRoles.reconcile(runs,gs,members).map(s=>s.text);
        const bad=([a,b])=>read([{...glyphs[0],ids:a},{...glyphs[1],ids:b}]);
        process.stdout.write(JSON.stringify([read(glyphs),read(null),...inputs.map(bad)]));
        """, [[[3, 4], [0, 1]], [[3, 4], [0, 1, 2, 3]], [[3, 4], [0, 1, 5]],
              [[3, 4], [0, 1, 2.5]], [[2, 3, 4], [0, 1]]])
        self.assertEqual(output[0], ["Let", "X∈E"])
        self.assertEqual(output[1:], [["LeT", "X∈E"]] * 6)

    @unittest.skipUnless(DATA.is_file() and TEMPLATES.is_file(), "run build_tablet.py first")
    def test_role_per_original_stroke(self):
        samples = examples()
        self.assertEqual(len(samples), 12)
        scripts = ["models/ink-data.js"] + ["web/" + name for name in SCRIPTS[1:] if name != "pen.js"]
        body = r"""
        const output=inputs.map(ink=>{
            const rows=InkEngine.read(ink);
            return rows.map(tokens=>InkRoles.segments(tokens).map(t=>[t.role,t.ids,t.text]));
        });
        process.stdout.write(JSON.stringify(output));
        """
        # Only XY pen trajectories cross into the browser decoder. Keep all answers here.
        output = run_js(scripts, body, [s["strokes"] for s in samples])
        for i, (sample, rows) in enumerate(zip(samples, output, strict=True)):
            with self.subTest(index=i, text=sample["reference"]):
                self.assertEqual(len(rows), 1)
                runs = rows[0]
                indexed = sorted((idx, role) for role, ids, _ in runs for idx in ids)
                self.assertEqual([idx for idx, _ in indexed], list(range(len(sample["strokes"]))))
                self.assertEqual([role for _, role in indexed], sample["labels"], msg=str(runs))


if __name__ == "__main__":
    unittest.main()
