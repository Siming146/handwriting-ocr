"""Test whether automatic formula boxes include only the mathematical occurrence."""
import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageFont

from math_assets import ROOT, download
from math_samples import records
from probe_context import DEFAULT_FONT, LETTER_A, LETTER_E, OUTPUT, PAIRS, render

WEIGHTS = "mfd-v20240618.onnx"
URL = ("https://huggingface.co/breezedeus/pix2text-mfd/resolve/"
       "fc3797af79391c32ed0d56f8b5f437b5a49271be/" + WEIGHTS)
SHA256 = "51a8854743b17ae654729af8db82a630c1ccfa06debf4856c8b28055f87d02c1"
THRESHOLDS = (0.25, 0.5, 0.75)


def load_model():
    data = download(URL, ROOT / "models" / "pix2text" / WEIGHTS, SHA256)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    return ort.InferenceSession(data, sess_options=options, providers=["CPUExecutionProvider"])


def detect(session, raw):
    """Run the published MFD weights with our own native-resolution preprocessing and NMS."""
    with Image.open(BytesIO(raw)) as source:
        width, height = source.size
        if height != 120 or width % 32:
            raise ValueError("Expected a probe line of height 120 and width divisible by 32")
        page = Image.new("L", (width, 128), 114)
        page.paste(source, (0, 4))
    tensor = np.repeat(np.asarray(page)[None, None], 3, axis=1).astype(np.float32) / 255
    rows = session.run(None, {"images": tensor})[0][0].T
    # Both 'embedding' and 'isolated' indicate math. Coordinates refer to the unpadded line.
    scores = rows[:, 4:].max(axis=1)
    indices = np.flatnonzero(scores >= min(THRESHOLDS))
    if not indices.size:
        return []
    boxes = rows[indices, :4].copy()
    boxes[:, :2] -= boxes[:, 2:] / 2
    boxes[:, 1] -= 4
    kept = cv2.dnn.NMSBoxes(boxes.tolist(), scores[indices].tolist(), 0.0, 0.45)
    return [{"xywh": boxes[i].tolist(), "score": float(scores[indices[i]]),
             "type": ("embedding", "isolated")[rows[indices[i], 4:].argmax()]} for i in kept]


def hit(boxes, x, threshold):
    for item in boxes:
        left, top, width, height = item["xywh"]
        if (item["score"] >= threshold and left <= x <= left + width
                and top <= 60 <= top + height):
            return True
    return False


def summarize(rows, threshold):
    counts = {"only_math": 0, "both": 0, "neither": 0, "only_prose": 0}
    for row in rows:
        math, prose = (hit(row["boxes"], row[key], threshold) for key in ("math_x", "prose_x"))
        result = ("both" if prose else "only_math") if math else ("only_prose" if prose else "neither")
        counts[result] += 1
    return counts


def metrics_for(rows):
    return {
        group: {t: summarize([r for r in rows if r["group"] == group], t) for t in THRESHOLDS}
        for group in ("pair", "sentence", "matched")
    }


def cases(key, font):
    math, prose, _ = PAIRS[key]
    gap = 540 if key == LETTER_A else 440
    yield "pair", math + "，", prose, gap, True
    yield "pair", prose + "，", math, gap, False
    if key == LETTER_E:
        # Both frames have two Chinese characters to the left and four to the right.
        math, prose = "集合□是可测的", "字母□排在第五"
        yield "matched", math + "，", prose, 520, True
        yield "matched", prose + "，", math, 520, False
    if key == LETTER_A:
        # The same target occurs twice in one English sentence, as a variable and an article.
        for before, between, after, math_first in [
            ("Let", "be", "real number.", True), ("Take", "number", ".", False)
        ]:
            gap = 76 + round(font.getlength(between))
            yield "sentence", before + "□" + between, "□" + after, gap, math_first


def run(session, font_file):
    font = ImageFont.truetype(str(font_file), 54)
    symbols = {k: s for k, _, s in records("symbols") if k in PAIRS}
    rows = []
    for key in PAIRS:
        expected = render(symbols[key], "□", font)[1]
        for group, first, second, gap, math_first in cases(key, font):
            raw, digest = render(symbols[key], first, font, second, gap)
            if digest != expected:
                raise ValueError("Target pixels changed")
            boxes = detect(session, raw)  # No locations, roles or reference strings go into MFD.
            rows.append({"id": key, "group": group, "frame": first + second, "boxes": boxes,
                         "center_sha256": digest, "math_x": 400 if math_first else 400 + gap,
                         "prose_x": 400 + gap if math_first else 400})
    return {"model": WEIGHTS, "sha256": SHA256, "font": font_file.name,
            "face_sha256": hashlib.sha256(font_file.read_bytes()).hexdigest(),
            "metrics": metrics_for(rows), "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只给整行图片，检验公式检测框能否区分相同笔迹的两种用途")
    parser.add_argument("--fonts", nargs="+", type=Path, default=[DEFAULT_FONT])
    args = parser.parse_args()
    OUTPUT.mkdir(exist_ok=True)
    model = load_model()
    all_rows = []
    for font_file in args.fonts:
        result = run(model, font_file)
        (OUTPUT / f"regions-{font_file.stem}.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        all_rows.extend(result["rows"])
    print(json.dumps(metrics_for(all_rows), indent=2))
