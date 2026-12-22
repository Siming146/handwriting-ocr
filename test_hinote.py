"""Check page/point fidelity, reject unsupported layouts and compare browser and Python."""
import base64
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
import subprocess
import unittest
from unittest.mock import patch
import zipfile

from hinote import parse_hinote
from ocr import InputError

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / ".cache/hinote-study/tests/data/hinote-test-file.zip"
SAMPLE_HASH = "e2b97eaac902997c0f3294abcbdd74190f62fb3c96760ff4ca5e85309c9e459e"
NODE = shutil.which("node")


def pencil(version=0x10002, shape=False):
    samples = [(40, 50, 0, 0.25, 4), (60, 70, 16, 0.5, 6), (80, 100, 32, 0.75, 5)]
    records = []
    for points in [samples, [(81, 99, 0, 0.125, 4)]]:
        header = bytearray(180 if version == 0x10000 else 184)
        struct.pack_into(">IIII", header, 0, 48, 0, version, len(header) - 48 + 36 * len(points))
        struct.pack_into(">II", header, 168, len(points), 36)
        for x, y, t, p, state in points:
            fmt = ">4xffIf12xI" if version == 0x10000 else ">ffIf12xI4x"
            header.extend(struct.pack(fmt, x, y, t, p, 4 if shape else state))
        records.append(header)
    file = bytearray(136)
    file[:12] = b"PENCILENGINE"
    struct.pack_into(">I", file, 16, min(version, 0x10001))
    struct.pack_into(">I", file, 112, len(records))
    struct.pack_into(">I", file, 128, 1000)
    footer = struct.pack(">4I24x", 40, 3, 0x10000, 4) + b"data"
    return bytes(file) + b"".join(records) + footer


def extended_pencil(middle=False):
    """An extended 1.2 record, including a clipped stroke and type-4 trailer."""
    raw = bytearray(pencil()[:136])
    for clipped in [False, True]:
        header = bytearray(204)
        n = 3
        struct.pack_into(">IIII", header, 0, 48, 0, 0x10002, 156+36*n)
        struct.pack_into(">IIII", header, 32, 84, 52, 136, 20+36*n)
        struct.pack_into(">II", header, 188, n, 36)
        raw.extend(header)
        both_ends = clipped and middle
        for i, state in enumerate([6 if clipped else 4, 6, 6 if both_ends else 5]):
            raw.extend(struct.pack(">ffIf12xIf", 9+i, 10-i, 0 if both_ends else 10*i,
                                   .5, state, i+(7 if clipped else 0)))
    struct.pack_into(">I", raw, 116, len(raw)-124)
    raw.extend(struct.pack(">4I24x4I16x", 40, 3, 0x10000, 0, 32, 4, 0x10000, 0))
    struct.pack_into(">I", raw, 88, len(raw)-124)
    return bytes(raw)


def malformed_extended():
    raw = extended_pencil()
    yield raw[:-1]
    for pos in [88, 116, 136+12, 136+36, 136+44, 136+192, 136+312+204+32, len(raw)-28]:
        bad = bytearray(raw)
        struct.pack_into(">I", bad, pos, 0)
        yield bytes(bad)
    # A middle fragment cannot have a gap, duplicate, fractional or zero
    # source index, a time span, a foreign state or an invalid pressure.
    points = 136 + 312 + 204
    for offset, kind, value in [(32, ">f", 0), (36+32, ">f", 7), (36+32, ">f", 8.5),
                                (72+32, ">f", 10), (72+8, ">I", 1), (36+28, ">I", 5),
                                (72+28, ">I", 4), (12, ">f", -1), (0, ">f", float("inf"))]:
        bad = bytearray(extended_pencil(middle=True))
        struct.pack_into(kind, bad, points+offset, value)
        yield bytes(bad)


def note(numbers=(3, 1), method=zipfile.ZIP_DEFLATED, empty=False, extra=""):
    out = BytesIO()
    with zipfile.ZipFile(out, "w", method) as z:
        z.writestr("files/thumbnail.jpg", b"irrelevant")
        for i, number in enumerate(numbers):
            entries = [{"filePath": "/tablet/thumbnail.jpg"}, {"filePath": "old.bin", "isDelete": 1}]
            if not empty:
                entries.append({"filePath": f"/tablet/files/hwFile/{i}.bin"})
                z.writestr(f"files/{i}.bin", pencil(shape=not i))
            meta = {"pageNumber": number, "attachment": entries, "other": extra}
            desc = json.dumps({"customNotePageContent": meta}).encode()
            z.writestr(f"pages/{i}.jhinote", gzip.compress(desc))
    return out.getvalue()


