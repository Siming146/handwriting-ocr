"""Synthetic regression tests for page-level stroke roles."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from evaluate_roles import expand, predict, reference_line_predictions, score, write_html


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

    def test_per_page_lines_and_confusion(self):
        # Page one reverses line order, page two both splits and merges.
        pages = self.ink * 2
        refs = {"pages": self.gold["pages"] * 2}
        pred = [
            [[["en", [4, 3]]], [["zh", [0, 5, 1, 2]]], [["zh", [6]]]],
            [[["en", [1, 3]], ["unknown", [5]]], [["math", [0]]], [["zh", [4]]]]
        ]
        r = score(pages, refs, pred)
        first, second = r["pages"]
        self.assertEqual(first["lines"], dict(reference=2, predicted=2, exact=2, split=0, merged=0))
        self.assertEqual(second["lines"], dict(reference=2, predicted=3, exact=0, split=2, merged=1))
        self.assertEqual(r["lines"], dict(reference=4, predicted=5, exact=2, split=2, merged=1))
        self.assertEqual(first["confusion"]["math"], {"zh": 0, "en": 2, "math": 0, "unknown": 0})
        self.assertEqual(second["confusion"]["en"]["unknown"], 1)  # omitted stroke
        self.assertEqual(second["confusion"]["zh"]["unknown"], 1)  # explicit abstention
        self.assertEqual(r["confusion"], {
            "zh": {"zh": 2, "en": 0, "math": 1, "unknown": 1},
            "en": {"zh": 2, "en": 1, "math": 0, "unknown": 1},
            "math": {"zh": 1, "en": 3, "math": 0, "unknown": 0}
        })

    def test_absent_lines_are_not_splits(self):
        self.gold["pages"][0]["lines"][0]["segments"].pop(0)
        self.gold["pages"][0]["lines"].append({"line": 3, "segments": [["ignore", 6, 6]]})
        r = score(self.ink, self.gold, [[[["zh", [0, 6]]]]])
        self.assertEqual(r["lines"], dict(reference=2, predicted=1, exact=0, split=0, merged=0))
        self.assertEqual(r["unknown"], 5)
        self.assertEqual(r["confusion"]["math"]["unknown"], 2)

    def test_duplicate_ranges_rejected(self):
        with self.assertRaises(ValueError):
            expand({"lines": [{"line": 1, "segments": [["en", 0, 2], ["math", 2, 3]]}]}, 4)

    def test_local_report_excludes_pressure_and_does_not_replace_files(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local.html"
            report = score(self.ink, self.gold, [[]])
            write_html([[[[1.2345, 2.75, 998877, .1234567]]] * 7], report, path)
            html = path.read_text(encoding="utf-8")
            self.assertIn("[1.23,2.75]", html)
            self.assertNotIn("998877", html)
            self.assertNotIn("/*ROLE_DATA*/null", html)
            with self.assertRaises(FileExistsError):
                write_html(self.ink, report, path)

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_reference_line_diagnostic_preserves_order_and_ignored_marks(self):
        script = """<script>
        const InkEngine={read:(ink,mode,single)=>{
          if(!single || mode!=="mixed" || ink.some(s=>!Array.isArray(s[0])))throw Error();
          return [[{role:"math",ids:ink.map((_,i)=>i)}]];
        }};
        </script>"""
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.html"
            path.write_bytes(script.encode())
            result = reference_line_predictions(self.ink, self.gold, path)
            self.assertEqual(result["pages"], [[[("math", [0, 1, 2, 5, 6])], [("math", [3, 4])]]])
            with self.assertRaises(ValueError):
                reference_line_predictions(self.ink, {"pages": [{"lines": []}]}, path)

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
