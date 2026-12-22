"""Assemble a private, self-contained handwriting reader for local tablet use."""
import base64
import hashlib
import json
import re
import tarfile
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

import numpy as np

from math_assets import EXCERPT, MW_HASH, ROOT, download

WEB = ROOT / "web"
ARCHIVE = ROOT / ".cache" / "hanzi.tgz"
HANZI_URL = "https://registry.npmjs.org/hanzi-writer-data/-/hanzi-writer-data-2.0.1.tgz"
HANZI_SHA = "72baf3d82b114e60d6e40ea05f24d2262a05cd39d544e2f322ba2fceb7beff15"
TABLET = ROOT / "outputs" / "modu-ink.html"
DATA = ROOT / "models" / "ink-data.js"
TEMPLATES = ROOT / "models" / "hanzi-v1.json"
SCRIPTS = ["ink-data.js", "read-note.js", "ink-groups.js", "stroke-model.js", "ink-context.js",
           "decode.js", "ink-lines.js", "pen.js"]


def sample_points(strokes):
    """Five arc-length positions per stroke, y down, normalized to a shared square."""
    sampled = []
    for stroke in strokes:
        xy = np.asarray(stroke, float)
        path = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        sampled.extend(np.stack([np.interp(np.linspace(0, path[-1], 5), path, v) for v in xy.T], 1))
    pts = np.stack(sampled)
    pts[:, 1] *= -1
    pts -= (pts.min(axis=0) + pts.max(axis=0)) / 2
    return (pts * (250 / max(np.ptp(pts, axis=0).max(), 1)) + 127).round().astype("u1").tobytes()


def templates():
    if TEMPLATES.exists():
        return json.loads(TEMPLATES.read_bytes())
    raw = download(HANZI_URL, ARCHIVE, HANZI_SHA)
    # Basic simplified Chinese set, plus terminology from real analysis.
    chars = set(bytes([a, b]).decode("gb2312", errors="ignore")
                for a in range(176, 216) for b in range(161, 255))
    chars.update("柯西勒贝格黎曼函列收敛发散测度确界稠密映射积分任意趋于几乎处处有理域")
    groups = {}
    with tarfile.open(fileobj=BytesIO(raw)) as archive:
        license_text = archive.extractfile("package/APL/english/ARPHICPL.TXT").read().decode("utf-8")
        for member in archive:
            if Path(member.name).stem not in chars or not member.name.endswith(".json"):
                continue
            strokes = json.loads(archive.extractfile(member).read())["medians"]
            if not strokes:
                continue
            letters, payload = groups.setdefault(len(strokes), [[], bytearray()])
            letters.append(Path(member.name).stem)
            payload.extend(sample_points(strokes))
    result = {n: ["".join(chars), base64.b64encode(data).decode("ascii")]
              for n, (chars, data) in groups.items()}
    TEMPLATES.parent.mkdir(exist_ok=True)
    TEMPLATES.write_text(json.dumps([result, license_text], ensure_ascii=False), encoding="utf-8")
    return result, license_text


def demos():
    """Read raw public human traces, preserving the third channel (milliseconds)."""
    wanted = ["013b7229b727f967", "0019bb8e97507f8e", "00b45d3bd1d56ead"]
    if hashlib.sha256(EXCERPT.read_bytes()).hexdigest() != MW_HASH:
        raise ValueError("Unexpected MathWriting excerpt")
    result = {}
    with tarfile.open(EXCERPT) as archive:
        for f in archive:
            k = Path(f.name).stem
            if k not in wanted or "/valid/" not in f.name:
                continue
            root = ElementTree.fromstring(archive.extractfile(f).read())
            result[k] = [[[float(v) for v in p.split()[:3]] for p in trace.text.split(",")]
                         for trace in root.findall("{*}trace")]
    return [result[k] for k in wanted]


def assemble():
    from trajectory import export_model
    from ink_groups import export_groups
    from train_ink_context import export_context
    hanzi, arphic = templates()
    count = sum(len(row[0]) for row in hanzi.values())
    groups = export_groups()
    context = export_context()
    about = (f"本机研究版 · 数学符号 229 类 · 汉字笔顺模板 {count} 字 · " +
             ("CROHME 2012 训练分组" if groups else "几何分组") +
             (" · 已启用连续公式模型" if context else " · 未启用连续公式模型") +
             "。中文按规范笔顺匹配，连写和草写容易出错。数学仅给出候选，未做整式结构还原。"
             "数学训练与样例来自 Google MathWriting（CC BY-NC-SA 4.0）。"
             "中文模板由 Hanzi Writer Data 2.0.1 笔画中线重采样生成。仅供本地非商业研究。")
    payload = {"hanzi": hanzi, "model": export_model(), "groups": groups, "context": context,
               "demo": demos(), "about": about, "license": arphic}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    DATA.write_text("const INK_DATA=" + data.replace("<", r"\u003c") + ";\n", encoding="utf-8")
    page = (WEB / "pen.html").read_text(encoding="utf-8")
    if re.findall(r'<script src="/([^"]+)"></script>', page) != SCRIPTS:
        raise ValueError("Scripts in pen.html must match SCRIPTS in load order")
    page = re.sub(r'<div class="links">.*?</div>', "", page)
    page = page.replace('<link rel="stylesheet" href="/pen.css">',
                        "<style>" + (WEB / "pen.css").read_text(encoding="utf-8") + "</style>")
    for name in SCRIPTS:
        src = DATA if name == "ink-data.js" else WEB / name
        code = src.read_text(encoding="utf-8")
        if "</script" in code.lower():
            raise ValueError("Unexpected inline script terminator")
        page = page.replace(f'<script src="/{name}"></script>', "<script>\n" + code + "\n</script>")
    page = page.replace("<head>", """<head>
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">""")
    TABLET.parent.mkdir(exist_ok=True)
    TABLET.write_text(page, encoding="utf-8")
    print(TABLET, TABLET.stat().st_size, "bytes", count, "Chinese templates", flush=True)


if __name__ == "__main__":
    assemble()
