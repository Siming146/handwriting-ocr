// Browser implementation of trajectory.py. The input is an ordered list of
// strokes. Each pen-down sample carries x and y, plus optional time and pressure.
(() => {
  "use strict";

  function bytes(encoded) {
    const s = atob(encoded);
    const array = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) array[i] = s.charCodeAt(i);
    return array;
  }

  function decode(block) {
    const raw = new Int8Array(bytes(block.data).buffer);
    const scales = new DataView(bytes(block.scales).buffer);
    const matrix = new Float32Array(raw.length);
    const width = block.width;
    for (let row = 0; row < scales.byteLength / 4; row++) {
      const scale = scales.getFloat32(4 * row, true);
      const end = (row + 1) * width;
      for (let i = row * width; i < end; i++) {
        matrix[i] = raw[i] * Math.abs(raw[i]) * scale;
      }
    }
    if (block.residual) {
      const delta = decode(block.residual);
      for (let i = 0; i < matrix.length; i++) matrix[i] += delta[i];
    }
    return matrix;
  }

  function unit(values, weight = 1) {
    let sum = 0;
    for (const value of values) sum += value * value;
    const factor = weight / Math.max(Math.sqrt(sum), 1e-6);
    return values.map(value => value * factor);
  }

  // Sample continuous pen-down segments by length. Never draw a link between strokes.
  function segments(stroke, cx, cy, sx, sy, out) {
    const x = stroke.map(p => (p[0]-cx) / sx);
    const y = stroke.map(p => (p[1]-cy) / sy);
    const arc = [0];
    for (let i = 1; i < x.length; i++) {
      arc.push(arc[i-1] + Math.hypot(x[i] - x[i-1], y[i] - y[i-1]));
    }
    const length = arc[arc.length - 1];
    const size = 32 * length;
    const nearest = size % 2 === 0.5 ? Math.floor(size) : Math.round(size);
    const n = Math.min(2048, Math.max(2, nearest));
    const weight = Math.max(.1, length) / n;
    let k = 1, px = x[0], py = y[0];
    for (let i = 1; i <= n; i++) {
      const s = length * i / n;
      while (k < x.length && arc[k] <= s) k++;
      let u = x[x.length-1], v = y[y.length-1];
      if (k < x.length) {
        const f = (s - arc[k-1]) / (arc[k] - arc[k-1]);
        u = x[k-1] + f * (x[k] - x[k-1]);
        v = y[k-1] + f * (y[k] - y[k-1]);
      }
      out.push([(u+px)/2, (v+py)/2, u-px, v-py, weight]);
      px = u;
      py = v;
    }
  }

  function descriptor(strokes) {
    if (!strokes.length || strokes.length > 128) throw new Error("请只选择一个符号的笔迹。");
    let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
    let points = 0;
    for (const stroke of strokes) {
      points += stroke.length;
      if (!stroke.length || points > 65536) throw new Error("请检查笔迹长度。");
      for (const [x, y] of stroke) {
        if (!Number.isFinite(x) || !Number.isFinite(y) || Math.max(Math.abs(x), Math.abs(y)) > 1e9) {
          throw new Error("无效的笔迹坐标。");
        }
        left = Math.min(left, x);
        right = Math.max(right, x);
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
      }
    }

    const width = right-left, height = bottom-top;
    const scale = Math.max(width, height) || 1;
    const sx = scale * Math.pow(Math.max(width / scale, .12), .4);
    const sy = scale * Math.pow(Math.max(height / scale, .12), .4);
    const parts = [];
    for (const stroke of strokes) {
      segments(stroke, left + .5*width, top + .5*height, sx, sy, parts);
    }

    const hist = Array(200).fill(0);
    for (const [x, y, dx, dy, w] of parts) {
      const gx = Math.min(4-1e-6, Math.max(0, (x+.5)*4));
      const gy = Math.min(4-1e-6, Math.max(0, (y+.5)*4));
      const angle = Math.atan2(dy, dx) * 4 / Math.PI;
      const ix = Math.floor(gx), iy = Math.floor(gy), ia = Math.floor(angle);
      const fx = gx-ix, fy = gy-iy, fa = angle-ia;
      for (let i = 0; i < 4; i++) {
        const cell = (ix + (i & 1) + 5 * (iy + (i >> 1))) * 8;
        const mass = w * ((i & 1) ? fx : 1-fx) * ((i & 2) ? fy : 1-fy);
        hist[cell + (ia & 7)] += mass * (1-fa);
        hist[cell + ((ia+1) & 7)] += mass * fa;
      }
    }
    const folded = Array(100).fill(0), lengths = Array(25).fill(0);
    for (let i = 0; i < hist.length; i++) {
      folded[4 * (i >> 3) + (i & 3)] += hist[i];
      lengths[i >> 3] += hist[i];
    }
    const seq = [];
    for (let axis = 0; axis < 4; axis++) {
      for (let i = 0; i < 32; i++) {
        const s = i * (parts.length - 1) / 31;
        const k = Math.floor(s), fraction = s - k;
        const a = parts[k][axis], b = parts[Math.min(k+1, parts.length-1)][axis];
        seq.push(a + (b-a) * fraction);
      }
    }
    const count = Array(10).fill(0);
    count[Math.min(strokes.length, 9)] = .35;
    return unit([
      ...unit(hist.map(Math.sqrt)), ...unit(folded.map(Math.sqrt), .7),
      ...unit(lengths.map(Math.sqrt), .4), ...unit(seq.slice(0, 64), .55),
      ...unit(seq.slice(64), .35), ...count
    ]);
  }

  globalThis.inkDescriptor = descriptor;
  let model;
  globalThis.predictInk = function predictInk(strokes) {
    const x = descriptor(strokes);
    if (!model) {
      const data = INK_DATA.model;
      model = {vectors: decode(data.vectors), weights: decode(data.weights), classes: data.classes};
    }
    const {vectors, weights, classes} = model;
    const n = classes.length;
    const scores = new Float64Array(n);
    for (let offset = 0, row = 0; offset < vectors.length; offset += x.length, row += n) {
      let similarity = 0;
      for (let i = 0; i < x.length; i++) similarity += x[i] * vectors[offset + i];
      const kernel = Math.exp(2 * (similarity - 1));
      for (let i = 0; i < n; i++) scores[i] += kernel * weights[row + i];
    }
    return classes.map((key, i) => [key, scores[i]]).sort((a, b) => b[1]-a[1]).slice(0, 5);
  };
})();
