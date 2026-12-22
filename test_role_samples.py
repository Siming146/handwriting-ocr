"""Check metadata and geometry independently from any recognition model."""
import json
import unittest

from role_samples import TEMPLATES, examples


@unittest.skipUnless(TEMPLATES.is_file(), "first run build_tablet.py")
class TestRoleSamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = examples()

    def test_every_pen_down_has_one_role(self):
        self.assertEqual(self.rows, json.loads(json.dumps(self.rows, allow_nan=False)))
        self.assertEqual(set(self.rows[0]["labels"]), {"zh", "en", "math"})
        for row in self.rows:
            glyphs = row["glyphs"]
            self.assertEqual("".join(g["text"] for g in glyphs), row["reference"].replace(" ", ""))
            self.assertEqual([i for g in glyphs for i in g["ids"]], list(range(len(row["strokes"]))))
            self.assertEqual([g["role"] for g in glyphs for _ in g["ids"]], row["labels"])
            self.assertTrue(all(s and all(len(p) == 2 for p in s) for s in row["strokes"]))

    def test_changed_role_only_translates_the_letter(self):
        seen = {}
        for row in self.rows:
            for g in row["glyphs"]:
                if g["text"] not in ("a", "E", "x"):
                    continue
                strokes = [row["strokes"][i] for i in g["ids"]]
                left = min(x for line in strokes for x, _ in line)
                shape = [[(round(x-left, 3), y) for x, y in line] for line in strokes]
                entry = seen.setdefault((row["kind"], g["text"]), (shape, set()))
                self.assertEqual(shape, entry[0])
                entry[1].add(g["role"])
        for c in ("a", "E", "x"):
            self.assertEqual(seen["control", c][1], {"math", "en"})
        self.assertEqual(len(seen["control", "E"][0]), 4)
        self.assertEqual(len(seen["demo", "E"][0]), 2)

    def test_variants_and_fixed_controls(self):
        self.assertEqual([r["kind"] for r in self.rows], ["demo"]*3 + ["control"]*9)
        for demo, control in zip(self.rows[:3], self.rows[3:6], strict=True):
            self.assertEqual(demo["reference"], control["reference"])
            self.assertNotEqual(demo["strokes"], control["strokes"])


if __name__ == "__main__":
    unittest.main()
