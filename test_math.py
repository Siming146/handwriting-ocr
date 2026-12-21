"""Contract tests for math OCR and local research assets."""
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from evaluate_math import tokenize
from math_assets import EXCERPT, MODEL
from math_ocr import detokenize, prepare, recognize_math
from math_samples import example, records
from ocr import InputError
from symbol_search import INDEX, classifier, feature


class FormulaTests(unittest.TestCase):
    def test_control_word_separation(self):
        self.assertEqual(detokenize([r"\mu", "x", r"\in", r"\mathbb", "{", "R", "}"]),
                         r"\mu x\in\mathbb{R}")
        self.assertEqual(detokenize(["<0xCE>", "<0xBC>"]), "μ")

    def test_tokens_keep_scope(self):
        self.assertEqual(tokenize(r"\int_{E} f"), [r"\int", "_", "{", "E", "}", "f"])
        self.assertNotEqual(tokenize(r"\in"), tokenize(r"\epsilon"))

    def test_blank_input(self):
        for operation in (feature, prepare):
            with self.assertRaises(InputError):
                operation(Image.new("L", (320, 240), 255))
        with self.assertRaises(InputError):
            recognize_math(b"", "invalid")

    @unittest.skipUnless(EXCERPT.exists() and INDEX.exists(), "run math_assets.py")
    def test_symbol_holdout(self):
        with np.load(INDEX) as data:
            self.assertEqual(len(set(data["keys"])), 6323)
            self.assertEqual(int(data["held"].sum()), 1278)
            self.assertFalse(set(data["keys"]) & {k for k, _, _ in records("symbols")})
            self.assertEqual(len(set(data["y"][~data["held"]])), 229)
            classes, weights = classifier()
            self.assertEqual(weights.shape, (5045, 229))
            self.assertTrue(np.isfinite(weights).all())
            self.assertEqual(set(classes), set(data["y"][~data["held"]]))

    @unittest.skipUnless(EXCERPT.exists() and INDEX.exists(), "run math_assets.py")
    def test_symbol_has_candidates(self):
        out = recognize_math(example("element"), "symbol")
        self.assertEqual(out["latex"], r"\in")
        self.assertIn(r"\epsilon", out["alternatives"])
        self.assertEqual(len(set([out["latex"], *out["alternatives"]])), 3)

    @unittest.skipUnless(EXCERPT.exists() and (MODEL / "decoder.int8.onnx").exists(),
                         "run math_assets.py")
    def test_measure_offline(self):
        with patch("requests.sessions.Session.request", side_effect=AssertionError("network request")):
            out = recognize_math(example("measure"))
        self.assertEqual(out["latex"], r"\int_{E}f(x)\mu(dx)")
        self.assertEqual(out["alternatives"], [])


if __name__ == "__main__":
    unittest.main()
