// Same model and geometry as ink_groups.py. Index groups keep pen-down order.
function groupInk(strokes) {
  if (!strokes.length) return [];
  const model = typeof INK_DATA === "undefined" ? null : INK_DATA.groups;
  const rows = strokes.map(s => {
    if (!s.length) throw new Error("笔画缺少坐标");
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, length = 0;
    for (let k=0; k<s.length; ++k) {
      const [x,y] = s[k];
      if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error("笔画坐标无效");
      x0 = Math.min(x0,x);
      x1 = Math.max(x1,x);
      y0 = Math.min(y0,y);
      y1 = Math.max(y1,y);
      if (k) length += Math.hypot(x-s[k-1][0], y-s[k-1][1]);
    }
    const [ax,ay] = s[0], [bx,by] = s[s.length-1];
    const w = x1-x0, h = y1-y0;
    return {x0,y0,x1,y1,ax,ay,bx,by,w,h, cx:(x1+x0)/2, cy:(y1+y0)/2,
            size:Math.max(w,h), shape:[w,h,bx-ax,by-ay,length]};
  });
  const sizes = rows.map(r => r.size).filter(d => d>0).sort((a,b) => a-b);
  const m = sizes.length;
  const unit = m ? (sizes[Math.floor((m-1)/2)]+sizes[Math.floor(m/2)])/2 : 1;
  function pair(i,j) {
    const a = rows[i], b = rows[j], u = Math.max(a.size, b.size, .05*unit);
    const dx = b.cx-a.cx, dy = b.cy-a.cy;
    const ox = Math.min(a.x1,b.x1)-Math.max(a.x0,b.x0);
    const oy = Math.min(a.y1,b.y1)-Math.max(a.y0,b.y0);
    const common = [dx,dy,ox,oy,b.ax-a.bx,b.ay-a.by];
    const global = [...common,a.w,a.h,b.w,b.h];
    const local = [...common,...a.shape,...b.shape,a.ax-b.ax,a.ay-b.ay,a.bx-b.bx,a.by-b.by];
    return [j-i,...global.map(x => x/unit),...local.map(x => x/u)]
      .map(x => Math.floor(1000*Math.min(100,Math.max(-100,x))+.5));
  }
  function linked(x) {
    if (!model) {
      const [step,dx,dy,ox,oy,,,w,h,u,v] = x;
      const bars = w>4*h && u>4*v && ox>.65*Math.max(w,u) && Math.abs(dy)<.68*Math.max(w,u);
      const cross = ox>=0 && oy>=0 && Math.abs(dx)<320 && Math.abs(dy)<320;
      const dot = Math.max(u,v)<160 && h>550 && Math.abs(dx)<200 && dy<0 && oy>-480;
      return (step===1000 && (bars || cross)) || dot;
    }
    let total = model.bias;
    for (let id of model.roots) {
      while (model.feature[id]>=0) {
        id = x[model.feature[id]] <= model.value[id] ? model.left[id] : model.right[id];
      }
      total += model.value[id];
    }
    return total>0;
  }
  const edges = rows.map(() => []);
  for (let i=0; i<rows.length; ++i) {
    for (let j=i+1; j<rows.length && j<=i+6; ++j) {
      if (!linked(pair(i,j))) continue;
      edges[i].push(j);
      edges[j].push(i);
    }
  }
  const seen = new Set(), groups = [];
  for (let i=0; i<rows.length; ++i) {
    if (seen.has(i)) continue;
    const members = [i];
    seen.add(i);
    for (const current of members) {
      for (const neighbor of edges[current]) {
        if (seen.has(neighbor)) continue;
        members.push(neighbor);
        seen.add(neighbor);
      }
    }
    groups.push(members.sort((a,b) => a-b));
  }
  return groups;
}
