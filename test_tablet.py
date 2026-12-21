"""Run offline note decoding with actual JS and no browser or canvas."""
import json
import re
import shutil
import subprocess
import unittest

from build_tablet import DATA, ROOT, SCRIPTS, TABLET, WEB


class BundleTests(unittest.TestCase):
    def test_entry_order(self):
        source = (WEB/"pen.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'<script src="/([^"]+)"></script>', source), SCRIPTS)
        self.assertNotIn("toBlob", (WEB/"pen.js").read_text(encoding="utf-8"))

    @unittest.skipUnless(TABLET.exists() and DATA.exists() and shutil.which("node"), "build tablet and install Node")
    def test_offline_decoder(self):
        bundle = TABLET.read_text(encoding="utf-8")
        self.assertNotIn("<script src=", bundle)
        self.assertNotIn('href="/', bundle)
        self.assertNotIn("getImageData(", bundle)
        # Run the exact scripts bundled for the tablet, excluding the DOM event handlers.
        code = """
        const fs=require('node:fs'), vm=require('node:vm');
        const scripts=fs.readFileSync('outputs/modu-ink.html','utf-8').split('<script>').slice(1,-1);
        for(const src of scripts)vm.runInThisContext(src.split('</script>')[0]);
        const x=[[[0,3],[53,58]],[[52,1],[0,60]]];
        const el=[[[165,0],[135,0],[125,2],[106,11],[100,27],[105,43],[116,55],[135,60],[166,60]],[[102,28],[160,28]]];
        const E=[[[280,0],[220,0],[220,60],[280,60]],[[222,30],[264,30]]];
        const bars=[0,30,60].map(y=>[[100,y],[165,y]]);
        const tokens=s=>InkEngine.read(s).map(group=>group.map(t=>[t.ids,t.value,t.role]));
        const line=x.concat(el,E);
        const second=line.map(st=>st.map(([x,y])=>[x,y+155]));
        console.log(JSON.stringify([tokens(line),tokens(el),tokens(bars),tokens(x.concat(bars,E)),tokens(line.concat(second))]));
        """
        result = subprocess.run(["node", "-e", code], cwd=ROOT, text=True,
                                capture_output=True, check=True, encoding="utf-8")
        full, isolated, bars, identity, both = json.loads(result.stdout)
        self.assertEqual([t[0] for t in full[0]], [[0, 1], [2, 3], [4, 5]])
        self.assertEqual([t[1] for t in full[0]], ["x", "∈", "E"])
        self.assertTrue(all(t[2] == "math" for t in full[0]))
        self.assertEqual(isolated[0][0][2], "unknown")
        self.assertEqual(bars[0][0][2], "unknown")
        self.assertEqual(identity[0][1][1:], ["≡", "math"])
        self.assertEqual(len(both), 2)
        self.assertEqual(sorted(i for row in both for t in row for i in t[0]), list(range(12)))


if __name__ == "__main__":
    unittest.main()
