"""Local handwriting OCR. The recognition model can be changed independently of detection."""
import argparse
import json
import sys
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import perf_counter

from PIL import Image, ImageOps
from rapidocr import ModelType, RapidOCR

MAX_BYTES = 15 * 1024 * 1024
MODES = ("page", "line")
SIZES = {"small": ModelType.SMALL, "medium": ModelType.MEDIUM}
# RapidOCR changes its detection/classification flags on every call.
_engine_lock = Lock()


class InputError(ValueError):
    pass


def read_image(raw: bytes) -> Image.Image:
    if not 0 < len(raw) <= MAX_BYTES:
        raise InputError("图片为空或超过 15 MB。")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as src:
            w, h = src.size
            if min(w, h) < 8 or max(w, h) > 64 * min(w, h) or w * h > 25_000_000:
                raise InputError("请使用 2500 万像素以内的清晰图片，过长的图片请分段识别。")
            if getattr(src, "is_animated", False):
                raise InputError("请选择静态图片。")
            img = ImageOps.exif_transpose(src)
            if "A" in img.getbands() or "transparency" in img.info:
                rgba = img.convert("RGBA")
                canvas = Image.new("RGB", img.size, "white")
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                return canvas
            return img.convert("RGB")
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise InputError("无法打开图片，请选择有效的 JPG、PNG 或 WebP。") from exc


@lru_cache(maxsize=2)
def _engine(size: str) -> RapidOCR:
    return RapidOCR(params={
        "Global.log_level": "error",
        "Global.text_score": 0.0,  # keep uncertain text for human review
        "Det.model_type": ModelType.SMALL,
        "Det.limit_type": "max",
        "Det.limit_side_len": 1600,
        "Rec.model_type": SIZES[size],
        "EngineConfig.onnxruntime.intra_op_num_threads": 4,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    })


def line_with_positions(image):
    """Keep CTC time steps for the mixed-line decoder, sharing the small OCR session."""
    with _engine_lock:
        return _engine("small")(image.convert("RGB"), use_det=False, use_cls=False,
                                return_word_box=True, return_single_char_box=True)


def recognize(raw: bytes, mode="page", size="small") -> dict:
    if mode not in MODES or size not in SIZES:
        raise InputError("识别模式或模型名称有误。")
    with _engine_lock:
        start = perf_counter()
        image = read_image(raw)
        page = mode == "page"
        out = _engine(size)(image, use_det=page, use_cls=page, return_word_box=False,
                            return_single_char_box=False)
        boxes = getattr(out, "boxes", None)
        lines = []
        for i, text in enumerate(getattr(out, "txts", None) or ()):
            if text.strip():
                lines.append({
                    "text": text,
                    "score": round(float(out.scores[i]), 5),
                    "box": boxes[i].round().astype(int).tolist() if boxes is not None else None,
                })
        return {
            "mode": mode, "recognizer": f"PP-OCRv6_{size}",
            "width": image.width, "height": image.height,
            "lines": lines, "text": "\n".join(row["text"] for row in lines),
            "elapsed_ms": round((perf_counter() - start) * 1000, 1),
        }


def recognize_file(path: Path, mode: str, size: str) -> dict:
    with path.open("rb") as f:
        return recognize(f.read(MAX_BYTES + 1), mode, size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="识别本地手写图片")
    parser.add_argument("image", type=Path)
    parser.add_argument("--mode", choices=MODES, default="page")
    parser.add_argument("--size", choices=SIZES, default="small")
    parser.add_argument("--json", action="store_true", help="输出行框、原文、耗时和模型分数")
    args = parser.parse_args()
    try:
        result = recognize_file(args.image, args.mode, args.size)
    except (InputError, OSError) as exc:
        parser.error(str(exc))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False) if args.json else result["text"])
