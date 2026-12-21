// Small optional continuous-formula model. It uses the same ordered traces as
// stroke-model.js and augments each symbol with geometry from its current row.
(() => {
  "use strict";
  function median(a) {
    if (!a.length) return 1;
    a.sort((x,y) => x-y);
    const mid = a.length >> 1;
    return a.length % 2 ? a[mid] : (a[mid-1]+a[mid])/2;
  }
  function box(stroke) {
    let a=Infinity, b=Infinity, c=-Infinity, d=-Infinity;
    for (const [x,y] of stroke) {
      a=Math.min(a,x); b=Math.min(b,y); c=Math.max(c,x); d=Math.max(d,y);
    }
    return [a,b,c,d];
  }
  function extra(strokes, ids) {
    const bounds=strokes.map(box);
    const unit=median(bounds.map(([a,b,c,d])=>Math.max(c-a,d-b)).filter(v=>v>0));
    const axis=median(bounds.map(([a,b,c,d])=>(b+d)/2));
    const parts=ids.map(i=>bounds[i]);
    const l=Math.min(...parts.map(b=>b[0])), t=Math.min(...parts.map(b=>b[1]));
    const r=Math.max(...parts.map(b=>b[2])), b=Math.max(...parts.map(b=>b[3]));
    const w=r-l, h=b-t, x=(l+r)/2, y=(t+b)/2;
    const size=Math.max(w,h), scale=Math.max(size,.01*unit);
    const first=ids[0], last=ids[ids.length-1];
    const out=[w/unit,h/unit,(y-axis)/unit,w/scale,h/scale,size/unit,
               +(first===0),+(last===bounds.length-1)];
    for (const i of [first-1,last+1]) {
      if (!bounds[i]) {
        out.push(0,0,0,0);
        continue;
      }
      const [a,b,c,d]=bounds[i];
      out.push(((a+c)/2-x)/unit,((b+d)/2-y)/unit,(c-a)/unit,(d-b)/unit);
    }
    return out.map(v=>Math.max(-4,Math.min(v,4)));
  }
  function unpack({data,scales}) {
    const raw=atob(data), w=new Float32Array(raw.length);
    for (let i=0;i<w.length;i++) {
      const code=raw.charCodeAt(i);
      w[i]=(code<128 ? code : code-256)*scales[i%scales.length];
    }
    return w;
  }
  function dense(x,w,bias) {
    const out=Float64Array.from(bias);
    for (let i=0;i<x.length;i++) {
      const v=x[i];
      if (!v) continue;
      const offset=i*out.length;
      for (let j=0;j<out.length;j++) out[j]+=v*w[offset+j];
    }
    return out;
  }
  let model;
  globalThis.predictContext=function(strokes, indices) {
    const data=INK_DATA.context;
    if (!data || !indices.length) return null;
    if (!model) model={w1:unpack(data.w1),w2:unpack(data.w2)};
    const ids=[...indices].sort((a,b)=>a-b);
    const f=inkDescriptor(ids.map(i=>strokes[i])).concat(extra(strokes,ids));
    const x=f.map((v,i)=>Math.max(-5,Math.min(5,(v-data.center[i])*data.inverse[i])));
    const h=dense(x,model.w1,data.b1).map(v=>Math.max(0,v));
    const logits=dense(h,model.w2,data.b2);
    const high=Math.max(...logits);
    const e=logits.map(v=>Math.exp(v-high));
    const sum=e.reduce((a,b)=>a+b,0);
    return data.classes.map((key,i)=>[key,e[i]/sum]).sort((a,b)=>b[1]-a[1]).slice(0,5);
  };
})();
