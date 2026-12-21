"""Evaluate a UTF-8 manifest of local images against independent human transcriptions."""
import argparse
import json
from pathlib import Path
from statistics import median

from ocr import MODES, SIZES, recognize_file


def edit_distance(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j-1] + (x != y)))
        prev = cur
    return prev[-1]


def normalized(text):
    return "".join(text.split())


def evaluate(manifest, mode, size):
    errors = chars = exact = 0
    times = []
    for number, line in enumerate(manifest.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        name, sep, reference = line.partition("\t")
        truth = normalized(reference)
        if not sep or not name or not truth:
            raise ValueError(f"标注文件第 {number} 行应包含文件名、制表符和非空参考文本。")
        result = recognize_file(manifest.parent / name, mode, size)
        d = edit_distance(truth, normalized(result["text"]))
        errors += d
        chars += len(truth)
        exact += int(d == 0)
        times.append(result["elapsed_ms"])
    if not times:
        raise ValueError("标注文件为空。")
    return {"mode": mode, "size": size, "images": len(times), "characters": chars,
            "edits": errors, "cer": errors / chars, "exact_match": exact / len(times),
            "first_ms": times[0], "subsequent_median_ms": median(times[1:]) if len(times) > 1 else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="按总编辑距离计算字符错误率 CER")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--mode", choices=MODES, default="line")
    parser.add_argument("--size", choices=SIZES, default="small")
    args = parser.parse_args()
    try:
        print(json.dumps(evaluate(args.manifest, args.mode, args.size), indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