class HiNoteTests(unittest.TestCase):
    def test_middle_fragment_preserves_points_and_zero_times(self):
        page, = parse_hinote(extended_pencil(middle=True))["pages"]
        self.assertEqual(page["strokes"][1], [[9, 10, 0, .5], [10, 9, 0, .5], [11, 8, 0, .5]])
        self.assertEqual(page["shape_indices"], [])

    def test_extended_and_clipped(self):
        page, = parse_hinote(extended_pencil())["pages"]
        self.assertEqual(page["strokes"], [[[9, 10, 0, .5], [10, 9, 10, .5], [11, 8, 20, .5]]]*2)
        for damaged in malformed_extended():
            with self.assertRaises(InputError):
                parse_hinote(damaged)

    def test_all_layouts_preserve_strokes_and_per_stroke_time(self):
        for layout in (0x10000, 0x10001, 0x10002):
            with self.subTest(layout=layout):
                page, = parse_hinote(pencil(layout))["pages"]
                self.assertEqual(page["canvas_width"], 1000)
                self.assertEqual(page["strokes"], [
                    [[40, 50, 0, .25], [60, 70, 16, .5], [80, 100, 32, .75]],
                    [[81, 99, 0, .125]]])
                self.assertEqual(page["shape_indices"], [])

    def test_metadata_order_without_pdf_or_preview_reads(self):
        original = zipfile.ZipFile.open

        def checked(archive, entry, *args, **kwargs):
            self.assertTrue(entry.filename.endswith((".jhinote", ".bin")))
            return original(archive, entry, *args, **kwargs)

        raw = note()
        with patch.object(zipfile.ZipFile, "open", checked):
            first, second = parse_hinote(raw)["pages"]
        self.assertEqual((first["number"], second["number"]), (1, 3))
        self.assertEqual(first["shape_indices"], [])
        self.assertEqual(second["shape_indices"], [0])
        self.assertEqual(first["strokes"], second["strokes"])

    def test_invalid_points_or_structure(self):
        start = 136 + 184
        for pos, fmt, value in [(16, ">I", 0x10004), (144, ">I", 0x10004),
                                (112, ">I", 15001), (136 + 168, ">I", 250001),
                                (start, ">f", float("nan")), (start + 4, ">f", 1e12),
                                (start + 12, ">f", -1), (start + 28, ">I", 6),
                                (start + 80, ">I", 1)]:
            with self.subTest(pos=pos):
                data = bytearray(pencil())
                struct.pack_into(fmt, data, pos, value)
                with self.assertRaises(InputError):
                    parse_hinote(bytes(data))

    def test_invalid_archives_and_bounded_inner_gzip(self):
        for raw in [b"", b"not ink", pencil()[:-1], note()[:50], note(empty=True),
                    note((1, 1)), note(extra="x" * (1024 * 1024))]:
            with self.assertRaises(InputError):
                parse_hinote(raw)

    @unittest.skipUnless(SAMPLE.is_file(), "optional public hinote_1.0.5 fixture")
    def test_real_tablet_export(self):
        data = SAMPLE.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), SAMPLE_HASH)
        a, b = parse_hinote(data)["pages"]
        self.assertEqual([len(p["strokes"]) for p in (a, b)], [17, 1])
        self.assertEqual([sum(map(len, p["strokes"])) for p in (a, b)], [973, 193])
        self.assertEqual(a["shape_indices"], [14])
        self.assertEqual(b["strokes"][0][-1][2], 3195)

    @unittest.skipUnless(NODE, "optional Node with native deflate-raw streams")
    def test_browser_agrees_point_for_point(self):
        fixtures = [pencil(v) for v in (0x10000, 0x10001, 0x10002)]
        fixtures.extend([note(), note(method=zipfile.ZIP_STORED), extended_pencil(),
                         extended_pencil(middle=True)])
        if SAMPLE.is_file():
            fixtures.append(SAMPLE.read_bytes())
        expected = [parse_hinote(f) for f in fixtures]
        invalid = [note(empty=True), note((2, 2)), note(extra="a" * (1024 * 1024)), pencil()[:-4]]
        invalid.extend(malformed_extended())
        payload = [base64.b64encode(f).decode() for f in fixtures + invalid]
        script = (ROOT / "web/read-note.js").read_text(encoding="utf-8") + """
        try { new DecompressionStream('deflate-raw'); } catch { process.exit(77); }
        (async () => {
          const results = [];
          for (const item of JSON.parse(require('node:fs').readFileSync(0, 'utf-8'))) {
            const bytes = Uint8Array.from(Buffer.from(item,'base64'));
            try { results.push(await readHiNote(bytes.buffer)); }
            catch (err) { results.push(null); }
          }
          process.stdout.write(JSON.stringify(results));
        })();
        """
        run = subprocess.run([NODE, "-e", script], input=json.dumps(payload).encode(),
                             capture_output=True, timeout=25)
        if run.returncode == 77:
            self.skipTest("Node lacks deflate-raw")
        self.assertEqual(run.returncode, 0, run.stderr[:500])
        for got, wanted in zip(json.loads(run.stdout), expected + [None]*len(invalid), strict=True):
            self.assertEqual(got, wanted)


if __name__ == "__main__":
    unittest.main()
