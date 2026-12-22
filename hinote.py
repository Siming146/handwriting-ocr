"""In-memory Huawei Notes vector import, independent of PDF or image previews.

PENCILENGINE layout adapted from Huawei Notes Exporter.
https://github.com/sduoafvuosbfsdad/Huawei-Notes-Exporter/tree/1c4c34142d40baefc1a11b96192912b6cd78f5fd

MIT License

Copyright (c) 2026 Huawei Notes Exporter contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
from dataclasses import dataclass
from io import BytesIO
import json
import re
import struct
import zipfile
import zlib

from ocr import InputError

_MIB = 1024 * 1024
MAX_HINOTE_BYTES = 32 * _MIB


@dataclass
class _Budget:
    points: int = 250_000
    strokes: int = 15_000
    metadata: int = 8 * _MIB


def _pencil(data, page, budget):
    """Append the original samples in file order. Elapsed time restarts in each stroke."""
    def u32(offset):
        return struct.unpack_from(">I", data, offset)[0]

    if len(data) < 136 or not data.startswith(b"PENCILENGINE"):
        raise InputError("缺少有效的华为手写轨迹。")
    version, count, width = u32(16), u32(112), u32(128)
    if version not in (0x10000, 0x10001):
        raise InputError("暂不支持此笔迹文件版本。")
    if not 1 <= width <= 100_000 or page.setdefault("canvas_width", width) != width:
        raise InputError("笔迹画布尺寸无效。")
    budget.strokes -= count
    if budget.strokes < 0:
        raise InputError("笔画过多，请分段导入。")
    pos, layout, extended = 136, None, None
    for _ in range(count):
        if pos + 184 > len(data):
            raise InputError("笔迹数据不完整。")
        ver = u32(pos + 8)
        sections = struct.unpack_from(">III", data, pos + 32)
        # Both 1.2 variants use the same version tag. Identify the complete section
        # directory before choosing point offsets. Never scan for a plausible count.
        large = sections == (84, 52, 136)
        if large and (version != 0x10001 or ver != 0x10002 or pos + 204 > len(data)):
            raise InputError("扩展笔画头无效。")
        if ver == 0x10002 and not large and sections not in ((68, 48, 116), (0, 0, 0)):
            raise InputError("未知的笔画分段格式。")
        base = pos + (20 if large else 0)
        n = u32(base + 168)
        if (u32(pos) != 48 or u32(pos + 4) or ver not in (0x10000, 0x10001, 0x10002)
                or layout not in (None, ver) or extended not in (None, large)
                or not n or u32(base + 172) != 36):
            raise InputError("无法读取此版本的笔画记录。")
        layout, extended = ver, large
        budget.points -= n
        if budget.points < 0:
            raise InputError("轨迹点过多，请分段导入。")
        legacy = ver == 0x10000
        start = base + (180 if legacy else 184)
        stop = pos + 48 + u32(pos + 12) if legacy else start + n * 36
        if extended and (u32(pos + 44) != 20 + n * 36 or pos + 48 + u32(pos + 12) != stop):
            raise InputError("扩展笔画分段长度不符。")
        if not start + n * 36 <= stop <= len(data):
            raise InputError("笔画长度无效。")
        stroke, states = [], []
        for i in range(n):
            offset = start + i * 36 + (4 if legacy else 0)
            x, y, t, pressure, state = struct.unpack_from(">ffIf12xI", data, offset)
            if (not (abs(x) <= 1e6 and abs(y) <= 1e6 and 0 <= pressure <= 1)
                    or (i and t < stroke[-1][2])):
                raise InputError("轨迹的坐标、时间或压感无效。")
            stroke.append([x, y, t, pressure])
            states.append(state)
        # Recognized shapes have down events only. Preserve them but flag their indices.
        if n > 1 and all(v == 4 for v in states):
            page["shape_indices"].append(len(page["strokes"]))
        elif n == 1:
            if states[0] not in (4, 5):
                raise InputError("不支持此单点笔画的事件。")
        elif extended and states[0] == 6:
            # An edited fragment may begin with a move. The source indices survive clipping.
            indices = [struct.unpack_from(">f", data, start + 36*i + 32)[0] for i in range(n)]
            # A middle fragment has lost both endpoints. Only accept this variant
            # with zeroed times and a contiguous run of original source indices.
            middle = (n >= 3 and states[-1] == 6 and stroke[-1][2] == 0
                      and all(b == a + 1 for a, b in zip(indices, indices[1:])))
            if (stroke[0][2] != 0 or (states[-1] != 5 and not middle) or any(v != 6 for v in states[:-1])
                    or not all(v > 0 and v.is_integer() for v in indices)
                    or any(a >= b for a, b in zip(indices, indices[1:]))):
                raise InputError("不支持此裁剪笔画的事件顺序。")
        elif states[0] != 4 or states[-1] not in (5, 6) or any(v != 6 for v in states[1:-1]):
            raise InputError("不支持此笔画的事件顺序。")
        page["strokes"].append(stroke)
        pos = stop
    left = len(data) - pos
    if extended:
        # Both lengths are relative to byte 124. Type 3 can carry shape metadata.
        if (u32(88) + 124 != len(data) or u32(116) + 124 != pos or left < 72
                or struct.unpack_from(">III", data, pos) != (40, 3, 0x10000)
                or left != 72 + u32(pos + 12)
                or struct.unpack_from(">IIII", data, len(data) - 32) != (32, 4, 0x10000, 0)):
            raise InputError("扩展笔迹页长度或结尾无效。")
        return
    footer = left >= 40 and u32(pos) == 40 and u32(pos + 4) == 3 and left == 40 + u32(pos + 12)
    if not footer and left != {0x10000: 40, 0x10001: 72}.get(layout or version):
        raise InputError("笔迹结尾不完整或版本不受支持。")


def _read(archive, name, limit):
    info = archive.getinfo(name)
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise InputError("暂不支持此压缩方式。")
    if info.file_size > limit or info.compress_size > limit + 65_536:
        raise InputError("页面数据过大，请减少笔迹后再试。")
    with archive.open(info) as member:
        data = member.read(info.file_size + 1)
    if len(data) != info.file_size:
        raise InputError("笔记内容校验失败。")
    return data


def _metadata(archive, name, budget):
    # Page JSON has its own gzip layer inside the ZIP.
    gzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
    limit = min(_MIB, budget.metadata)
    raw = gzip.decompress(_read(archive, name, _MIB), limit + 1)
    if len(raw) > limit or not gzip.eof or gzip.unused_data:
        raise InputError("笔记页面描述过大或不完整。")
    budget.metadata -= len(raw)
    doc = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(doc, dict) or not isinstance(doc.get("customNotePageContent"), dict):
        raise InputError("页面描述无效。")
    return doc["customNotePageContent"]


def _new_page(number):
    return {"number": number, "strokes": [], "shape_indices": []}


def _pages(archive, budget):
    entries = archive.infolist()
    if len(entries) > 4096 or sum(e.file_size for e in entries) > 128 * _MIB:
        raise InputError("笔记解压后过大，请减少页数。")
    names = set()
    for entry in entries:
        name = entry.orig_filename
        if (not name or name.startswith("/") or re.search(r"[\\:\x00]", name)
                or ".." in name.split("/") or name in names or entry.flag_bits & 1):
            raise InputError("笔记已加密或文件名无效。")
        names.add(name)
    descriptors = [name for name in names if re.fullmatch(r"pages/[^/]+\.jhinote", name)]
    if len(descriptors) > 128:
        raise InputError("单次最多支持 128 页。")
    pages, used = {}, set()
    for name in descriptors:
        info = _metadata(archive, name, budget)
        if info.get("isDelete") in (1, "1"):
            continue
        page_id = str(info.get("pageNumber"))
        if not re.fullmatch("[0-9]+", page_id):
            raise InputError("笔记页码无效。")
        number = int(page_id)
        if not 1 <= number <= 1_000_000 or number in pages:
            raise InputError("笔记页码无效或重复。")
        page = pages[number] = _new_page(number)
        attachments = info.get("attachment")
        if attachments is None:
            continue
        if not isinstance(attachments, list) or not all(isinstance(a, dict) for a in attachments):
            raise InputError("页面附件格式无效。")
        for a in attachments:
            path = a.get("filePath")
            if a.get("isDelete") in (1, "1") or not isinstance(path, str) or not path.lower().endswith(".bin"):
                continue
            # The metadata may contain an absolute path from the tablet. Never open it.
            member = "files/" + path.rsplit("/", 1)[-1]
            if member not in names or member in used:
                raise InputError("页面引用的笔迹文件缺失或重复。")
            used.add(member)
            _pencil(_read(archive, member, 16 * _MIB), page, budget)
    return [pages[key] for key in sorted(pages)]


def parse_hinote(raw: bytes) -> dict:
    """Return numbered pages with strokes of [x, y, elapsed_ms, pressure] in canvas units."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_HINOTE_BYTES:
        raise InputError("请选择 32 MB 以内的华为笔记文件。")
    budget = _Budget()
    try:
        if raw.startswith(b"PE"):
            pages = [_new_page(1)]
            _pencil(raw, pages[0], budget)
        else:
            with zipfile.ZipFile(BytesIO(raw)) as archive:
                pages = _pages(archive, budget)
    except InputError:
        raise
    except (zipfile.BadZipFile, OSError, EOFError, ValueError, RuntimeError, OverflowError,
            struct.error, zlib.error, KeyError) as exc:
        raise InputError("笔记文件已损坏或版本不受支持。") from exc
    if not any(page["strokes"] for page in pages):
        raise InputError("未找到可读取的原始手写轨迹。请导出含手写内容的 .hinote。")
    return {"pages": pages}
