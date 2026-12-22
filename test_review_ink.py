"""Position and fall-back tests on synthetic text and ink, without model downloads."""
import json
import unittest
from unittest.mock import patch

from mixed_ocr import Glyph
from ocr import InputError
from review_ink import _aligned, mixed_candidate, review


def sample(text):
    chars = [Glyph(c, 12 + i*12) for i, c in enumerate(text) if not c.isspace()]
    strokes = [[[i*6, 1], [i*6, 3]] for i,c in enumerate(text) if not c.isspace()]
    return strokes, chars


class MixedInkTests(unittest.TestCase):
    def test_word_spacing_role_and_delayed_strokes(self):
        text = "设 Let a be a real number, if x=1 then 成立"
        strokes, chars = sample(text)
        strokes.append(strokes[3])
        with patch("review_ink._formula", return_value="x=1") as decode:
            mixed, glyphs = _aligned(strokes, text, chars, 0, 2)
        self.assertEqual(mixed, text.replace("x=1", "$x=1$"))
        self.assertEqual([g["value"] for g in glyphs],
                         ["设", "Let", "a", "be", "a", "real", "number", ",", "if", "x=1", "then", "成", "立"])
        self.assertEqual([g["value"] for g in glyphs if g.get("role") == "math"], ["x=1"])
        self.assertEqual("".join((" " if g["space"] else "") + g["value"] for g in glyphs), text)
        self.assertEqual(glyphs[1]["ids"], [1, 2, 3, len(strokes)-1])
        self.assertEqual(sorted(i for g in glyphs for i in g["ids"]), list(range(len(strokes))))
        decode.assert_called_once_with([strokes[i] for i in glyphs[9]["ids"]])

    def test_unconfirmed_math_keeps_glyphs_without_role(self):
        text = "若 x∈E 则成立"
        strokes, chars = sample(text)
        with patch("review_ink._formula", return_value=r"\int E"):
            _, glyphs = _aligned(strokes, text, chars, 0, 2)
        self.assertFalse(any("role" in g for g in glyphs))
        self.assertEqual("".join(g["value"] for g in glyphs), "".join(text.split()))
        self.assertEqual(_aligned(strokes, text, [], 0, 2), ("", []))

    def test_review_returns_words_without_formula_for_an_english_sentence(self):
        text = "Let a be a real number."
        strokes, chars = sample(text)
        with patch("review_ink._render", return_value=(b"", 0, 2)), \
                patch("review_ink.read_image"), \
                patch("review_ink.read_positions", return_value=(text, chars)), \
                patch("review_ink._formula") as decode:
            out = review(json.dumps(strokes))
        decode.assert_not_called()
        self.assertEqual(out["text"], text)
        self.assertEqual([g["value"] for g in out["glyphs"]], ["Let", "a", "be", "a", "real", "number", "."])

    def test_multiple_equations_and_original_spacing(self):
        plain = "任取 x∈X，若 y=2，则成立"
        strokes, chars = sample(plain)
        # A late-added stroke should stay in the first region.
        strokes.append([[18, 0], [18, 3]])
        with patch("review_ink._formula", side_effect=[r"x\in X", "y=2"]) as decode:
            result = mixed_candidate(strokes, plain, chars, 0, 2)
        self.assertEqual(result, r"任取 $x\in X$，若 $y=2$，则成立")
        self.assertEqual(decode.call_args_list[0].args[0], strokes[2:5] + strokes[-1:])
        self.assertEqual(decode.call_args_list[1].args[0], strokes[7:10])

    def test_read_full_formula_with_internal_punctuation(self):
        plain = "由此可得，a=1，b=2。"
        strokes, chars = sample(plain)
        with patch("review_ink._formula", return_value="a=1,b=2") as decode:
            result = mixed_candidate(strokes, plain, chars, 0, 2)
        self.assertEqual(result, "由此可得，$a=1,b=2$。")
        decode.assert_called_once_with(strokes[5:-1])

    def test_no_guess_for_prose_or_unstable_boxes(self):
        with patch("review_ink._formula") as decode:
            for plain in ("证明第一题", "由Schwarz不等式", "字母E是大写字母", "令x=1，"*7):
                strokes, chars = sample(plain)
                self.assertEqual(mixed_candidate(strokes, plain, chars, 0, 2), "")
            plain = "设x=1"
            strokes, chars = sample(plain)
            for bad in ([], chars[1:], list(reversed(chars))):
                self.assertEqual(mixed_candidate(strokes, plain, bad, 0, 2), "")
            decode.assert_not_called()

    def test_reject_changed_variable_or_lost_relation(self):
        for text, bad in [("设{an}有界", r"\{b_n\}"), ("此时x=1", "x1"), ("若x=1", "y=1")]:
            strokes, chars = sample(text)
            with patch("review_ink._formula", return_value=bad):
                self.assertEqual(mixed_candidate(strokes, text, chars, 0, 2), "")

    def test_keep_plain_when_formula_fails(self):
        text = "证明如下x=1"
        strokes, chars = sample(text)
        with patch("review_ink.read_positions", return_value=(text, chars)), \
                patch("review_ink.recognize_math", side_effect=InputError("no formula")) as decode:
            out = review(json.dumps(strokes))
        decode.assert_called_once()
        self.assertEqual(out, {"text": text, "formula": ""})


if __name__ == "__main__":
    unittest.main()
