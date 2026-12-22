// Local trajectory roles. Endpoints are inclusive. Adjacent fragments share a
// sample but never a drawn edge. Nothing here mutates the input coordinates.
const InkFragments=(()=>{
  "use strict";
  const kinds=["zh","en","math"];
  const models=new WeakMap();
  function unpack(model){
    if(!models.has(model))models.set(model,model.layers.map(layer=>{
      const bytes=atob(layer.weight);
      const w=new Float32Array(bytes.length);
      for(let i=0;i<bytes.length;i++)w[i]=(bytes.charCodeAt(i)<<24>>24)*layer.scale;
      return {...layer,w};
    }));
    return models.get(model);
  }

  function infer(profile,model){
    let {field:x,cols}=profile,channels=model.channels;
    for(const layer of unpack(model)){
      const {w,bias,dilation,kernel}=layer,n=bias.length;
      const y=new Float32Array(cols*n),pad=(kernel>>1)*dilation;
      for(let i=0;i<cols;i++){
        for(let j=0;j<n;j++){
          let val=bias[j],k=j*kernel*channels;
          for(let u=i-pad;u<=i+pad;u+=dilation,k+=channels){
            if(u<0 || u>=cols)continue;
            const offset=u*channels;
            for(let z=0;z<channels;z++)val+=w[k+z]*x[offset+z];
          }
          y[i*n+j]=n===3?val:Math.max(0,val);
        }
      }
      x=y;channels=n;
    }
    return x;
  }

  // Split on physical arc length and high curvature. A pause or a large
  // pressure change can supply an extra boundary when that signal exists.
  function slices(s,profile){
    const {unit}=profile,out=[];
    let first=0,arc=0;
    function emit(end){
      out.push({a:first,b:end,length:arc});
      first=end;arc=0;
    }
    for(let j=1;j<s.length;j++){
      const p=s[j-1],q=s[j],r=s[j+1];
      const dx=q[0]-p[0],dy=q[1]-p[1],d=Math.hypot(dx,dy);
      arc+=d;
      if(!r)break;
      const ux=r[0]-q[0],uy=r[1]-q[1];
      const corner=dx*ux+dy*uy<.45*d*Math.hypot(ux,uy);
      const pause=r[2]-q[2]>70 || (q[3]>0 && r[3]>0 && Math.abs(r[3]-q[3])>.32);
      if(arc>=.16*unit || (arc>=.04*unit && (corner||pause)))emit(j);
    }
    emit(s.length-1);
    return out;
  }

  function length(s,a,b){
    let d=0;
    for(let i=a;i<b;i++)d+=Math.hypot(s[i+1][0]-s[i][0],s[i+1][1]-s[i][1]);
    return d;
  }
  function majority(parts,strokes){
    const weights=new Map();
    for(const [id,a,b,r] of parts)weights.set(r,(weights.get(r)||0)+length(strokes[id],a,b));
    let role,score=-1;
    for(const [k,w] of weights)if(w>score){role=k;score=w;}
    return role;
  }
  function project(line,strokes){
    return line.flatMap(t=>{
      const groups=new Map();
      for(const part of t.parts||[]){
        if(!groups.has(part[0]))groups.set(part[0],[]);
        groups.get(part[0]).push(part);
      }
      return t.ids.map(i=>({ids:[i],role:groups.has(i)?majority(groups.get(i),strokes):t.role}));
    });
  }
  function expand(line){
    return line.flatMap(t=>{
      if(!t.parts?.length)return [t];
      const clusters=[];
      for(const [id,a,b,r] of t.parts){
        if(clusters.at(-1)?.role!==r)clusters.push({role:r,parts:[]});
        const parts=clusters.at(-1).parts,tail=parts.at(-1);
        if(tail && tail[0]===id && tail[2]===a)tail[2]=b;
        else parts.push([id,a,b,r]);
      }
      return clusters.map(({role,parts},j)=>({...t,role,parts,
        ids:[...new Set(parts.map(p=>p[0]))],partial:clusters.length>1,
        ...(j?{value:"…",space:false,prefix:"",suffix:"",options:[]}:{} )}));
    });
  }

  function evidence(s,span,profile,scores){
    const values=[0,0,0];
    let mass=0;
    function add(x,w){
      const pos=profile.X(x),idx=Math.floor(pos),f=pos-idx;
      for(let k=0;k<3;k++)values[k]+=w*((1-f)*scores[idx*3+k]+f*scores[(idx+1)*3+k]);
      mass+=w;
    }
    for(let i=span.a;i<span.b;i++){
      const [x,y]=s[i],[u,v]=s[i+1];
      const d=Math.hypot(u-x,v-y),n=Math.min(12,Math.max(1,Math.ceil(d/profile.unit*10)));
      for(let j=0;j<n;j++)add(x+(u-x)*(j+.5)/n,d/n);
    }
    if(!mass)add(s[span.a][0],1);
    const best=Math.max(...values);
    return values.map(v=>Math.max(-6,(v-best)/mass));
  }

  // Find the maximum-score path through one contact, allowing a change of
  // role in its interior. A short hook should not become an isolated word.
  function path(id,s,profile,scores,bonus){
    const spans=slices(s,profile),parents=[];
    let left=Infinity,right=-Infinity;
    for(const [x] of s){left=Math.min(left,x);right=Math.max(right,x);}
    const wide=right-left>.78*profile.unit;
    const penalty=wide ? .72 : 1.45;
    let prev=[0,0,0];
    for(const span of spans){
      const support=evidence(s,span,profile,scores);
      const weight=span.length/profile.unit || (spans.length===1 ? .12 : 0);
      const from=[],next=[];
      for(let k=0;k<3;k++){
        let best=k;
        for(let j=0;j<3;j++)if(prev[j]-(k===j?0:penalty)>prev[best]-(k===best?0:penalty))best=j;
        from.push(best);
        next.push(prev[best]-(k===best?0:penalty)+weight*(support[k]+bonus[k]));
      }
      parents.push(from);prev=next;
    }
    let k=prev.indexOf(Math.max(...prev));
    const runs=[];
    for(let j=spans.length-1;j>=0;j--){
      const span=spans[j];
      if(runs.at(-1)?.[3]===kinds[k])runs.at(-1)[1]=span.a;
      else runs.push([id,span.a,span.b,kinds[k]]);
      k=parents[j][k];
    }
    return runs.reverse();
  }

  // A sentence mark can occupy very little arc compared with a letter.
  // Locate its hook geometrically. Do not let a neighbouring long operator
  // outvote it solely because of the length of its pen path.
  function punctuation(line,strokes,profile){
    const {unit,mid}=profile;
    const chinese=line.filter(t=>t.box && t.box.h>.39*unit &&
      (t.role==="zh" || t.parts.every(p=>p[3]==="zh")));
    function near(x){
      // Allow whitespace before the next word, but not intervening operators.
      if(chinese.some(t=>Math.abs(t.box.x-x)<1.36*unit &&
          (t.box.l>=x-.04*unit || t.box.r<=x+.04*unit)))return true;
      const next=line.find(t=>t.box && t.box.x>x+.16*unit && t.box.h>.35*unit);
      return next && next.box.l-x<2.2*unit && chinese.includes(next);
    }
    for(const t of line){
      const b=t.box;
      if(!b || t.mathSpan || t.prefix || t.suffix)continue;
      if(b.h<.36*unit && b.w<.27*unit && b.y>mid+.04*unit && near(b.x)){
        for(const p of t.parts)p[3]="zh";
        continue;
      }
      // Look for a low, short terminal turn after a long rightward glide.
      // No assumption about point spacing, pressure or equal time intervals.
      const next=[];
      for(const part of t.parts){
        const [id,a,z,r]=part,s=strokes[id],[x,y]=s[z];
        if(r==="zh" || z!==s.length-1 || z-a<3 || b.w<.44*unit ||
           y<mid+.04*unit || !near(x)){next.push(part);continue;}
        let lo=z;
        while(lo>a && Math.abs(s[lo-1][0]-x)<.2*unit &&
              Math.abs(s[lo-1][1]-y)<.36*unit)lo--;
        let start=lo;
        while(start>a && s[start-1][0]<=s[start][0]+.025*unit &&
              s[start-1][0]>x-1.65*unit)start--;
        if(x-s[start][0]>.38*unit && lo>a && lo<z){
          // Split in the gap. A connector itself has no true script.
          let cut=lo;
          while(cut>start && x-s[cut][0]<.20*unit)cut--;
          if(cut>a){
            next.push([id,a,cut,r],[id,cut,z,"zh"]);
            continue;
          }
        }
        next.push(part);
      }
      t.parts=next;
    }
  }

  // A single compact glyph can straddle a change in the surrounding text.
  // Look for a lateral glide with ink on both sides before splitting it.
  // Measure distances along the path, independent of the device sample rate.
  function canSeparate(s,unit){
    let left=Infinity,right=-Infinity;
    for(const [x] of s){left=Math.min(left,x);right=Math.max(right,x);}
    if(right-left>=unit)return true;
    // A horizontal bar or the trailing hook of a variable is not a
    // connector. Require a change in pen direction on each side.
    let before=0,glide=0,after=0;
    for(let j=1;j<s.length;j++){
      const dx=s[j][0]-s[j-1][0],dy=s[j][1]-s[j-1][1];
      const d=Math.hypot(dx,dy);
      if(!d)continue;
      if(dx>.7*Math.abs(dy)){
        if(before>=.08*unit)glide+=dx;
      }else{
        if(glide>=.34*unit)after+=d;
        else {before+=d;glide=0;}
        if(after>=.08*unit)return true;
      }
    }
    return false;
  }
  function route(line,strokes,model){
    const ids=line.flatMap(t=>t.ids);
    const profile=model && ids.length && FragmentField.profile(strokes,ids);
    const scores=profile && infer(profile,model);
    // A shape model cannot distinguish an article from a variable on its own.
    // Preserve unambiguous spelling and prose already supported by context.
    const words=new Set();
    for(const run of InkRoles.segments(line)){
      if(run.role!=="en")continue;
      const i=line.indexOf(run.tokens[0]);
      const before=line.slice(Math.max(0,i-9),i).map(t=>t.value).join("");
      if(InkRoles.proseCue(before,run.text))
        run.tokens.forEach(t=>words.add(t));
    }
    for(const [i,t] of line.entries()){
      t.parts=[];
      const cue=t.role==="zh"?3.2:t.role==="en"?(t.word?2.4:1.6):t.role==="math"?1.3:0;
      const bonus=kinds.map(r=>r===t.role?cue:r==="en"?-2:0);
      for(const id of t.ids){
        const s=strokes[id];
        const compact=t.box && profile && t.box.w<1.45*profile.unit;
        const neighbors=[line[i-1]?.role,line[i+1]?.role];
        const supported=t.role==="zh" && neighbors.includes("zh") && !neighbors.includes("en");
        const smallMark=t.role==="zh" && t.box && profile &&
          t.box.h<.3*profile.unit && t.box.w<.23*profile.unit;
        if(!scores || (line.length===1 && compact) ||
            (words.has(t) && (compact || !canSeparate(s,profile.unit))) ||
            smallMark || (supported && compact && /[\u3400-\u9fff]/.test(t.value)) ||
            t.mathSpan || t.prefix || t.suffix){
          t.parts.push([id,0,s.length-1,t.role]);
        }else{
          t.parts.push(...path(id,s,profile,scores,bonus));
        }
      }
    }
    if(profile)punctuation(line,strokes,profile);
    for(const t of line){
      if(t.parts.length>t.ids.length){
        const groups=new Map();
        for(const p of t.parts){
          if(!groups.has(p[0]))groups.set(p[0],[]);
          groups.get(p[0]).push(p);
        }
        t.parts=Array.from(groups).flatMap(([id,parts])=>
          parts.length===1 || canSeparate(strokes[id],profile.unit) ? parts :
          [[id,0,strokes[id].length-1,majority(parts,strokes)]]);
      }
      if(t.parts.length)t.role=majority(t.parts,strokes);
    }
    return line;
  }
  return {route,project,expand,slices,infer,canSeparate};
})();
