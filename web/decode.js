"use strict";
// The decoder accepts arrays of point sequences, with one array per pen-down.
// No DOM, canvas pixels or transcription metadata are accessible to it.
const InkEngine = (() => {
  const rawCache=new WeakMap(), templates=new Map();
  const names={
    mu:"μ",nu:"ν",sigma:"σ",Sigma:"Σ",alpha:"α",beta:"β",gamma:"γ",delta:"δ",
    epsilon:"ε",varepsilon:"ε",zeta:"ζ",eta:"η",theta:"θ",vartheta:"ϑ",iota:"ι",kappa:"κ",lambda:"λ",
    xi:"ξ",pi:"π",rho:"ρ",tau:"τ",upsilon:"υ",phi:"ϕ",varphi:"φ",chi:"χ",psi:"ψ",omega:"ω",
    Gamma:"Γ",Delta:"Δ",Theta:"Θ",Lambda:"Λ",Xi:"Ξ",Pi:"Π",Omega:"Ω",Phi:"Φ",Psi:"Ψ",
    int:"∫",iint:"∬",oint:"∮",in:"∈",notin:"∉",ni:"∋",subset:"⊂",subseteq:"⊆",supset:"⊃",
    supseteq:"⊇",cup:"∪",cap:"∩",bigcap:"⋂",bigcup:"⋃",forall:"∀",exists:"∃",partial:"∂",
    sum:"∑",prod:"∏",infty:"∞",approx:"≈",equiv:"≡",le:"≤",ge:"≥",ne:"≠",emptyset:"∅",
    times:"×",div:"÷",pm:"±",mp:"∓",rightarrow:"→",leftarrow:"←",Rightarrow:"⇒",leftrightarrow:"↔",
    cdot:"·",bullet:"•",circ:"∘",prime:"′",sqrt:"√",vee:"∨",wedge:"∧",sim:"∼",frac:"−",
    overline:"−",underline:"−",dot:"·",backslash:"\\",angle:"∠",approximate:"≈",hat:"^",tilde:"~",
    nabla:"∇",perp:"⊥","{":"{","}":"}",neg:"¬",propto:"∝",Leftrightarrow:"⇔",
    leq:"≤",geq:"≥",neq:"≠",lt:"<",gt:">",ldots:"…",log:"log",sin:"sin",cos:"cos",lim:"lim",tan:"tan"
  };
  function glyph(s) {
    if(s==="-")return "−";
    const key=s.replace(/^\\/,"");
    const bb=key.match(/^mathbb\{(.)\}$/);
    if(bb)return ({R:"ℝ",N:"ℕ",Z:"ℤ",Q:"ℚ",C:"ℂ",E:"𝔼",P:"ℙ"})[bb[1]]||bb[1];
    return names[key]||s;
  }
  function box(strokes) {
    let l=Infinity,r=-Infinity,t=Infinity,b=-Infinity;
    for(const s of strokes)for(const [x,y] of s){
      if(x<l)l=x;if(x>r)r=x;if(y<t)t=y;if(y>b)b=y;
    }
    return {l,r,t,b,x:(l+r)*.5,y:(t+b)*.5,w:r-l,h:b-t,size:Math.max(r-l,b-t)};
  }
  function quantile(numbers,q) {
    const a=numbers.filter(v=>v>0).sort((a,b)=>a-b);
    return a[Math.floor((a.length-1)*q)]||1;
  }
  function rows(boxes) {
    const unit=quantile(boxes.map(b=>b.size),.7);
    const sorted=boxes.map((b,i)=>({...b,i})).sort((a,b)=>a.y-b.y);
    const lines=[];
    for(const p of sorted){
      let row=lines.at(-1);
      if(!row || p.y-row.center>Math.max(.94*unit,.53*p.h,.48*row.height) &&
         !(p.t<row.base && p.b>row.top && p.y-row.center<1.17*unit)){
        row={ids:[],center:p.y,height:0,base:p.b,top:p.t};
        lines.push(row);
      }
      row.ids.push(p.i); row.center+=(p.y-row.center)/row.ids.length;
      row.height=Math.max(row.height,p.h);row.base=Math.max(row.base,p.b);row.top=Math.min(row.top,p.t);
    }
    return lines.map(r=>r.ids.sort((a,b)=>a-b));
  }

  function five(s) {
    const ds=[0], result=[];
    for(let i=1;i<s.length;i++)
      ds.push(ds.at(-1)+Math.hypot(s[i][0]-s[i-1][0],s[i][1]-s[i-1][1]));
    for(let i=0,j=1;i<5;i++){
      const d=ds.at(-1)*i/4;
      while(j<s.length-1 && ds[j]<d)j++;
      const a=s[j-1],b=s[j]||a,k=(d-ds[j-1])/((ds[j]-ds[j-1])||1);
      result.push([a[0]+k*(b[0]-a[0]),a[1]+k*(b[1]-a[1])]);
    }
    return result;
  }
  function hanzi(ink) {
    const n=ink.length;
    if(!INK_DATA.hanzi[n])return [];
    if(!templates.has(n)){
      const [labels,data]=INK_DATA.hanzi[n];
      templates.set(n,[labels,Uint8Array.from(atob(data),c=>c.charCodeAt(0))]);
    }
    const [labels,data]=templates.get(n), samples=ink.map(five), b=box(samples);
    const a=[], scale=250/(b.size||1);
    for(const s of samples)for(const [x,y] of s)a.push(127+(x-b.x)*scale,127+(y-b.y)*scale);
    const ranks=[];
    for(let i=0;i<labels.length;i++){
      let loss=0;
      const k=i*a.length;
      for(let j=0;j<a.length;j++)loss+=(a[j]-data[k+j])**2;
      ranks.push([labels[i],Math.sqrt(loss/a.length)/250]);
    }
    return ranks.sort((a,b)=>a[1]-b[1]).slice(0,4);
  }
  // Separate clusters that share horizontal space. Try Chinese templates on whole
  // characters before the mathematical pair model splits them into radicals.
  function clusters(ids,boxes,unit) {
    const blocks=[];
    for(const i of [...ids].sort((a,b)=>boxes[a].l-boxes[b].l)){
      const p=boxes[i];
      let last=blocks.at(-1);
      if(!last||p.l-last.r>.055*unit) {
        last={ids:[],r:p.r};
        blocks.push(last);
      }
      last.ids.push(i);last.r=Math.max(last.r,p.r);
    }
    return blocks.map(b=>b.ids.sort((a,b)=>a-b));
  }
  const horizontal=b=>b.w>0&&b.h<.19*b.w;
  const vertical=b=>b.h>0&&b.w<.17*b.h;
  function rank(ink) {
    const previous=rawCache.get(ink[0]);
    if(previous && previous.ink.length===ink.length && ink.every((s,i)=>s===previous.ink[i]))return previous.result;
    const result=predictInk(ink).map(([key,v])=>[glyph(key),v]);
    rawCache.set(ink[0],{ink,result});
    return result;
  }
  function classify(ids,strokes,boxes,unit,mode,cjk) {
    const ink=ids.map(i=>strokes[i]), b=box(ink), pieces=ids.map(i=>boxes[i]);
    const raw=rank(ink), choices=raw.map(r=>r[0]);
    let [value,score]=raw[0], role="unknown", cross=false;
    const bars=pieces.length<=3 && pieces.every(horizontal);
    if(bars){
      value=["","−","=","≡"][pieces.length];score=1;
      choices.unshift(value,["","一","二","三"][pieces.length]);
    } else if(pieces.length===1 && vertical(b)){
      choices.unshift("1","l","|"); if(["|","·","/","I","l"].includes(value))value="1";
    } else if(pieces.length===2 && pieces.some(horizontal) && pieces.some(vertical) &&
              Math.abs(pieces[0].x-pieces[1].x)<.24*b.w && Math.abs(pieces[0].y-pieces[1].y)<.22*b.h){
      value="+";score=1;cross=true;choices.unshift("+","十");
    } else if(b.size<.1*unit && ink.length===1){
      value="·";choices.unshift("·",".","。");
    }
    if(cjk?.length) {
      const [han,dist]=cjk[0];
      if(!bars && !cross && mode!=="math" && (dist<.081||pieces.length>=4&&dist<.125||pieces.length>=6&&dist<.155)){
        value=han;role="text";
      }
      choices.push(...cjk.map(p=>p[0]));
    }
    if(value==="×" || value==="x")choices.push("x","×");
    if(["∈","ε","E"].includes(value))choices.push("∈","ε","E");
    if(["∫","S","s"].includes(value))choices.push("∫","S","s");
    if(/^[a-z]$/i.test(value))choices.push(value.toLowerCase(),value.toUpperCase());
    return {ids,value,role,options:[...new Set([value,...choices])],score,box:b,raw,bars,cross};
  }
  function shapeChoice(indices,strokes,boxes,unit,mode,candidates,paired=false) {
    const ink=indices.map(i=>strokes[i]);
    const ordered=hanzi(ink);
    const token=classify(indices,strokes,boxes,unit,mode,ordered);
    if(!candidates.length)return token;
    const [best,similarity]=candidates[0];
    const single=mode==="single";
    const exact=ordered.length && ordered[0][1]<(single ? .072 : .10);
    if(!exact && (!single || (indices.length>=3 && similarity>=.56)) &&
        (paired || token.role!=="text" || similarity>=.56 || ordered[0][1]>.105)){
      token.value=best;token.role="text";
    }
    token.options=[...new Set([token.value,...candidates.map(c=>c[0]),...token.options])];
    return token;
  }

  // Compare entire characters before choosing a radical or handing strokes to
  // the math grouper. Adjacent Chinese ink provides support for weaker shapes.
  function chineseSpans(blocks,strokes,boxes,unit) {
    const spans=new Map();
    if(!INK_DATA.shape)return spans;
    const protectedBlocks=new Set();
    for(const [j,block] of blocks.entries()){
      if(block.length<2 || block.length>3)continue;
      const [symbol,confidence]=rank(block.map(i=>strokes[i]))[0];
      if(confidence>.50 && operator(symbol))protectedBlocks.add(j);
    }
    const pool=[];
    for(let i=0;i<blocks.length;i++){
      const group=[];
      let gap=0,right=-Infinity;
      for(let j=i;j<blocks.length && j<=i+2;j++){
        if(protectedBlocks.has(j))break;
        const p=box(blocks[j].map(id=>strokes[id]));
        if(group.length)gap=Math.max(gap,p.l-right);
        right=p.r;
        group.push(...blocks[j]);
        if(group.length>25)break;
        if(group.length<2 || j>i && group.length<4 || j>i+1 && group.length<6)continue;
        const ids=group.slice().sort((a,b)=>a-b),area=box(ids.map(id=>strokes[id]));
        const {h,w}=area;
        if(h<.72*unit || h>2.6*unit || w<.55*h || w>1.37*h || gap>.245*h)continue;
        // Don't swallow an adjacent equality (including a crossed equality).
        if(j>i && blocks[j].length<=3 && blocks[j].filter(id=>horizontal(boxes[id])).length>=2)continue;
        const ink=ids.map(id=>strokes[id]);
        const guesses=HanShape.rank(ink);
        if(!guesses.length)continue;
        if(ids.length===2){
          const ref=hanzi(ink)[0];
          if(!ref || ref[1]>.18 || !guesses.some(([c])=>c===ref[0]))continue;
          guesses.find(([c])=>c===ref[0])[1]+=.055;
          guesses.sort((a,b)=>b[1]-a[1]);
        }
        const score=guesses[0][1], margin=score-guesses[1][1];
        const strength=score+.25*Math.min(.12,margin)-.14*Math.abs(Math.log(w/h))+
                       (j>i ? .035 : 0);
        pool.push({i,j,ids,area,guesses,strength});
      }
    }
    HanShape.rerank(pool);
    const anchors=pool.filter(p=>p.ids.length>=4 && p.strength>=(p.paired ? .50 : .535));
    if(!anchors.length)return spans;
    const supported=p=>anchors.some(q=>{
      if(p.i<=q.j && p.j>=q.i)return false;
      const s=Math.max(p.area.h,q.area.h);
      return Math.abs(p.area.y-q.area.y)<.42*s && Math.abs(p.area.x-q.area.x)<2.6*s &&
        Math.min(p.area.h,q.area.h)>.60*s;
    });
    const used=new Set();
    for(const p of pool.sort((a,b)=>b.strength-a.strength)){
      if(p.ids.some(id=>used.has(id)))continue;
      if(p.ids.length<4){
        if(p.strength<.50 || (!p.paired && (p.ids.length<3 || p.strength<.55)))continue;
        // Parallel bars of a norm and high-confidence relation signs are
        // especially easy to swallow when nearby words support a Chinese guess.
        const pieces=p.ids.map(i=>boxes[i]);
        if(pieces.filter(b=>b.w<.36*b.h && b.h>.60*p.area.h).length>=2 && !p.paired)continue;
      }
      if(p.strength<.455 || !supported(p) && (p.ids.length<5 || p.strength<.60))continue;
      spans.set(p.i,p);
      for(const id of p.ids)used.add(id);
    }
    return spans;
  }
  function split(ids,strokes,boxes,mode,unit) {
    const out=[], reserved=new Set();
    // Three tiny strokes can form a single logic symbol. Keep them together
    // before punctuation and vertical clustering consume one or two dots.
    for(let i=0;i+2<ids.length;i++) {
      const dots=ids.slice(i,i+3);
      if(dots.some(id=>boxes[id].size>.29*unit))continue;
      const [a,b,c]=dots.map(id=>boxes[id]).sort((p,q)=>p.x-q.x);
      const width=c.x-a.x, rise=(a.y+c.y)*.5-b.y;
      if(width<.33*unit || width>1.5*unit || Math.abs(rise)<.48*width ||
         Math.abs(rise)>1.75*width || Math.abs(b.x-(a.x+c.x)*.5)>.25*width ||
         Math.abs(a.y-c.y)>.24*width)continue;
      const token=classify(dots,strokes,boxes,unit,"math");
      token.value=rise>0?"∴":"∵";
      token.options=[token.value, ...token.options];
      token.role="math";token.mathSpan=true;
      out.push(token);
      for(const id of dots)reserved.add(id);
      i+=2;
    }
    const blocks=clusters(ids.filter(id=>!reserved.has(id)),boxes,unit);
    const spans=mode==="mixed"?chineseSpans(blocks,strokes,boxes,unit):new Map();
    for(let j=0;j<blocks.length;j++){
      const indices=blocks[j];
      const ink=indices.map(i=>strokes[i]), b=box(ink);
      const bars=indices.length<=3&&indices.every(i=>horizontal(boxes[i]))&&
        indices.every(i=>boxes[i].w>.54*b.w)&&b.h<1.32*b.w;
      let token=null;
      // A horizontal gap can split a left or right radical from its character.
      // Only join neighbouring clusters with a strong whole-character match.
      if(spans.has(j)){
        const span=spans.get(j);
        token=shapeChoice(span.ids,strokes,boxes,unit,mode,span.guesses,span.paired);
        j=span.j;
      }else if(mode==="mixed"&&indices.length>=2){
        let best=.092,extra=0;
        for(let n=1;n<=2 && j+n<blocks.length;n++){
          if(spans.has(j+n))break;
          const joined=blocks.slice(j,j+n+1).flat().sort((a,b)=>a-b);
          const all=joined.map(i=>strokes[i]), region=box(all);
          if(joined.length>24 || region.w>1.38*region.h)break;
          if(joined.length<5)continue;
          const candidates=hanzi(all);
          if(candidates.length && candidates[0][1]<best) {
            token=classify(joined,strokes,boxes,unit,mode,candidates);
            best=candidates[0][1];extra=n;
          }
        }
        j+=extra;
      }
      if(!token && bars && indices.length>1)
        token=classify(indices,strokes,boxes,unit,mode);
      else if(!token && mode!=="math" && indices.length>=3 && indices.length<=24 &&
              b.w<1.55*b.h && b.h<2.1*b.w) {
        const han=hanzi(ink);
        if(han.length && han[0][1]<.16){
          const candidate=classify(indices,strokes,boxes,unit,mode,han);
          if(candidate.role==="text")token=candidate;
        }
      }
      if(token){
        out.push(token);
        for(const id of token.ids)reserved.add(id);
      }
    }
    const rest=ids.filter(i=>!reserved.has(i));
    if(rest.length){
      for(const group of groupInk(rest.map(i=>strokes[i]))) {
        const idx=group.map(i=>rest[i]);
        // The math grouper sometimes joins adjacent letters into one symbol.
        // Require a real gap and two plausible full-height letters to separate them.
        if(mode==="mixed" && idx.length>=2 && ids.length>idx.length && !idx.every(i=>horizontal(boxes[i]))){
          const parts=clusters(idx,boxes,unit);
          if(parts.length===2){
            const ink=parts.map(g=>g.map(i=>strokes[i]));
            const [a,b]=ink.map(box);
            if(b.l-a.r>.09*unit && Math.min(a.h,b.h)>.48*unit &&
                Math.abs(a.b-b.b)<.32*unit && Math.max(a.w,b.w)<1.3*unit &&
                ink.every(ss=>rank(ss).some(([v,s])=>/^[a-z]$/i.test(v)&&s>.22))){
              for(const ids of parts)out.push(classify(ids,strokes,boxes,unit,mode));
              continue;
            }
          }
        }
        const han=mode==="mixed" && idx.length>=2?hanzi(idx.map(i=>strokes[i])):null;
        out.push(classify(idx,strokes,boxes,unit,mode,han));
      }
    }
    return out.sort((a,b)=>a.box.x-b.box.x);
  }
  const isHan=s=>/^[\u3400-\u9fff]$/.test(s);
  const ascii=s=>/^[a-z]$/i.test(s);
  const numeric=s=>/^[0-9]$/.test(s);
  const lexicon=("let then be any for all real bounded set if and or is the of in on "+
    "where positive negative number take now suppose finite odd even continuous function "+
    "measurable measure sequence variable constant proof assume such that limit theorem "+
    "almost every everywhere exists there hence with find show letter write type spell "+
    "an integral has are to as by from we have this implies denote denotes closed open "+
    "converges with respect example use here true false point space interval read book").split(" ");
  function prose(tokens) {
    if(!tokens.some(t=>t.space))return;
    const words=[];
    for(const t of tokens){
      if(!words.length||t.space)words.push([]);
      words.at(-1).push(t);
    }
    const matched=[];
    for(const word of words){
      if(word.length<2||word.some(t=>isHan(t.value)))continue;
      let best=Infinity,match=null;
      for(const name of lexicon){
        if(name.length!==word.length)continue;
        const ranks=word.map((t,i)=>t.options.findIndex(c=>c.toLowerCase()===name[i]));
        if(ranks.some(i=>i<0))continue;
        const score=ranks.reduce((a,b)=>a+b,0);
        if(score<best && score<=word.length*1.5){
          match=name;best=score;
        }
      }
      if(match)matched.push([word,match,best]);
    }
    for(const [word,name,score] of matched){
      if(matched.length<2&&score>0)continue;
      word.forEach((t,i)=>{
        t.value=i===0 && t.value===name[0].toUpperCase()?t.value:name[i];
        t.role="text";t.word=true;
      });
    }
  }
  const operator=s=>/^[+−=×÷<>≤≥→∈∉≡∫∑∏∂∞⊂⊆⊇∩∪≠≈∀∃√±∅∇]$/.test(s);
  function refine(tokens,strokes,mode){
    if(!INK_DATA.context||tokens.length<2)return;
    let segment=[];
    function flush(){
      const part=segment;segment=[];
      if(part.length<2)return;
      const math=mode==="math" || part.some(t=>operator(t.value)||numeric(t.value) || /[()∑∫]/.test(t.value));
      if(!math)return;
      const ids=part.flatMap(t=>t.ids).sort((a,b)=>a-b), ink=ids.map(i=>strokes[i]);
      for(const t of part){
        if(t.bars||t.cross||t.value==="·"||t.mathSpan)continue;
        const candidates=predictContext(ink,t.ids.map(i=>ids.indexOf(i)));
        if(!candidates?.length)continue;
        const best=glyph(candidates[0][0]), prob=candidates[0][1];
        const same=t.value===best, supported=t.raw.some(([key])=>key===best);
        // The line model only covers 75 classes. Keep convincing out-of-vocabulary ink.
        const protectedGlyph=/^(?:[E-Z]|∉|∈|∪|∩|⊆|∅|ℝ|μ|ν|σ|ε|δ|λ|Ω|∫|∑|∃|∀)$/.test(t.value)
          && !(prob>.9 && (numeric(best) || best.toUpperCase()===t.value) && t.value!=="E");
        if(!same&&!protectedGlyph && (prob>.82 || supported&&prob>.35 || t.score<.36&&prob>.57))t.value=best;
        t.options=[...new Set([t.value,...t.options,...candidates.slice(0,3).map(c=>glyph(c[0]))])];
        if(prob>.7||same)t.role="math";
      }
    }
    for(const t of tokens){
      if(t.word||isHan(t.value)){flush();continue;}
      segment.push(t);
    }
    flush();
  }
  function context(tokens,mode,unit,strokes) {
    tokens.forEach((t,j)=>{t.space=j>0&&t.box.l-tokens[j-1].box.r>.41*unit;});
    if(mode==="mixed"){
      for(const [i,t] of tokens.entries()){
        const [latin,score]=t.raw[0];
        const before=tokens.slice(Math.max(0,i-6),i).map(p=>p.value).join("");
        if((t.value==="×"||t.value==="χ") && t.options.includes("×") &&
           /(?:字母|大写|小写|letter|let|设|若|令|变量)$/i.test(before)){
          t.value="x";t.options=[...new Set(["x",...t.options])];
        }
        if(isHan(t.value) && ascii(latin) && score>.60 &&
           (t.space||tokens[i+1]?.space||operator(tokens[i-1]?.value))){
          t.value=latin;t.role="unknown";
        }
      }
      prose(tokens);
      // Protect likely prose from the formula recognizer before refining symbols.
      const route=InkRoles.classify(tokens);
      tokens.forEach((t,i)=>{if(route[i]==="en")t.word=true;});
    }
    // A pair of crossing pen strokes is also a common Chinese numeral.
    for(let i=0;i<tokens.length;i++){
      const t=tokens[i],p=tokens[i-1],q=tokens[i+1];
      if(t.value==="十" && t.options.includes("+") && (p||q) &&
         !isHan(p?.value) && !isHan(q?.value) && !p?.word && !q?.word){
        t.value="+";t.role="math";
      }
    }
    refine(tokens,strokes,mode);
    const integral=tokens.some(t=>t.value==="∫");
    const arithmetic=tokens.some(t=>numeric(t.value)) && tokens.some(t=>/^[-−=+÷×]$/.test(t.value));
    for(let j=0;j<tokens.length;j++) {
      const t=tokens[j],p=tokens[j-1],q=tokens[j+1], a=p?.value||"",b=q?.value||"";
      if(t.word)continue;
      if(t.cross && mode!=="math" && (isHan(a)||isHan(b)) &&
         (!a||isHan(a))&&(!b||isHan(b))){
        t.value="十";t.role="text";
      }
      if(arithmetic && operator(a) && (operator(b)||!q) && /^[zZOS]$/.test(t.value)){
        const digit=t.raw.slice(0,2).find(([s,v])=>numeric(s)&&v>t.score*.5);
        if(digit)t.value=digit[0];
      }
      if(t.bars&&mode!=="math" && (isHan(a)||isHan(b)) && (!a||isHan(a))&&(!b||isHan(b))){
        t.value=({"−":"一","=":"二","≡":"三"})[t.value];t.role="text";
      }
      if(p&&q && (ascii(a)||a==="×"||a==="χ") && ascii(b) && t.raw.some(([s])=>s==="∈") && ["ε","∈","⊂"].includes(t.value)){
        t.value="∈";
        if((a==="×"||a==="χ") && p.options.includes("×"))p.value="x";
      }
      if(tokens.length>1 && ["×","X"].includes(t.value) && t.options.includes("×") &&
         (!p || operator(a)||operator(b)||a==="d"||a==="(") && !numeric(a))t.value="x";
      if(integral && a==="∫" && t.value==="∨" && t.options.includes("v"))t.value="v";
      if(t.value==="x" && numeric(a)&&numeric(b))t.value="×";
      if(!arithmetic && t.value==="1" && t.options.includes("l") && ascii(a) && ascii(b))t.value="l";
      if(mode==="math" || integral && !isHan(t.value) && (t.value==="·" || a==="d" || t.value==="d"))t.role="math";
      else if(isHan(t.value))t.role="text";
      else if(operator(t.value)&&tokens.length>1)t.role="math";
    }
    return tokens;
  }
  function readRow(ids,strokes,boxes,mode,unit) {
    const sums=findSums(strokes,ids);
    if(!sums.length)return context(split(ids,strokes,boxes,mode,unit),mode,unit,strokes);
    const claimed=new Set(sums.flatMap(s=>s.symbol.concat(s.lower,s.upper)));
    const body=split(ids.filter(i=>!claimed.has(i)),strokes,boxes,mode,unit);
    const limits=new Map();
    for(const {symbol,lower,upper} of sums) {
      const token=classify(symbol,strokes,boxes,unit,"math");
      token.value="∑";token.role="math";
      token.options=[...new Set(["∑","Σ",...token.options])];
      const suffix=[];
      for(const [part,marker] of [[lower,"_"],[upper,"^"]]){
        if(!part.length)continue;
        const size=quantile(part.map(i=>boxes[i].size),.7);
        const expr=context(split(part,strokes,boxes,"math",size),"math",size,strokes);
        if(!expr.length)continue;
        expr[0].prefix=marker+"{";
        expr.at(-1).suffix="}";
        suffix.push(...expr);
      }
      limits.set(token,suffix);
      body.push(token);
    }
    context(body.sort((a,b)=>a.box.x-b.box.x),mode,unit,strokes);
    return body.flatMap(t=>{
      if(!limits.has(t))return [t];
      t.value="∑";t.role="math";
      return [t,...limits.get(t)];
    });
  }
  function decode(strokes,mode,oneLine){
    if(!strokes.length)return [];
    const boxes=strokes.map(s=>box([s])), unit=quantile(boxes.map(b=>b.size),.7);
    if(mode==="single"){
      const idx=boxes.map((_,i)=>i);
      return [[shapeChoice(idx,strokes,boxes,unit,mode,INK_DATA.shape?HanShape.rank(strokes):[])]];
    }
    const all=boxes.map((_,i)=>i);
    if(oneLine)return [readRow(all,strokes,boxes,mode,unit)];
    // Treat limits as part of the operator during line detection, retaining
    // the original coordinates for actual recognition of each small glyph.
    const rowBoxes=boxes.slice();
    for(const {symbol,upper,lower} of findSums(strokes,all)) {
      const op=box(symbol.map(i=>strokes[i]));
      for(const i of [...symbol,...upper,...lower])rowBoxes[i]=op;
    }
    const lines=rows(rowBoxes);
    return lines.map(ids=>readRow(ids,strokes,boxes,mode,unit));
  }
  function read(strokes,mode="mixed",oneLine=false){
    const local=mode==="mixed";
    if(mode==="classic")mode="mixed";
    const lines=decode(strokes,mode,oneLine);
    for(const tokens of lines){
      if(mode==="mixed") {
        const roles=InkRoles.classify(tokens);
        tokens.forEach((t,i)=>{t.role=roles[i];});
        if(local)InkFragments.route(tokens,strokes,INK_DATA.fragments);
      }else if(mode==="single" && tokens[0].role==="text")tokens[0].role="zh";
    }
    return lines;
  }
  return {read};
})();
