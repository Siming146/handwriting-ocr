import json
import tempfile
import unittest
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from PIL import Image

from app import Handler, ThreadingHTTPServer
from evaluate import edit_distance, evaluate, normalized
from ocr import InputError, read_image, recognize
from samples import sample


def blank():
    raw = BytesIO()
    Image.new("RGBA", (240, 96), (0, 0, 0, 0)).save(raw, format="PNG")
    return raw.getvalue()


class InputTests(unittest.TestCase):
    def test_transparency(self):
        self.assertEqual(read_image(blank()).getpixel((0, 0)), (255, 255, 255))

    def test_reject_invalid_inputs(self):
        with self.assertRaises(InputError):
            recognize(b"bad bytes")
        with self.assertRaises(InputError):
            recognize(blank(), mode="other")
        with self.assertRaises(InputError):
            recognize(blank(), size="invalid")

    def test_empty_page(self):
        result = recognize(blank())
        self.assertEqual(result["lines"], [])
        self.assertEqual(result["text"], "")

    def test_optional_real_page(self):
        page = sample()
        if not page:
            self.skipTest("run samples.py to enable this test")
        result = recognize(page)
        self.assertGreater(len(result["lines"]), 10)
        self.assertIn("炼句", result["text"])
        for row in result["lines"]:
            self.assertEqual(len(row["box"]), 4)
            for x, y in row["box"]:
                self.assertTrue(0 <= x <= result["width"] and 0 <= y <= result["height"])

    def test_optional_line(self):
        raw = sample(4)
        if not raw:
            self.skipTest("run samples.py to enable this test")
        result = recognize(raw, "line")
        self.assertEqual(len(result["lines"]), 1)
        self.assertIsNone(result["lines"][0]["box"])
        self.assertIn("马克思", result["text"])


class MetricTests(unittest.TestCase):
    def test_whitespace_and_punctuation(self):
        self.assertEqual(normalized(" 春  风\n。"), "春风。")
        self.assertEqual(edit_distance("春风。", "春风."), 1)
        self.assertEqual(edit_distance("春风", "春日风"), 1)
        self.assertEqual(edit_distance("春风", ""), 2)
        self.assertEqual(edit_distance("", "春风"), 2)

    def test_character_weighting(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "truth.tsv"
            file.write_text("a.jpg\t春\nb.jpg\t春风来\n", encoding="utf-8-sig")
            with patch("evaluate.recognize_file", side_effect=[
                {"text": "", "elapsed_ms": 16}, {"text": "春风来", "elapsed_ms": 13}
            ]):
                summary = evaluate(file, "line", "small")
            self.assertEqual(summary["cer"], 0.25)
            self.assertEqual(summary["exact_match"], 0.5)
            self.assertEqual(summary["subsequent_median_ms"], 13)


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, method, path, headers=None, body=None):
        conn = HTTPConnection(*self.server.server_address, timeout=12)
        try:
            conn.request(method, path, headers=headers or {}, body=body)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_page_endpoint(self):
        status, data = self.request("POST", "/ocr", {"Content-Type": "image/png"}, blank())
        self.assertEqual(status, 200)
        self.assertEqual(data["lines"], [])

    def test_mixed_inputs(self):
        self.assertEqual(self.request("GET", "/health")[1]["primary"], "ink")
        self.assertEqual(self.request("GET", "/ink/note-unknown")[0], 404)
        for raw in [blank(), b"invalid image"]:
            status, data = self.request("POST", "/mixed", {"Content-Type": "image/png"}, raw)
            self.assertEqual(status, 400)
            self.assertIn("error", data)

    def test_local_review_requires_valid_ink(self):
        self.assertEqual(self.request("POST", "/review-ink", body=b"[]")[0], 415)
        headers = {"Content-Type": "application/json"}
        for bad in (b"not json", b"[]", b"[[[1]]]", b"[[[NaN, 0]]]", b"[[[0, true]]]"):
            self.assertEqual(self.request("POST", "/review-ink", headers, bad)[0], 400)
        with patch("review_ink.read_positions", return_value=("这是中文", [])):
            code, out = self.request("POST", "/review-ink", headers, b"[[[1,2],[5,6]]]")
        self.assertEqual((code, out), (200, {"text": "这是中文", "formula": ""}))

    def test_math_blank_and_bad_mode(self):
        headers = {"Content-Type": "image/png"}
        for mode in ("symbol", "formula", "unknown"):
            status, data = self.request("POST", f"/math?mode={mode}", headers, blank())
            self.assertEqual(status, 400)
            self.assertIn("error", data)
        self.assertEqual(self.request("GET", "/ink/../README.md")[0], 404)
        self.assertEqual(self.request("GET", "/katex/../README.md")[0], 404)

    def test_local_assets_only(self):
        self.assertEqual(self.request("GET", "/.git/config")[0], 404)
        self.assertEqual(self.request("GET", "/data/other.jpg")[0], 404)
        self.assertEqual(self.request("GET", "/", {"Host": "example.com"})[0], 403)
        self.assertEqual(self.request("POST", "/ocr", {"Origin": "https://example.com"})[0], 403)
        self.assertEqual(self.request("POST", "/ocr", body=b"file")[0], 415)
        self.assertEqual(self.request("POST", "/ocr", {"Content-Type": "image/png"}, b"x")[0], 400)


if __name__ == "__main__":
    unittest.main()
