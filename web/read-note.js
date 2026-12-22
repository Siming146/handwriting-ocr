/*
 * PENCILENGINE layout adapted from Huawei Notes Exporter
 * https://github.com/sduoafvuosbfsdad/Huawei-Notes-Exporter/tree/1c4c34142d40baefc1a11b96192912b6cd78f5fd
 *
 * MIT License
 *
 * Copyright (c) 2026 Huawei Notes Exporter contributors
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE.
 */
"use strict";

// Reads only page descriptors and their referenced ink, without a server or ZIP library.
async function readHiNote(buffer) {
  const MiB = 1024 * 1024;
  const fail = message => { throw new Error(message + " 可换用电脑端导入。"); };
  if (!(buffer instanceof ArrayBuffer) || !buffer.byteLength || buffer.byteLength > 32 * MiB)
    fail("请选择 32 MB 以内的华为笔记文件。");
  const bytes = new Uint8Array(buffer);
  const decoder = new TextDecoder("utf-8", {fatal: true});
  let pointsLeft = 250000, strokesLeft = 15000, metaLeft = 8 * MiB;

  async function inflate(input, format, limit) {
    let stream;
    try { stream = new DecompressionStream(format); }
    catch { fail("浏览器不支持此笔记的解压方式。"); }
    const reader = new Blob([input]).stream().pipeThrough(stream).getReader();
    const chunks = [];
    let length = 0;
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      length += value.length;
      if (length > limit) {
        await reader.cancel();
        fail("解压后的笔记过大，请分成几页再导入。");
      }
      chunks.push(value);
    }
    const out = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) { out.set(chunk, offset); offset += chunk.length; }
    return out;
  }

  function directory() {
    const view = new DataView(buffer);
    const u16 = i => view.getUint16(i, true);
    const u32 = i => view.getUint32(i, true);
    let end = bytes.length - 22;
    for (; end >= Math.max(0, bytes.length - 65557); end--) {
      if (u32(end) === 0x06054b50 && end + 22 + u16(end + 20) === bytes.length) break;
    }
    if (end < Math.max(0, bytes.length - 65557)) fail("文件不是受支持的 .hinote 归档。");
    const count = u16(end + 10), start = u32(end + 16);
    if (count > 4096 || u32(end + 4) || u16(end + 8) !== count || start + u32(end + 12) !== end)
      fail("不支持分卷、过大或损坏的笔记归档。");
    const entries = new Map();
    let p = start, total = 0;
    for (let i = 0; i < count; i++) {
      if (p + 46 > end || u32(p) !== 0x02014b50) fail("笔记文件目录损坏。");
      const n = u16(p + 28), next = p + 46 + n + u16(p + 30) + u16(p + 32);
      if (next > end || u16(p + 34) || (u16(p + 8) & 1)) fail("不支持加密或损坏的笔记。");
      const name = decoder.decode(bytes.subarray(p + 46, p + 46 + n));
      if (!name || name.startsWith("/") || /[\\:\x00]/.test(name) ||
          name.split("/").includes("..") || entries.has(name)) fail("笔记文件名无效或重复。");
      const size = u32(p + 24);
      total += size;
      if (total > 128 * MiB) fail("笔记解压后过大，请减少页数。");
      entries.set(name, {size, crc: u32(p + 16), method: u16(p + 10),
                         packed: u32(p + 20), offset: u32(p + 42)});
      p = next;
    }
    if (p !== end) fail("笔记目录长度不符。");
    const crcTable = Uint32Array.from({length: 256}, (_, x) => {
      for (let k = 0; k < 8; k++) x = (x >>> 1) ^ (x & 1 ? 0xedb88320 : 0);
      return x >>> 0;
    });
    async function read(name, limit) {
      if (!entries.has(name)) fail("找不到页面引用的笔迹文件。");
      const {size, crc, method, packed, offset: a} = entries.get(name);
      if (size > limit || packed > limit + 65536) fail("页面数据过大，请减少笔迹后再试。");
      if (a + 30 > start || u32(a) !== 0x04034b50 || (u16(a + 6) & 1) || u16(a + 8) !== method)
        fail("笔记数据头损坏。");
      const b = a + 30 + u16(a + 26), from = b + u16(a + 28);
      if (from + packed > start || decoder.decode(bytes.subarray(a + 30, b)) !== name)
        fail("笔记文件索引不符。");
      if (method !== 8 && method !== 0) fail("暂不支持此压缩方式。");
      const data = bytes.subarray(from, from + packed);
      const out = method === 8 ? await inflate(data, "deflate-raw", size) : data;
      let check = 0xffffffff;
      for (const byte of out) check = crcTable[(check ^ byte) & 255] ^ (check >>> 8);
      if (out.length !== size || (~check >>> 0) !== crc) fail("笔记内容校验失败。");
      return out;
    }
    return {entries, read};
  }

  function pencil(data, page) {
    const v = new DataView(data.buffer, data.byteOffset, data.length);
    const u32 = i => v.getUint32(i);
    if (data.length < 136 || decoder.decode(data.subarray(0, 12)) !== "PENCILENGINE")
      fail("缺少有效的华为手写轨迹。");
    const version = u32(16), count = u32(112), width = u32(128);
    if (![0x10000, 0x10001].includes(version)) fail("暂不支持此笔迹文件版本。");
    if (!width || width > 100000 || (page.canvas_width && page.canvas_width !== width))
      fail("笔迹画布尺寸无效。");
    page.canvas_width = width;
    strokesLeft -= count;
    if (strokesLeft < 0) fail("笔画过多，请分段导入。");
    let pos = 136, layout, extended;
    for (let s = 0; s < count; s++) {
      if (pos + 184 > data.length) fail("笔迹数据不完整。");
      const ver = u32(pos + 8);
      // The same 1.2 tag describes two different section directories.
      const a = u32(pos + 32), b = u32(pos + 36), c = u32(pos + 40);
      const large = a === 84 && b === 52 && c === 136;
      if (large && (version !== 0x10001 || ver !== 0x10002 || pos + 204 > data.length))
        fail("扩展笔画头无效。");
      if (ver === 0x10002 && !large && !(a === 68 && b === 48 && c === 116) && (a || b || c))
        fail("未知的笔画分段格式。");
      const base = pos + (large ? 20 : 0), n = u32(base + 168);
      if (u32(pos) !== 48 || u32(pos + 4) || ![0x10000, 0x10001, 0x10002].includes(ver)
          || (layout && layout !== ver) || (s && extended !== large) || !n || u32(base + 172) !== 36)
        fail("无法读取此版本的笔画记录。");
      layout = ver;
      extended = large;
      pointsLeft -= n;
      if (pointsLeft < 0) fail("轨迹点过多，请分段导入。");
      const legacy = ver === 0x10000;
      const start = base + (legacy ? 180 : 184);
      const stop = legacy ? pos + 48 + u32(pos + 12) : start + n * 36;
      if (extended && (u32(pos + 44) !== 20 + n * 36 || pos + 48 + u32(pos + 12) !== stop))
        fail("扩展笔画分段长度不符。");
      if (stop > data.length || start + n * 36 > stop) fail("笔画长度无效。");
      const stroke = [];
      let shape = n > 1, freehand = true, previousIndex = 0;
      const clipped = extended && n > 1 && u32(start + 28) === 6;
      // A fragment clipped at both ends has only move events, zeroed time
      // and contiguous positive source indices. Preserve its original points.
      const middle = clipped && n >= 3 && u32(stop - 8) === 6;
      for (let i = 0; i < n; i++) {
        const q = start + i * 36 + (legacy ? 4 : 0);
        const x = v.getFloat32(q), y = v.getFloat32(q + 4), t = u32(q + 8);
        const pressure = v.getFloat32(q + 12), state = u32(q + 28);
        if (!(Math.abs(x) <= 1e6 && Math.abs(y) <= 1e6 && pressure >= 0 && pressure <= 1)
            || (i && t < stroke[i - 1][2])) fail("轨迹的坐标、时间或压感无效。");
        if (state !== 4) shape = false;
        if (clipped) {
          const index = v.getFloat32(q + 32);
          if ((!i && t !== 0) || state !== (!middle && i === n - 1 ? 5 : 6)
              || (middle && (t !== 0 || (i && index !== previousIndex + 1)))
              || !Number.isInteger(index) || index <= previousIndex)
            fail("不支持此裁剪笔画的事件顺序。");
          previousIndex = index;
        } else if (i === 0 ? state !== 4 && !(n === 1 && state === 5)
                           : state !== 6 && !(i === n - 1 && state === 5)) freehand = false;
        stroke.push([x, y, t, pressure]); // t is relative to this stroke, never the page.
      }
      if (!shape && !freehand) fail("不支持此笔画的事件顺序。");
      if (shape) page.shape_indices.push(page.strokes.length);
      page.strokes.push(stroke);
      pos = stop;
    }
    const left = data.length - pos;
    if (extended) {
      const tail = data.length - 32;
      if (u32(88) + 124 !== data.length || u32(116) + 124 !== pos || left < 72
          || u32(pos) !== 40 || u32(pos + 4) !== 3 || u32(pos + 8) !== 0x10000
          || left !== 72 + u32(pos + 12) || u32(tail) !== 32 || u32(tail + 4) !== 4
          || u32(tail + 8) !== 0x10000 || u32(tail + 12) !== 0)
        fail("扩展笔迹页长度或结尾无效。");
      return;
    }
    const footer = left >= 40 && u32(pos) === 40 && u32(pos + 4) === 3 && left === 40 + u32(pos + 12);
    const ver = layout || version;
    if (!footer && !(ver === 0x10000 && left === 40) && !(ver === 0x10001 && left === 72))
      fail("笔迹结尾不完整或版本不受支持。");
  }

  function deleted(obj) {
    return obj.isDelete === true || obj.isDelete === 1 || obj.isDelete === "1";
  }

  try {
    const pages = [];
    const newPage = number => ({number, strokes: [], shape_indices: []});
    if (bytes[0] === 80 && bytes[1] === 69) { // PE prefix of PENCILENGINE
      pages.push(newPage(1));
      pencil(bytes, pages[0]);
    } else {
      const {entries, read} = directory();
      const used = new Set();
      let pageCount = 0;
      for (const name of entries.keys()) {
        if (!/^pages\/[^/]+\.jhinote$/.test(name)) continue;
        if (++pageCount > 128) fail("单次最多支持 128 页。");
        const data = await read(name, MiB);
        const raw = await inflate(data, "gzip", Math.min(MiB, metaLeft));
        metaLeft -= raw.length;
        const info = JSON.parse(decoder.decode(raw)).customNotePageContent;
        if (!info || typeof info !== "object") fail("页面描述无效。");
        if (deleted(info)) continue;
        const id = info.pageNumber;
        if (!["string", "number"].includes(typeof id) || !/^[0-9]+$/.test(String(id)) ||
            !(Number(id) >= 1 && Number(id) <= 1000000) ||
            pages.some(p => p.number === Number(id))) fail("笔记页码缺失或重复。");
        const page = newPage(Number(id));
        const attachments = info.attachment ?? [];
        if (!Array.isArray(attachments)) fail("页面附件格式无效。");
        for (const a of attachments) {
          if (!a || typeof a !== "object" || Array.isArray(a)) fail("页面附件格式无效。");
          if (deleted(a) || typeof a.filePath !== "string" || !/\.bin$/i.test(a.filePath)) continue;
          const file = "files/" + a.filePath.split("/").pop();
          if (used.has(file)) fail("页面引用了重复的笔迹文件。");
          used.add(file);
          pencil(await read(file, 16 * MiB), page);
        }
        pages.push(page);
      }
    }
    if (!pages.some(p => p.strokes.length)) fail("未找到可读取的原始手写轨迹。请导出含手写内容的 .hinote。");
    return {pages: pages.sort((a, b) => a.number - b.number)};
  } catch (err) {
    if (err.message?.endsWith("可换用电脑端导入。")) throw err;
    fail("华为笔记已损坏或浏览器不支持该版本。");
  }
}
