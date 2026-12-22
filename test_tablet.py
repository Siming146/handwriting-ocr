"""Run offline note decoding with actual JS and no browser or canvas."""
import json
import re
import shutil
import subprocess
import unittest

from build_tablet import DATA, ROOT, SCRIPTS, TABLET, WEB


class BundleTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "install Node for page partition tests")
    def test_dense_page_preserves_every_stroke_and_delayed_writing(self):
        code = """
        const assert=require('node:assert/strict');
        const strokes=[];
        for(let y=0;y<20;y++)
          for(let x=0;x<52;x++)strokes.push([[x*20,y*50],[x*20+7,y*50+16]]);
        strokes.push([[4,5],[4,7]]);
        const ids=strokes.map((_,i)=>i);
        const batches=inkBatches(strokes,ids,'mixed');
        assert.equal(batches.length,20);
        assert.equal(batches[0].ids.at(-1),1040);
        assert.deepEqual(batches.flatMap(b=>b.ids).sort((a,b)=>a-b),ids);
        assert.throws(()=>inkBatches(strokes,ids,'single'));
        const long=ids.map(i=>[[i*10,3],[i*10+6,6]]);
        const pieces=inkBatches(long,ids,'mixed');
        assert.ok(pieces.every(b=>b.ids.length<=144));
        assert.deepEqual(pieces.flatMap(b=>b.ids),ids);
        """
        source = (WEB/"ink-lines.js").read_text(encoding="utf-8")
        subprocess.run(["node", "-e", source+code], cwd=ROOT, check=True)

    def test_entry_order(self):
        source = (WEB/"pen.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'<script src="/([^"]+)"></script>', source), SCRIPTS)
        self.assertNotIn("toBlob", (WEB/"pen.js").read_text(encoding="utf-8"))

    @unittest.skipUnless(TABLET.exists() and shutil.which("node"), "build tablet and install Node")
    def test_shape_and_limit_integration(self):
        code = r"""
        const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
        for(const src of fs.readFileSync('outputs/modu-ink.html','utf8').split('<script>').slice(1,-1))
          vm.runInThisContext(src.split('</script>')[0]);
        const ink=[[[0,0],[100,0]], [[0,5],[56,55],[4,100],[100,98]],
          [[12,125],[24,155],[23,137]], [[35,134],[56,134]], [[36,144],[55,144]],
          [[79,121],[80,159]], [[20,-21],[32,-51],[45,-20],[71,-49]]];
        const tokens=InkEngine.read(ink,'mixed').flat();
        assert.equal(tokens[0].value,'∑');
        assert.deepEqual(tokens[0].ids,[0,1]);
        assert.equal(tokens.filter(t=>t.prefix==='_{' ).length,1);
        assert.equal(tokens.filter(t=>t.prefix==='^{' ).length,1);
        assert.deepEqual(tokens.flatMap(t=>t.ids).sort((a,b)=>a-b),ink.map((_,i)=>i));
        if(INK_DATA.shape){
          const [labels,packed]=INK_DATA.hanzi[6];
          const raw=Buffer.from(packed,'base64');
          const glyph=Array.from({length:6},(_,s)=>Array.from({length:5},(_,i)=>
            [raw[10*s+2*i],raw[10*s+2*i+1]]));
          const cut=[glyph[0].slice(0,3),glyph[0].slice(2),...glyph.slice(1)];
          assert.equal(HanShape.rank(glyph)[0][0],HanShape.rank(cut.reverse())[0][0]);
          assert.ok(InkEngine.read(cut,"single")[0][0].options.includes(labels[0]));
          const model=INK_DATA.shape;
          INK_DATA.shape=null;
          assert.equal(InkEngine.read(glyph,"single")[0][0].value,labels[0]);
          INK_DATA.shape=model;
        }
        """
        subprocess.run(["node", "-e", code], cwd=ROOT, check=True)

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
