"""Checks on the inputs and scoring, independent of OCR model accuracy."""
import hashlib
import unittest
from io import BytesIO
from unittest.mock import Mock

import numpy as np
from PIL import Image, ImageFont

from math_assets import EXCERPT
from math_samples import records
from probe_context import BOX, DEFAULT_FONT, PAIRS, render
from probe_regions import cases, detect, hit, summarize


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.ink = [[(0, 0), (50, 0)], [(0, 30), (50, 30)]]
        self.font = ImageFont.load_default(size=32)

    def test_identical_pixels_in_final_png(self):
        _, ref = render(self.ink, "□", self.font)
        raw, digest = render(self.ink, "Let □", self.font, "A□K", 240)
        self.assertEqual(digest, ref)
        with Image.open(BytesIO(raw)) as page:
            for x in (0, 240):
                a, b, c, d = BOX
                pixels = page.crop((a+x, b, c+x, d)).tobytes()
                self.assertIn(0, pixels)
                self.assertEqual(hashlib.sha256(pixels).hexdigest(), ref)

    def test_context_collisions_and_clipping(self):
        with self.assertRaisesRegex(ValueError, "overlap"):
            render(self.ink, "□ words", self.font, "words □", 90)
        with self.assertRaisesRegex(ValueError, "clipped"):
            render(self.ink, "text " * 100 + "□", self.font)

    def test_detector_input_and_unpadding(self):
        raw, _ = render(self.ink, "□", self.font, "□")
        session = Mock()
        predictions = np.array([[400, 64, 40, 50, .93, .01], [401, 64, 40, 50, .84, .02],
                                [840, 64, 40, 50, .04, .35]], dtype=np.float32)
        session.run.return_value = [predictions.T[None]]
        boxes = detect(session, raw)
        feeds = session.run.call_args.args[1]
        self.assertEqual(list(feeds), ["images"])
        self.assertEqual(feeds["images"].shape, (1, 3, 128, 1600))
        self.assertEqual(len(boxes), 2)
        self.assertEqual(boxes[0]["xywh"], [380, 35, 40, 50])
        self.assertTrue(hit(boxes, 400, .5))
        self.assertFalse(hit(boxes, 840, .5))
        self.assertTrue(hit(boxes, 840, .25))

    def test_broad_box_never_counts_as_disambiguation(self):
        box = {"xywh": [360, 20, 520, 80], "score": .5}
        rows = [{"boxes": [box], "math_x": 840, "prose_x": 400}]
        self.assertEqual(summarize(rows, .5)["both"], 1)
        self.assertEqual(summarize(rows, .5)["only_math"], 0)
        self.assertEqual(summarize(rows, .75)["neither"], 1)

    @unittest.skipUnless(EXCERPT.exists() and DEFAULT_FONT.exists(), "requires MathWriting and KaiTi")
    def test_all_context_pairs_have_both_orders(self):
        font = ImageFont.truetype(str(DEFAULT_FONT), 54)
        samples = {k: s for k, _, s in records("symbols") if k in PAIRS}
        for key in PAIRS:
            _, ref = render(samples[key], "□", font)
            orders = {}
            for group, a, b, gap, first in cases(key, font):
                _, digest = render(samples[key], a, font, b, gap)
                self.assertEqual(digest, ref)
                orders.setdefault(group, []).append(first)
            for entry in orders.values():
                self.assertCountEqual(entry, [True, False])


if __name__ == "__main__":
    unittest.main()
