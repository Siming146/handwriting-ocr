"use strict";

// Return only indexed sums. An isolated capital sigma is ambiguous with a letter.
// All geometry is relative to the candidate itself, independent of page scale.
function findSums(strokes, ids) {
  if(ids.length<2)return [];
  const ordered = [...new Set(ids)].filter(i => Number.isInteger(i) && strokes[i]?.length)
    .sort((a,b) => a-b);
  const bounds = new Map();
  for (const i of ordered) {
    let l=Infinity,t=Infinity,r=-Infinity,b=-Infinity;
    for (const [x,y] of strokes[i]) {
      l=Math.min(l,x); t=Math.min(t,y); r=Math.max(r,x); b=Math.max(b,y);
    }
    bounds.set(i,{l,t,r,b});
  }
  function candidate(first,last) {
    const a=bounds.get(first), b=bounds.get(last);
    const l=Math.min(a.l,b.l), t=Math.min(a.t,b.t);
    const w=Math.max(a.r,b.r)-l, h=Math.max(a.b,b.b)-t;
    if (!(h>0 && w>.4*h && w<1.55*h)) return;
    const body=strokes[last];
    let start=0;
    if (first!==last) {
      // Detached top bar, possibly ending in a short hook.
      if (last-first!==1 || a.b>t+.36*h || a.r-a.l<.36*w || a.r<l+.52*w) return;
    } else {
      // Single continuous stroke starting at the top right and moving to the left.
      if (body[0][0]<l+.6*w || body[0][1]>t+.25*h) return;
      for (let j=1;j<body.length && body[j][1]<=t+.24*h;j++)
        if (body[j][0]<body[start][0]) start=j;
    }
    const [x0,y0]=body[start], [x1,y1]=body.at(-1);
    if (x0>l+.4*w || y0>t+.42*h || x1<l+.7*w || y1<t+.69*h) return;
    // A rightward peak followed by a deep leftward turn and the bottom bar.
    let peak=-Infinity;
    for (let j=start+1;j<body.length-1;j++) {
      const [x,y]=body[j];
      if (y>t+.72*h && x<l+.39*w && peak-x>.24*w && x1-x>.49*w)
        return {l,t,w,h};
      if (y>t+.23*h && y<t+.72*h && y>y0+.09*h && x>x0+.17*w)
        peak=Math.max(peak,x);
    }
  }
  const used=new Set(), out=[];
  for (let j=0;j<ordered.length;j++) {
    const first=ordered[j];
    if (used.has(first)) continue;
    const second=ordered[j+1];
    const pair=second!==undefined && !used.has(second) && candidate(first,second);
    const frame=pair || candidate(first,first);
    if (!frame) continue;
    const {l,t,w,h}=frame, symbol=pair?[first,second]:[first], upper=[], lower=[];
    // Stay near the operator in *both* drawing order and page coordinates.
    for (let k=Math.max(0,j-10);k<Math.min(ordered.length,j+12);k++) {
      const i=ordered[k];
      if (used.has(i) || symbol.includes(i) || Math.abs(i-first)>11) continue;
      const b=bounds.get(i);
      const x=((b.l+b.r)/2-l)/w, y=((b.t+b.b)/2-t)/h;
      if (x<-.30 || x>1.32 || b.r-b.l>1.46*w || b.b-b.t>.78*h) continue;
      if (b.b<t+.08*h && y>-.83 && y<-.04) upper.push(i);
      if (b.t>t+.94*h && y>1.05 && y<1.8) lower.push(i);
    }
    if (!lower.length || lower.length>8 || upper.length>6) continue;
    const bars=lower.map(i=>bounds.get(i)).filter(b=>b.r-b.l>.08*w && b.b-b.t<.31*(b.r-b.l));
    const equals=bars.some(a=>bars.some(b=> {
      const dy=Math.abs(a.t+a.b-b.t-b.b)/2;
      return dy>.04*h && dy<.34*h && Math.min(a.r,b.r)>Math.max(a.l,b.l);
    }));
    if (!equals && !upper.length) continue;
    if (!lower.some(i=>bounds.get(i).b-bounds.get(i).t>.13*h)) continue;
    out.push({symbol,upper,lower});
    for (const i of [...symbol,...upper,...lower]) used.add(i);
  }
  return out;
}
