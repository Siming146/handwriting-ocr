"""Optional smoke test on five lines and a page. No ground truth is assumed."""
import hashlib
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
PAGE_URL = ("https://help-static-aliyun-doc.aliyuncs.com/file-manage-files/zh-CN/"
            "20241223/brwyrd/通用手写体识别.png")
PAGE_DIGEST = "9819dc5b849a069977f7ddcec0c6547faaed89ce3f81bd8f79661f5627edf2b1"
BASE_URL = ("https://raw.githubusercontent.com/intel/handwritten-chinese-ocr-samples/"
            "59e799b1d199eee2b4cf1b3e22ee6bfcf0c529ea/images/")
DIGESTS = (
    "0dc1b730eabddfe89841aaada2c6caf2b4acf8d047085eb78a782d48547fb675",
    "05002e8bc96f45f2f4f147c71159cbc80198e4dc9d52d966212fc214c1fca804",
    "9b8d24e4e6a80a2b109626e4225604165733d4d8f321a0b0decfc638b1eacc34",
    "4d4e019f033f898f524a21b89be78a08a3503493af9daa6d800a238bfd9052b7",
    "8592da82a41ea927ab9d991de6b3c414aa36c284387f52816b489c18561474f1",
)


def sample(index=None, download=False):
    if index is None:
        path = ROOT / "data" / "aliyun-example.png"
        url, digest = PAGE_URL, PAGE_DIGEST
    else:
        path = ROOT / "data" / "intel" / f"{index:06}.jpg"
        url, digest = BASE_URL + path.name, DIGESTS[index]
    if path.is_file():
        blob = path.read_bytes()
    elif download:
        import requests
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        blob = response.content
    else:
        return None
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError(f"样例校验失败，已保留原文件 {path}")
    if download and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(blob)
    return blob


if __name__ == "__main__":
    from ocr import recognize

    inputs = [sample(i, download=True) for i in range(len(DIGESTS))]
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    for mode, size in [("line", "small"), ("line", "medium"), ("page", "small")]:
        results = []
        for repeat in range(2):
            batch = [dict(name=f"{i:06}.jpg", repeat=repeat, **recognize(raw, mode, size))
                     for i, raw in enumerate(inputs)]
            results.extend(batch)
        times = [r["elapsed_ms"] for r in batch]
        print(mode, size, "first-call ms", results[0]["elapsed_ms"],
              "second-pass median ms", median(times),
              "nonempty", sum(bool(r["text"]) for r in batch))
        (out / f"{mode}-{size}.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    page = recognize(sample(download=True), "page", "small")
    print("page example", len(page["lines"]), "regions,", page["elapsed_ms"], "ms")
    (out / "page-example.json").write_text(
        json.dumps(page, indent=2, ensure_ascii=False), encoding="utf-8")
