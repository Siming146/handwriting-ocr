"""Isolated trajectory checks, including the offline JS implementation."""
import shutil
import unittest
from unittest.mock import patch

import numpy as np

from evaluate_trajectory import node_results
from math_assets import SYMBOLS_FILE
from ocr import InputError
from trajectory import INDEX, feature, model, predict


BARS = [[[2, y], [20, y], [42, y]] for y in (5, 17, 29)]


class TrajectoryFeatures(unittest.TestCase):
    def test_scale_translation_and_extra_channels(self):
        moved = [[[3*x-15, 3*y+4, t, .6] for t, (x, y) in enumerate(s)] for s in BARS]
        np.testing.assert_allclose(feature(BARS), feature(moved), atol=1e-6)

    def test_direction_order_and_lifts_matter(self):
        reference = feature(BARS)
        self.assertFalse(np.allclose(reference, feature(BARS[::-1])))
        self.assertFalse(np.allclose(reference, feature([s[::-1] for s in BARS])))
        self.assertFalse(np.allclose(reference, feature([sum(BARS, [])])))

    def test_single_point_and_repeats(self):
        dot = feature([[[6, 4]]])
        self.assertTrue(np.isfinite(dot).all())
        np.testing.assert_allclose(dot, feature([[[6, 4], [6, 4]]]))
        np.testing.assert_allclose(feature(BARS), feature([[s[0], *s] for s in BARS]), atol=1e-6)

    def test_invalid(self):
        for ink in (None, [], [[]], [[[]]], [[[0]]], [[[float("nan"), 0]]], [[[1, 2]]]*129):
            with self.subTest(ink=ink), self.assertRaises(InputError):
                feature(ink)


@unittest.skipUnless(SYMBOLS_FILE.exists() and INDEX.exists(), "run math_assets.py")
class TrajectoryPrediction(unittest.TestCase):
    def test_contract_and_split(self):
        with patch("math_samples.ink_png", side_effect=AssertionError("rasterized input")):
            top = predict(BARS)
        self.assertEqual(top[0][0], r"\equiv")
        self.assertEqual(len(top), 5)
        self.assertEqual(len(set(k for k, _ in top)), 5)
        self.assertEqual(top, sorted(top, key=lambda entry: -entry[1]))
        self.assertTrue(all(np.isfinite(s) for _, s in predict([[[0, 0]]])))
        vectors, weights, classes = model()
        with np.load(INDEX, allow_pickle=False) as data:
            train = ~data["held"]
            self.assertEqual(len(vectors), train.sum())
            self.assertEqual(set(classes), set(data["y"][train]))
            self.assertEqual(weights.shape, (5045, 229))

    @unittest.skipUnless(shutil.which("node"), "Node required for the browser decoder")
    def test_node_export(self):
        inks = [BARS, [[[0, 0]]], [[[0, 0, 1, .4], [0, 0, 2, .5], [4, 5, 3, .5]]]]
        for ink, result in zip(inks, node_results(inks), strict=True):
            self.assertEqual(result["labels"][0], predict(ink)[0][0])
            self.assertEqual(len(set(result["labels"])), 5)


if __name__ == "__main__":
    unittest.main()
