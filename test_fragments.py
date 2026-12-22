"""Local geometry, point-range editing invariants, and the real tablet decoder."""
import json
import shutil
import subprocess
import unittest

from build_tablet import ROOT, TABLET


@unittest.skipUnless(shutil.which("node"), "Node required")
class FragmentTests(unittest.TestCase):
    def run_script(self, code, bundle=False):
        script = r"""
        const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
        for(const path of ["web/roles.js","web/fragment-field.js","web/fragments.js"])
          vm.runInThisContext(fs.readFileSync(path,"utf8"),{filename:path});
        """
        if bundle:
            script = r"""
            const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
            for(const src of fs.readFileSync('outputs/modu-ink.html','utf8').split('<script>').slice(1,-1))
              vm.runInThisContext(src.split('</script>')[0]);
            """
        result = subprocess.run(["node", "-e", script + code], cwd=ROOT, text=True, encoding="utf-8",
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr[-1200:])
        return result.stdout

    def test_projection_uses_distance_and_treats_taps_separately(self):
        self.run_script(r"""
        const strokes=[[[1,0],[2,0],[3,0],[10,0]],[[12,0]]];
        const line=[{value:"A",role:"zh",ids:[0,1],edited:true,
          parts:[[0,0,1,"zh"],[0,1,2,"zh"],[0,2,3,"math"],[1,0,0,"math"]]}];
        const before=JSON.stringify(line);
        assert.deepEqual(InkFragments.project(line,strokes),
          [{ids:[0],role:"math"},{ids:[1],role:"math"}]);
        const ts=InkFragments.expand(line), rs=InkRoles.segments(ts);
        assert.deepEqual(rs.map(r=>r.ids),[[0],[0,1]]);
        assert.deepEqual(rs[0].parts,[[0,0,2,"zh"]]);
        assert.ok(ts.every(t=>t.edited && t.partial));
        assert.equal(JSON.stringify(line),before);
        const alt=[{ids:[0],value:"字"},{ids:[1],value:"="}];
        assert.equal(InkRoles.reconcile(rs,alt,[0,1])[0].text,"A");
        """)

    def test_every_sample_edge_covered_and_input_unchanged(self):
        self.run_script(r"""
        const ink=[[[3,5]],[[0,0],[0,0],[3,4],[5,4],[7,1]],[[5,6],[5,6]]];
        const p=FragmentField.profile(ink,[0,1,2]);
        for(const s of ink) {
          const segs=InkFragments.slices(s,p);
          assert.equal(segs[0].a,0); assert.equal(segs.at(-1).b,s.length-1);
          segs.slice(1).forEach((q,i)=>assert.equal(q.a,segs[i].b));
        }
        const t=[{ids:[0,1,2],value:"?",role:"unknown"}];
        InkFragments.route(t,ink,null);
        assert.deepEqual(t[0].parts,[[0,0,0,"unknown"],[1,0,4,"unknown"],[2,0,1,"unknown"]]);
        """)

    def test_compact_glyph_needs_connector_with_ink_on_both_sides(self):
        self.run_script(r"""
        const permitted=s=>InkFragments.canSeparate(s,100);
        assert.equal(permitted([[0,70],[20,0],[40,70],[60,0],[80,70]]),false);
        assert.equal(permitted([[0,0],[40,0]]),false);
        assert.equal(permitted([[0,0],[68,0],[65,50]]),false);
        assert.equal(permitted([[0,0],[0,60],[72,60]]),false);
        assert.equal(permitted([[0,0],[0,50],[50,40],[45,70]]),true);
        assert.equal(permitted([[0,0],[0,50],[0,50],[20,46],[50,40],[45,70]]),true);
        """)

    def test_english_cue_survives_bad_spacing_without_promoting_lone_variables(self):
        self.run_script(r"""
        assert.equal(InkRoles.proseCue("","L et"),true);
        assert.equal(InkRoles.proseCue("字母","x"),true);
        assert.equal(InkRoles.proseCue("","be a real number"),true);
        assert.equal(InkRoles.proseCue("","a"),false);
        assert.equal(InkRoles.proseCue("","AB cd"),false);
        """)

    def test_different_context_on_a_single_contact(self):
        self.run_script(r"""
        // A long left-to-right contact, then a vertical. The compact
        // right-angle case below should instead stay a single glyph.
        const weights=Array(150).fill(0);
        for(let i=1;i<50;i+=5){weights[i]=100;weights[100+i+1]=100;}
        const layer={kernel:1,dilation:1,weight:Buffer.from(Int8Array.from(weights)).toString("base64"),
          scale:1,bias:[0,-15,0]};
        const ink=[Array.from({length:101},(_,i)=>[2*Math.min(50,i),Math.max(0,i-50)])];
        const line=[{value:"?",ids:[0],role:"unknown"}], before=JSON.stringify(ink);
        InkFragments.route(line,ink,{channels:50,layers:[layer]});
        const parts=line[0].parts;
        assert.equal(parts[0][3],"zh");assert.equal(parts.at(-1)[3],"math");
        assert.equal(parts[0][1],0);assert.equal(parts.at(-1)[2],100);
        assert.equal(JSON.stringify(ink),before);
        const compact=ink.map(s=>s.map(([x,y])=>[x/2,y]));
        const glyph=[{value:"?",ids:[0],role:"unknown"}];
        InkFragments.route(glyph,compact,{channels:50,layers:[layer]});
        assert.equal(glyph[0].parts.length,1);
        """)

    @unittest.skipUnless(TABLET.is_file(), "build offline package first")
    def test_packed_decoder_has_two_roles_on_one_pen_down(self):
        result = self.run_script(r"""
        if(!INK_DATA.fragments){ console.log("absent"); }else{
          const s=INK_DATA.joinedExample;
          const old=InkEngine.read(s,"classic",true)[0],line=InkEngine.read(s,"mixed",true)[0];
          assert.ok(old.every(t=>!t.parts));
          const parts=line.flatMap(t=>t.parts);
          for(const [i,stroke] of s.entries()){
            const ranges=parts.filter(p=>p[0]===i);
            assert.equal(ranges[0][1],0);assert.equal(ranges.at(-1)[2],stroke.length-1);
            ranges.slice(1).forEach((p,j)=>assert.equal(p[1],ranges[j][2]));
          }
          console.log(JSON.stringify(parts.filter(p=>p[0]===14)));
        }
        """, bundle=True)
        if result.strip() == "absent":
            self.skipTest("train the optional local model first")
        # This probe uses only coordinates. Allow a different boundary within the connector.
        spans = json.loads(result)
        self.assertEqual(spans[0][3], "zh")
        self.assertEqual(spans[-1][3], "en")
        self.assertTrue(4 <= spans[0][2] <= 16)


if __name__ == "__main__":
    unittest.main()
