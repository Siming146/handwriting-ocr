"""Optional comparison model only. The app does not require these weights."""
import argparse
from functools import lru_cache
import json
import re
from threading import Lock

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from math_assets import ROOT, download
from ocr import InputError, read_image

MODEL = ROOT / "models" / "unirec"
ONNX_URL = ("https://huggingface.co/DeltaGrey/unirec_0_1b_uint8_onnx/resolve/"
            "d049b313f4375c7db7eb8f3ecb039d3b72596aed/")
TOKEN_URL = ("https://huggingface.co/topdu/unirec_0_1b_onnx/resolve/"
             "e8f55f72013d544cbd6c27c576946ac63da247ed/")
FILES = {
    "unirec_encoder.onnx": "3794ac79456b6d57f0ca1d51dd64163e19ccb47bf57596f59c440ca285cb4fbb",
    "unirec_decoder.onnx": "723d12873ee2115da24df61e93a3add40e383d362a8334f89550b9d15f2236a6",
    "unirec_tokenizer_mapping.json": "769c66284765415c022ec213ea7b5e5266824aef5c5ea61d72b9ef087da525cc",
}
LOCK = Lock()


def install():
    for name, expected in FILES.items():
        base = ONNX_URL if name.endswith(".onnx") else TOKEN_URL
        download(base + name, MODEL / name, expected)


@lru_cache(maxsize=1)
def sessions():
    if not all((MODEL / name).is_file() for name in FILES):
        raise InputError("请先运行 probe_unirec.py 安装对照模型。")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.add_session_config_entry("session.inter_op.allow_spinning", "0")

    def load(name):
        return ort.InferenceSession(str(MODEL / f"unirec_{name}.onnx"), sess_options=opts,
                                    providers=["CPUExecutionProvider"])

    mapping = json.loads((MODEL / "unirec_tokenizer_mapping.json").read_bytes())
    return load("encoder"), load("decoder"), mapping["id_to_token"]


def prepare(image):
    """Trim the writing area and limit the encoder's patch count."""
    gray = image.convert("L")
    if gray.getextrema()[1] - gray.getextrema()[0] < 20:
        raise InputError("没有检测到清晰的笔迹。")
    border = np.asarray(gray)
    if np.median(np.concatenate([border[0], border[-1], border[:, 0], border[:, -1]])) < 128:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray)
    bounds = gray.point([255 if p < 180 else 0 for p in range(256)]).getbbox()
    if bounds is None:
        raise InputError("请先书写一行笔记。")
    cropped = gray.crop(bounds)
    margin = max(2, round(cropped.height * 0.1))
    line = ImageOps.expand(cropped, margin, fill=255)
    scale = min(960 / line.width, 384 / line.height, max(64 / line.height, 1))
    width, height = [max(64, round(z * scale / 64) * 64) for z in line.size]
    pixels = line.resize((width, height), Image.Resampling.BICUBIC).convert("RGB")
    return (np.asarray(pixels, dtype=np.float32).transpose(2, 0, 1)[None] / 127.5) - 1


def generate(pixels):
    enc, dec, vocab = sessions()
    _, keys, values = enc.run(None, {"pixel_values": pixels})
    feeds = {"cross_k": keys, "cross_v": values}
    for arg in dec.get_inputs():
        if arg.name.startswith("past_"):
            feeds[arg.name] = np.empty((1, arg.shape[1], 0, arg.shape[3]), np.float32)
    names = [out.name.replace("present_", "past_") for out in dec.get_outputs()[1:]]
    pieces = []
    token = 0
    for step in range(192):
        feeds["input_ids"] = np.array([[token]], dtype=np.int64)
        feeds["position_ids"] = np.array([[step + 2]], dtype=np.int64)
        logits, *updates = dec.run(None, feeds)
        token = int(logits[0, -1].argmax())
        if token == 2:
            return "".join(pieces)
        pieces.append(vocab[str(token)])
        feeds.update(zip(names, updates))
    raise InputError("这段笔迹过长或结果重复，请分行识别。")


def recognize_unirec(raw):
    with LOCK:
        value = generate(prepare(read_image(raw)))
    return re.sub(r"<\|(?:sn|ln|pn)\|>", " ", value.replace("Ġ", " ").replace("Ċ", "\n")).strip()


if __name__ == "__main__":
    from pathlib import Path
    parser = argparse.ArgumentParser(description="可选的 UniRec CPU 对照，首次下载约 191 MB")
    parser.add_argument("image", type=Path, nargs="?")
    args = parser.parse_args()
    install()
    if args.image:
        print(recognize_unirec(args.image.read_bytes()))
