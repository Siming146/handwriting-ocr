// Geometry shared by the training pipeline and the browser. All distances use
// canvas coordinates. The pen-up gaps carry zero mass, including in a ligature.
const FragmentField=(()=>{
  "use strict";
  const bins=10, channels=5*bins;
  function profile(strokes,ids,labels=null) {
    let left=Infinity,right=-Infinity;
    const edges=[],ys=[];
    let length=0;
    for(const id of ids){
      const s=strokes[id];
      for(let j=0;j<s.length;j++){
        const [x,y]=s[j];
        left=Math.min(left,x);right=Math.max(right,x);
        if(!j)continue;
        const a=s[j-1],dx=x-a[0],dy=y-a[1],d=Math.hypot(dx,dy);
        if(!d)continue;
        edges.push([id,a[0],a[1],dx,dy,d]);
        // Quarter points give a useful height even for sparse two-point lines.
        ys.push([y-.25*dy,d],[y-.75*dy,d]);
        length+=d;
      }
    }
    if(!length)return null;
    ys.sort((a,b)=>a[0]-b[0]);
    function height(q){
      let total=0;
      for(const [y,d] of ys)if((total+=d)>=q*length*2)return y;
      return ys.at(-1)[0];
    }
    const mid=height(.5);
    const unit=Math.max(1e-6,(height(.92)-height(.08))*1.2,(right-left)/100);
    const sx=9/unit,cols=4+Math.ceil((right-left)*sx),X=x=>1+(x-left)*sx;
    const field=new Float32Array(cols*channels);
    const target=labels ? new Float32Array(3*cols):null;
    // Integrate tangent components along actual edges, using bilinear splats
    // so that a difference in sample rate does not look like extra ink.
    for(const [id,x,y,dx,dy,d] of edges){
      const n=Math.min(192,Math.ceil(2*sx*d));
      const tx=dx/d,ty=dy/d,mass=d*sx/n;
      for(let j=0;j<n;j++){
        const a=(j+.5)/n;
        const u=X(x+a*dx),v=Math.max(0,Math.min(bins-1.001,4.5+6.5*(y+a*dy-mid)/unit));
        const i=Math.floor(u),b=Math.floor(v);
        for(let r=i;r<=i+1;r++){
          const m=mass*(1-Math.abs(r-u));
          if(labels && labels[id]>=0)target[3*r+labels[id]]+=m;
          for(let h=b;h<=b+1;h++){
            const w=m*(1-Math.abs(h-v)),k=r*channels+5*h;
            field[k]+=w; field[k+1]+=tx*w;field[k+2]+=ty*w;
            field[k+3]+=tx*tx*w;field[k+4]+=tx*ty*w;
          }
        }
      }
    }
    for(let k=0;k<field.length;k+=5){
      const m=1/Math.sqrt(1+field[k]);
      for(let i=0;i<5;i++)field[k+i]*=m;
    }
    return {field,cols,unit,mid,X,target};
  }
  return {profile,channels};
})();
