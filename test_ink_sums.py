"""Geometry-only sum recognition, with no model files or private notes."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

SOURCE = Path(__file__).parent / "web" / "ink-sums.js"
CAP = [[0, 0], [72, 0], [65, 12]]
BODY = [[3, 14], [47, 51], [5, 100], [83, 92]]
SINGLE = [[74, 0], [0, 0], [57, 50], [2, 100], [80, 100]]
UPPER = [[[20, -15], [26, -47], [43, -22], [53, -39]]]
LOWER = [[[0, 125], [12, 145], [8, 167]], [[25, 135], [44, 135]],
         [[26, 148], [46, 146]], [[72, 120], [69, 160]]]


def detect(ink, ids=None):
    script = SOURCE.read_text(encoding="utf-8") + """
    const args = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
    process.stdout.write(JSON.stringify(findSums(args.strokes, args.ids)));
    """
    source = dict(strokes=ink, ids=ids if ids is not None else list(range(len(ink))))
    run = subprocess.run(["node", "-e", script], input=json.dumps(source), check=True,
                         capture_output=True, text=True, timeout=10)
    return json.loads(run.stdout)


@unittest.skipUnless(shutil.which("node"), "requires Node for the browser detector")
class InkSumsTests(unittest.TestCase):
    def test_two_strokes_arbitrary_page_coordinates_and_order(self):
        ink = [[[-90, -4], [-80, 80]], CAP, BODY, *LOWER, *UPPER, [[98, 2], [119, 90]]]
        wanted = [dict(symbol=[1, 2], upper=[7], lower=[3, 4, 5, 6])]
        self.assertEqual(detect(ink), wanted)
        moved = [[[x * .3 + 27, y * .3 - 885, 3 * t, .5] for t, (x, y) in enumerate(s)]
                 for s in ink]
        self.assertEqual(detect(moved, list(range(7, 0, -1))), wanted)
        self.assertEqual(detect(ink, [1, 2, 3]), [])

    def test_single_and_lower_only(self):
        self.assertEqual(detect([SINGLE, *LOWER]),
                         [dict(symbol=[0], upper=[], lower=[1, 2, 3, 4])])
        self.assertEqual(detect([*UPPER, SINGLE, LOWER[0]]),
                         [dict(symbol=[1], upper=[0], lower=[2])])

    def test_ambiguous_or_wrong_geometry(self):
        for item in ([SINGLE], [CAP, BODY], [SINGLE, LOWER[0]], [CAP, BODY, *UPPER],
                     [[[0, 0], [74, 0], [0, 100], [74, 100]], *LOWER, *UPPER],
                     [CAP, [[2, 15], [77, 56], [0, 100]], *LOWER, *UPPER],
                     [CAP, [[4, 20], [1, 100], [75, 100]], *LOWER, *UPPER],
                     [[], [[0, 0]], [[1, 1]]], []):
            with self.subTest(n=len(item)):
                self.assertEqual(detect(item), [])


if __name__ == "__main__":
    unittest.main()
