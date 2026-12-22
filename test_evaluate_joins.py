"""Synthetic checks for adjacency, edge indexing and the points-only JS interface."""
import copy
from pathlib import Path
import shutil
import tempfile
import unittest

from evaluate_joins import make_row, plan, predictions, prepare, score


class JoinTests(unittest.TestCase):
    def setUp(self):
        self.ink = [[[0, 0], [1, 0], [4, 0]], [[6, 0], [6, 2]], [[9, 0], [9, 4]]]
        self.tags = {0: "zh", 1: "math", 2: "en"}
        self.row = make_row(self.ink, range(3), self.tags)

    def test_deterministic_join_and_original_source_map(self):
        original = copy.deepcopy(self.ink)
        row = make_row(self.ink, [2, 1, 0], self.tags)
        self.assertEqual(plan([row]), plan([self.row]))
        self.assertEqual(self.ink, original)
        self.assertEqual(row.pair, (0, 1))
        self.assertEqual([s.merged_id for s in row.sources], [0, 0, 1])
        self.assertEqual(row.ink[0][:3], self.ink[0])
        offset = row.sources[1].offset
        self.assertEqual(row.ink[0][offset:], self.ink[1])
        self.assertEqual(row.ink[1], self.ink[2])
        self.assertGreater(offset, 3)
        self.assertTrue(all(4 < x < 6 and y == 0 for x, y in row.ink[0][3:offset]))

    def test_non_adjacent_distant_ignored_or_point_not_eligible(self):
        self.assertIsNone(make_row(self.ink, [0, 2], self.tags).pair)
        self.assertIsNone(make_row(self.ink, [0, 1], {0: "zh", 1: "ignore"}).pair)
        self.assertIsNone(make_row(self.ink, [0, 1], {0: "zh", 1: "zh"}).pair)
        self.assertIsNone(make_row([self.ink[0], [[11, 0], [14, 0]]], [0, 1], self.tags).pair)
        self.assertIsNone(make_row([self.ink[0], [[4, 0]]], [0, 1], self.tags).pair)
        ref = {"pages": [{"lines": [{"line": 1, "segments": [["zh", 0, 0], ["en", 2, 2]]},
                                   {"line": 2, "segments": [["math", 1, 1]]}]}]}
        rows = prepare([self.ink], ref)
        self.assertEqual([r.pair for r in rows], [None, None])

    def test_shared_endpoints_bridge_and_majorities(self):
        k = self.row.sources[1].offset
        parts = [[0, 0, 1, "math"], [0, 1, 2, "zh"], [0, 2, k, "en"],
                 [0, k, k+1, "math"], [1, 0, 1, "en"]]
        result = score([self.row], [parts])
        self.assertEqual(result["both_majorities_correct"], 1)
        self.assertEqual(result["distinct_majorities"], 1)
        self.assertEqual(result["joined_sides_overcut"], 1)
        self.assertEqual(result["unjoined_false_cuts"], 0)
        self.assertEqual(result["arc_accuracy"], dict(first=.75, second=1, joined_sides=.833333,
                                                      joined_lines=.9, all_lines=.9))
        parts[2][-1] = "unknown"
        self.assertEqual(score([self.row], [parts]), result)
        with self.assertRaises(ValueError):
            score([self.row], [parts + [[0, 0, 2, "zh"]]])

    def test_no_join_point_ignore_tie_and_unknown(self):
        ink = [[[0, 0], [1, 0], [2, 0]], [[0, 2]], [[1, 1], [19, 8]]]
        row = make_row(ink, range(3), {0: "zh", 1: "math", 2: "ignore"})
        result = score([row], [[[0, 0, 1, "zh"], [0, 1, 2, "en"], [1, 0, 0, "math"]]])
        self.assertEqual(result["unjoined_false_cuts"], 1)
        self.assertEqual(result["arc_accuracy"]["all_lines"], .5)
        self.assertIsNone(result["arc_accuracy"]["joined_sides"])
        self.assertEqual(score([row], [[]])["arc_accuracy"]["all_lines"], 0.)
        tied = make_row([ink[0], [[3, 0], [3, 2]]], [0, 1], self.tags)
        k = tied.sources[1].offset
        result = score([tied], [[[0, 0, 1, "zh"], [0, 1, k+1, "math"]]])
        self.assertEqual(result["two_known_roles"], 1)
        self.assertEqual(result["both_majorities_correct"], 0)
        self.assertEqual(result["distinct_majorities"], 0)

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_modes_receive_identical_points_only(self):
        bundle = """<script>
          const InkEngine={read(strokes,mode,line) {
            if(!line||!Array.isArray(strokes)||strokes.length!==2||
              strokes.flat().some(p=>p.length!==2||!p.every(Number.isFinite)))throw Error();
            const end=strokes[0].length-1;
            if (strokes[0][0][0]!==0)throw Error();
            strokes[0][0][0]=99;
            if(mode==="classic")return [[{role:"zh",ids:[0,1]}]];
            if(mode!=="mixed")throw Error();
            return [[{ids:[0],parts:[[0,0,2,"zh"],[0,2,end,"math"]]},
                     {role:"en",ids:[1]}]];
          }};
        </script>"""
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "stub.html"
            file.write_text(bundle, encoding="utf-8")
            out = predictions([self.row], file)
        old = score([self.row], out["classic"])
        new = score([self.row], out["mixed"])
        self.assertEqual(old["both_majorities_correct"], 0)
        self.assertEqual(old["arc_accuracy"]["joined_sides"], .666667)
        self.assertEqual(new["both_majorities_correct"], 1)
        self.assertEqual(new["arc_accuracy"]["all_lines"], 1.)


if __name__ == "__main__":
    unittest.main()
