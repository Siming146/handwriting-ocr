"""Synthetic regression tests for page-level stroke roles."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from evaluate_roles import expand, predict, score


class RoleTests(unittest.TestCase):
    def setUp(self):
        self.ink = [[[[i, 0]] for i in range(7)]]
        self.gold = {"pages": [{"lines": [
            {"line": 1, "segments": [["ignore", 6, 6], ["zh", 0, 0, 5, 5], ["en", 1, 2]]},
            {"line": 2, "segments": [["math", 3, 4]]}
        ]}]}

    def test_match_by_membership(self):
        pred = [[[["math", [3, 4]]], [["zh", [5]], ["zh", [0]], ["en", [1, 2, 6]]]]]
        result = score(self.ink, self.gold, pred)
        self.assertEqual(result["macro_f1"], 1)
        self.assertEqual(result["segments"]["exact"], 3)
        self.assertEqual(result["ignored"], 1)
        self.assertEqual(result["pages"][0]["predicted"][1]["ranges"], [0, 0, 5, 5])

    def test_abstentions_and_missing(self):
        pred = [[[["zh", [0, 5]], ["unknown", [1]], ["math", [2, 4]]]]]
        r = score(self.ink, self.gold, pred)
        self.assertEqual(r["unknown"], 2)
        self.assertEqual(r["classes"]["en"]["recall"], 0)
        self.assertEqual(r["classes"]["math"]["f1"], .5)
        self.assertEqual(r["macro_f1"], .5)
        self.assertEqual(r["segments"]["exact"], 1)

    def test_line_break_does_not_join_segments(self):
        pred = [[[["zh", [0]]], [["zh", [5]]]]]
        r = score(self.ink, self.gold, pred)
        self.assertEqual(r["classes"]["zh"]["recall"], 1)
        self.assertEqual(r["segments"]["exact"], 0)

    def test_duplicate_ranges_rejected(self):
        with self.assertRaises(ValueError):
            expand({"lines": [{"line": 1, "segments": [["en", 0, 2], ["math", 2, 3]]}]}, 4)

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_bundle_indices_and_no_labels(self):
        script = """<script>
        function inkBatches(ink,ids,mode){
          if (!Array.isArray(ink[0][0]) || mode!=="mixed") throw Error();
          return [{ids:ids.reverse(),oneLine:true}];
        }
        const InkEngine={read:ink=>[ink.map((s,i)=>({ids:[i],role:"zh"}))]};
        </script>"""
        with TemporaryDirectory() as folder:
            path = Path(folder)/"synthetic.html"
            path.write_bytes(script.encode())
            result = predict(self.ink, path)
            self.assertEqual(result["pages"][0][0][0], ["zh", [6]])


if __name__ == "__main__":
    unittest.main()
