// Partition a page written from left to right. Preserve original stroke numbers,
// including pen-downs that add missing parts to an earlier line.
function splitInkLines(strokes) {
  "use strict";
  if (!strokes.length) return [];
  const points = strokes.map((stroke, id) => {
    if (!stroke.length) throw new Error("笔画缺少坐标");
    let l = Infinity, r = -Infinity, t = Infinity, b = -Infinity;
    for (const [x,y] of stroke) {
      if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error("笔画坐标无效");
      l = Math.min(l,x);
      r = Math.max(r,x);
      t = Math.min(t,y);
      b = Math.max(b,y);
    }
    return {id, x:(l+r)/2, y:(t+b)/2, extent:Math.max(r-l,b-t)};
  });
  const sizes = points.map(p => p.extent).filter(n => n>0).sort((a,b) => a-b);
  const unit = sizes[Math.floor((sizes.length-1)*.80)] || 1;
  function level(start,end) {
    const ys = points.slice(start,end).map(p => p.y).sort((a,b) => a-b);
    return (ys[Math.floor((ys.length-1)/2)]+ys[Math.floor(ys.length/2)])/2;
  }

  // Split at pen returns and jumps between baselines. A vertical movement by
  // itself is common within sums and limits, so also inspect its neighbors.
  const runs = [];
  let start = 0;
  for (let i=1; i<=points.length; ++i) {
    if (i<points.length) {
      const dx = (points[i].x-points[i-1].x)/unit;
      const dy = Math.abs(points[i].y-points[i-1].y)/unit;
      const jump = dx < -1.25 || (dy>.9 && Math.abs(dx)>2) ||
        (dy>1.25 && Math.abs(level(Math.max(0,i-7),i)-level(i,i+7))>1.4*unit);
      if (!jump) continue;
    }
    runs.push({start,end:i, y:level(start,i), count:i-start});
    start = i;
  }

  // A user may write the middle first, fill in the left margin later, or go
  // back several lines. Nearby baselines belong together even if ink overlaps.
  const rows = [];
  function attach(row,run) {
    row.y += (run.y-row.y)*run.count/(row.ids.length+run.count);
    for (let i=run.start; i<run.end; ++i) row.ids.push(i);
  }
  const byHeight = runs.slice().sort((a,b) => a.y-b.y);
  for (const run of byHeight) {
    if (run.count<3) continue;
    if (!rows.length || run.y-rows[rows.length-1].y > .95*unit)
      rows.push({y:run.y,ids:[]});
    attach(rows[rows.length-1],run);
  }

  // Short additions (dots, primes, superscripts) can be farther from the
  // baseline. Assign to the closest established row before opening a new one.
  const extra = [];
  let k = 0;
  for (const run of byHeight) {
    if (run.count>=3) continue;
    while (k+1<rows.length && run.y>(rows[k].y+rows[k+1].y)/2) ++k;
    if (rows.length && Math.abs(rows[k].y-run.y)<=1.4*unit) {
      attach(rows[k],run);
    } else {
      if (!extra.length || run.y-extra[extra.length-1].y>.95*unit)
        extra.push({y:run.y,ids:[]});
      attach(extra[extra.length-1],run);
    }
  }
  return rows.concat(extra).sort((a,b) => a.y-b.y).map(r => r.ids.sort((a,b) => a-b));
}

// Bound the cost of one synchronous prediction, not the size of the notebook.
// Never duplicate or split a stroke across batches.
function inkBatches(strokes, ids, mode) {
  const size=ids.reduce((n,i)=>n+strokes[i].length,0);
  if (mode==="single") {
    if(ids.length>128 || size>65536)throw Error("请框选一个字形，或切换到混写模式。");
    return [{ids,oneLine:false}];
  }
  if (ids.length<=120 && size<=65536)return [{ids,oneLine:false}];
  const batches=[];
  for(const row of splitInkLines(ids.map(i=>strokes[i]))){
    let batch=[],points=0;
    for(const i of row){
      const id=ids[i], n=strokes[id].length;
      if(batch.length && (batch.length>=144 || points+n>65536)){
        batches.push({ids:batch,oneLine:true});
        batch=[];points=0;
      }
      batch.push(id);
      points+=n;
    }
    if(batch.length)batches.push({ids:batch,oneLine:true});
  }
  return batches;
}
