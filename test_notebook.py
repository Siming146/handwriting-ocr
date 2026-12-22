"""Synthetic notebooks only. Never load any private notes in test discovery."""
import shutil
import tempfile
from pathlib import Path
import unittest

from evaluate_notebook import auto_text, predict, rows, score


class NotebookTests(unittest.TestCase):
    def test_alignment_by_page_and_stroke_set(self):
        page = dict(strokes=[[[0, 1]], [[2, 3]]], reviews={"1,0": {"choice": "甲乙"}})
        gold = rows([page, page], reference=True)
        self.assertEqual(len(gold), 2)
        first, second = gold.keys()
        self.assertEqual(first, (0, frozenset((0, 1))))
        guessed = {second: "甲甲乙", first: "乙甲"}
        result = score(gold, guessed)
        self.assertEqual(result["lines"]["aligned"], 2)
        self.assertEqual(result["han"]["lcs"], 3)
        self.assertEqual(result["han"]["extra"], 2)
        self.assertEqual(result["han"]["edits"], 3)

    def test_missed_and_split_lines(self):
        gold = {(0, (0, 1)): "甲", (0, (2,)): "∑∑", (0, (3,)): "乙"}
        guessed = {(0, (0,)): "甲", (0, (1,)): "丙", (0, (2,)): r"\sum 乙", (0, (3,)): "乙∑"}
        result = score(gold, guessed)
        self.assertEqual(result["lines"]["missing"], 1)
        self.assertEqual(result["lines"]["extra"], 2)
        self.assertEqual(result["han"]["lcs"], 1)
        self.assertEqual(result["non_han"]["extra_han"], 1)
        self.assertEqual(result["symbols"]["sum"], dict(reference=2, predicted=2, matched=1))

    def test_no_auto_choice(self):
        self.assertEqual(auto_text(dict(choice="乙", text="甲", formula="x")), "甲")
        self.assertEqual(auto_text(dict(choice="乙", text="x", formula="a")), "a")
        self.assertEqual(auto_text(dict(choice="乙", mixed="甲", text="x")), "甲")
        self.assertEqual(auto_text(dict(choice="乙")), "")

    def test_invalid_annotation(self):
        page = dict(strokes=[[[1, 2]]], reviews={"0,0": {"choice":"甲"}})
        with self.assertRaises(ValueError):
            rows([page], reference=True)

    @unittest.skipUnless(shutil.which("node"), "Requires Node.js")
    def test_bundle_output_and_mapping(self):
        # Force the output order to differ from stroke order. No metadata enters the model.
        html = """<script>
        function inkBatches(ink,ids,mode) {
          if(!Array.isArray(ink[0][0]) || mode!=="mixed") throw Error();
          return [{ids:ids.reverse(),oneLine:true}];
        }
        const InkEngine={read:ink=>ink.map((s,i)=>[{ids:[i],value:String(s[0][0])}])};
        </script>"""
        with tempfile.TemporaryDirectory() as folder:
            bundle = Path(folder)/"test.html"
            bundle.write_bytes(html.encode("utf-8"))
            result, stats = predict([[[[10, 3]], [[20, 4]]]], bundle)
            self.assertEqual(result[(0, frozenset({1}))], "20")
            self.assertEqual(result[(0, frozenset({0}))], "10")
            self.assertEqual(stats["bundle_bytes"], len(html))


if __name__ == "__main__":
    unittest.main()
