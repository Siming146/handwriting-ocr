// Match Chinese ink by the positions and tangents of pen-down segments.
// The field is independent of stroke order and never draws pen-up links.
const HanShape = (() => {
  "use strict";
  let layers, frequencies, wordPairs;

  function unpack(block) {
    const bytes = Uint8Array.from(atob(block.data), c => c.charCodeAt(0));
    const raw = new Int8Array(bytes.buffer);
    const scale = new DataView(Uint8Array.from(atob(block.scales), c => c.charCodeAt(0)).buffer);
    const w = new Float32Array(raw.length);
    for(let i=0; i<raw.length; ++i)w[i]=raw[i]*scale.getFloat32(4*Math.floor(i/block.width),true);
    return w;
  }

  function project(x,w,relu=false) {
    const y=new Float32Array(w.length/x.length);
    for(let j=0,k=0;j<y.length;++j) {
      let s=0;
      for(let i=0;i<x.length;++i)s+=x[i]*w[k++];
      y[j]=relu?Math.max(0,s):s;
    }
    return y;
  }

  function field(ink) {
    let l=Infinity,r=-Infinity,t=Infinity,b=-Infinity;
    for(const stroke of ink)for(const [x,y] of stroke) {
      l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
    }
    const side=Math.max(1e-6,r-l,b-t),cx=(l+r)*.5,cy=(t+b)*.5;
    const sx=6.8/(.75*(r-l)+.25*side),sy=6.8/(.75*(b-t)+.25*side);
    const cells=new Float32Array(256);
    for(const stroke of ink) {
      let x=(stroke[0][0]-cx)*sx+3.5,y=(stroke[0][1]-cy)*sy+3.5;
      for(let i=1;i<stroke.length;++i) {
        const x2=(stroke[i][0]-cx)*sx+3.5, y2=(stroke[i][1]-cy)*sy+3.5;
        const dx=x2-x,dy=y2-y,len=Math.sqrt(dx*dx+dy*dy);
        // Skip sampling jitter, keeping corners and the end of each stroke.
        if(!len || (len<.13 && i<stroke.length-1))continue;
        const u=dx/len,v=dy/len;
        const steps=Math.ceil(4*len),weight=len/steps;
        const channel=[u,(u+v)*Math.SQRT1_2,v,(u-v)*Math.SQRT1_2].map(a=>a**6*weight);
        for(let j=0;j<steps;j++) {
          const f=(j+.5)/steps,px=x+dx*f,py=y+dy*f;
          const ix=Math.floor(px),iy=Math.floor(py),a=px-ix,c=py-iy;
          const off=(iy*8+ix)*4;
          for(let k=0;k<4;k++) {
            const q=channel[k];
            cells[off+k]+=q*(1-a)*(1-c);
            cells[off+k+4]+=q*a*(1-c);
            cells[off+k+32]+=q*(1-a)*c;
            cells[off+k+36]+=q*a*c;
          }
        }
        x=x2;y=y2;
      }
    }
    for(let i=0;i<cells.length;i++)cells[i]=Math.sqrt(cells[i]);
    return cells;
  }

  function rank(ink) {
    if(!INK_DATA.shape)return [];
    layers ||= INK_DATA.shape.layers.map(unpack);
    const z=project(project(field(ink),layers[0],true),layers[1]);
    let norm=0;
    for(const v of z)norm+=v*v;
    if(!norm)return [];
    const scale=1/Math.sqrt(norm), scores=project(z,layers[2]);
    const top=[];
    for(let i=0;i<scores.length;++i) {
      const score=scores[i]*scale;
      if(top.length===5 && score<=top[4][1])continue;
      let j=top.length;
      while(j>0 && score>top[j-1][1])j--;
      top.splice(j,0,[INK_DATA.shape.labels[i],score]);
      if(top.length>5)top.pop();
    }
    return top;
  }

  function rerank(pool) {
    if(!INK_DATA.prior)return;
    if(!frequencies) {
      frequencies=new Map();
      const {freq,pairs}=INK_DATA.prior;
      for(let i=0;i<freq.length;++i)frequencies.set(INK_DATA.shape.labels[i],freq.charCodeAt(i)-65);
      wordPairs=new Set();
      for(let j=0;j<pairs.length;j+=2)wordPairs.add(pairs.slice(j,j+2));
    }
    for(const p of pool) {
      p.adjusted=p.guesses.map(([c,s])=>{
        const bias=Math.max(-.024,Math.min(.024,.008*(frequencies.get(c)-9)));
        return {c,s,score:s+bias,bonus:0};
      });
    }
    for(const a of pool)for(const b of pool) {
      if(a.j+1!==b.i || a.ids.length+b.ids.length<7)continue;
      const h=Math.max(a.area.h,b.area.h);
      if(Math.abs(a.area.y-b.area.y)>.35*h || Math.min(a.area.h,b.area.h)<.57*h ||
         b.area.l-a.area.r>.68*h)continue;
      for(const x of a.adjusted)for(const y of b.adjusted) {
        if(x.s<.39 || y.s<.39 || !wordPairs.has(x.c+y.c))continue;
        const delta=Math.max(0,.092-Math.max(0,a.guesses[0][1]-x.s)*.4-Math.max(0,b.guesses[0][1]-y.s)*.4);
        x.bonus=Math.max(x.bonus,delta);
        y.bonus=Math.max(y.bonus,delta);
      }
    }
    for(const p of pool) {
      p.adjusted.sort((x,y)=>y.score+y.bonus-x.score-x.bonus);
      const top=p.adjusted[0];
      p.strength+=top.score+top.bonus-p.guesses[0][1];
      p.guesses=p.adjusted.map(({c,s})=>[c,s]);
      p.paired=top.bonus>0;
    }
  }
  return {rank,rerank};
})();
