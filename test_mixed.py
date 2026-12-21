"""Regression tests for role boundaries, not only symbol identity."""
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from evaluate_mixed import roles_match, score
from math_assets import EXCERPT, MODEL
from mixed_ocr import Glyph, as_png, classify, recognize_mixed
from ocr import InputError, recognize
from probe_context import DEFAULT_FONT, note_example
from symbol_search import INDEX


def marked(text):
    chars = [Glyph(c, i, i > 0 and text[i-1].isspace()) for i, c in enumerate(text) if not c.isspace()]
    compact = "".join(c.text for c in chars)
    for a, b in reversed(classify(chars)):
        compact = compact[:a] + "$" + compact[a:b] + "$" + compact[b:]
    return compact


class BoundaryTests(unittest.TestCase):
    def test_same_letter_different_roles(self):
        for text, expected in [
            ("Let a be a real number.", "Let$a$bearealnumber."),
            ("Take a number a.", "Takeanumber$a$."),
            ("设E可测，字母E排第五", "设$E$可测，字母E排第五"),
            ("共有三项，f(x)三0", "共有三项，$f(x)三0$"),
            ("若f(x)=0，则x∈E", "若$f(x)=0$，则$x∈E$"),
            ("If x is real then x > 0.", "If$x$isrealthen$x>0$."),
            ("若x=1.5，则x>0", "若$x=1.5$，则$x>0$"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(marked(text), expected)

    def test_prose_only(self):
        for line in ["I read a book.", "字母E是大写字母", "共有三项", "第一章实变函数", "ASK"]:
            self.assertNotIn("$", marked(line))

    def test_metric_keeps_role_position(self):
        target = "Let $a$ be a real number."
        self.assertFalse(score("Let a be $a$ real number.", target)["full"])
        self.assertTrue(score(r"Let $\mathrm{a}$ be a real number.", target)["full"])
        template = "设□可测，字母□"
        reference = "设$E$可测，字母E"
        self.assertTrue(roles_match("设$F$可测，字母F", template, reference))
        self.assertFalse(roles_match("设E可测，字母$E$", template, reference))
        self.assertFalse(roles_match("设$E$可测，字母", template, reference))

    def test_blank(self):
        with self.assertRaises(InputError):
            recognize_mixed(as_png(Image.new("L", (320, 64), 255)))


@unittest.skipUnless(EXCERPT.exists() and INDEX.exists() and DEFAULT_FONT.exists() and
                     (MODEL / "decoder.int8.onnx").exists(), "prepare local models and KaiTi first")
class MixedTests(unittest.TestCase):
    def test_demo_roles_and_decoder_reset(self):
        with patch("requests.sessions.Session.request", side_effect=AssertionError("network request")):
            for name, expected in [
                ("note-set", "设$E$可测，字母E排第五"),
                ("note-equality", r"共有三项，$f(x)\equiv0$"),
                ("note-article", "Let $a$ be a real number."),
                ("note-integral", r"$F=\int f dx$, ASK")
            ]:
                with self.subTest(name=name):
                    raw = note_example(name)
                    result = recognize_mixed(raw)
                    self.assertTrue(score(result["text"], expected)["full"], result["text"])
                    self.assertTrue(recognize(raw, "line")["text"])

    def test_isolated_bars_offer_math(self):
        page = Image.new("L", (220, 180), 255)
        for y in (50, 90, 130):
            ImageDraw.Draw(page).line((38, y, 170, y), fill=0, width=6)
        result = recognize_mixed(as_png(page))
        self.assertIn(r"$\equiv$", [result["text"], *result.get("alternatives", [])])
        self.assertTrue(result["warnings"])


if __name__ == "__main__":
    unittest.main()
