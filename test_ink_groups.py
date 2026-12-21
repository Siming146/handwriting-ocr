"""Stroke grouping regression tests. The CROHME evaluation lives in train_ink_groups.py."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

import ink_groups as ig

X_EQ_ONE = [
    [[0, 0], [20, 30]], [[0, 30], [20, 0]],
    [[40, 0], [70, 0]], [[40, 20], [70, 20]],
    [[90, 0], [90, 35]],
]
DELAYED = [[[0, 0], [0, 30]], [[40, 0], [40, 30]], [[0, -10]]]
BARS = [[[0, y], [40, y]] for y in (0, 20, 40)]
PLUS = [[[0, 0], [40, 0]], [[20, -20], [20, 20]]]
DEGENERATE = [[[1, 1], [1, 1]], [[2, 2]], [[3, 3]]]
CASES = [X_EQ_ONE, DELAYED, BARS, PLUS, DEGENERATE, [], [[[0, 0]]]]


class GroupTests(unittest.TestCase):
    def check_strokes(self):
        self.assertEqual(ig.group(X_EQ_ONE), [[0, 1], [2, 3], [4]])
        self.assertEqual(ig.group(DELAYED), [[0, 2], [1]])
        self.assertEqual(ig.group(BARS), [[0, 1, 2]])
        self.assertEqual(ig.group(PLUS), [[0, 1]])
        for strokes in CASES:
            groups = ig.group(strokes)
            self.assertEqual(sorted(i for g in groups for i in g), list(range(len(strokes))))
            moved = [[[x * 2 + 15, y * 2 - 30, t, .4] for t, (x, y) in enumerate(line)]
                     for line in strokes]
            self.assertEqual(ig.group(moved), groups)

    @unittest.skipUnless(ig.MODEL.is_file(), "train_ink_groups.py prepares the optional model")
    def test_model(self):
        self.check_strokes()

    def test_geometry(self):
        with patch.object(ig, "MODEL", Path(__file__).with_suffix(".absent")):
            self.assertIsNone(ig.export_groups())
            self.check_strokes()

    def test_bad_input(self):
        for strokes in [[[]], [[[1]]], [[[float("nan"), 0]]]]:
            with self.assertRaises(ValueError):
                ig.group(strokes)

    @unittest.skipUnless(shutil.which("node"), "Node is optional")
    def test_tablet_parity(self):
        script = (Path(__file__).parent / "web" / "ink-groups.js").read_text(encoding="utf8")
        script += """
const INK_DATA = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(INK_DATA.lines.map(groupInk)));
"""
        for path in (ig.MODEL, Path(__file__).with_suffix(".absent")):
            with patch.object(ig, "MODEL", path):
                payload = json.dumps({"groups": ig.export_groups(), "lines": CASES})
                actual = subprocess.check_output(["node", "-e", script], input=payload.encode())
                self.assertEqual(json.loads(actual), [ig.group(line) for line in CASES])


if __name__ == "__main__":
    unittest.main()
