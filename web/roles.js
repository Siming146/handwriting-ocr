// Line-local routing, independent of transcription edits and reference labels.
// Scores from the symbol classifier describe shape, not how a mark is used.
const InkRoles=(()=>{
  "use strict";
  const han=s=>/[\u3400-\u9fff]/u.test(s);
  const latin=s=>/^[A-Za-z]+(?:[-'’‐–][A-Za-z]+)*$/.test(s);
  const punctuation=s=>/^[，。！？、；：,:;.!?]$/.test(s);
  const functionName=/^(?:sin|cos|tan|cot|sec|csc|log|ln|exp|lim|sup|inf|min|max|det|dim|ker|mod|gcd|arg|arcsin|arccos|arctan)$/i;
  const relation=/[=≠≤≥≡≈<>→⇒⇔∈∉∋⊂⊆⊃⊇∪∩∑∫∏√∀∃∂∞⊥±÷∴∵∧∨+^_]/;
  const grouping=/^[()[\]{}|]$/;
  const cue=/(?:设|若|令|记|取|任意|对于|存在|序列|函数|集合|数列|向量|变量|实数|给定|求|当|满足|由|又|有|则|使得)$/;
  const predicate=/^(?:是|为|可测|任意|可积|趋于|有界|收敛|连续|满足|属于|等于|表示|成立|空间|的|上|中)/;
  const literal=/(?:字母|字符|单词|缩写|大写|小写|拼写|英文|英语|读作|letter|spell|type|uppercase|lowercase)$/i;
  const glossary=new Set(("a an the this that where let suppose write letter denote by when then if or and " +
    "be is are as to of on for from all real any in no so it we at by has can use find show have not").split(" "));
  const weakLetter=/^[A-Za-zαβγδεζηθικλμνξοπρστυφχψωℓϕ]$/u;
  const hyphen=/^[-−–‐]$/;
  const kinds=["zh","en","math","unknown"];

  function classify(tokens) {
    const n=tokens.length, values=tokens.map(t=>t.value);
    // One to three horizontal bars alone can also mean 一、二、三.
    if(n===1 && tokens[0].bars && !tokens[0].mathSpan)return ["unknown"];
    const roles=Array(n).fill(null);
    const h=tokens.map(t=>t.box?.h||0).filter(x=>x>0).sort((a,b)=>a-b);
    const tall=h[Math.floor(.78*h.length)]||0;
    const small=(t)=>t.box && t.box.h<.25*tall && t.box.w<.23*tall && t.ids.length===1;
    // First locate hard delimiters. A comma can look like a very short '1'.
    for(let i=0;i<n;i++) {
      const t=tokens[i],s=t.value;
      if(t.mathSpan || t.prefix || t.suffix)roles[i]="math";
      else if(han(s))roles[i]="zh";
      else if(punctuation(s) || (small(t) && (han(values[i-1]||"") || han(values[i+1]||"") ||
                t.raw?.[0]?.[0]===",") &&
                !t.prefix && !t.suffix && !relation.test(s)))roles[i]="punct";
      else if(relation.test(s) || grouping.test(s) || /^\\(?:sum|int|sqrt|frac|in|le|ge|neq|forall|exists)\b/.test(s))
        roles[i]="math";
    }

    // Recognize connected word shapes even if a few glyphs were decoded as
    // Greek letters or other symbols. Break at relations and actual word gaps.
    for(let i=0;i<n;){
      if(roles[i]){i++;continue;}
      let j=i+1;
      while(j<n && !roles[j] && !tokens[j].space && !hyphen.test(values[j]) && !hyphen.test(values[i]))j++;
      const part=tokens.slice(i,j),word=values.slice(i,j).join(""),key=word.toLowerCase();
      const letterCount=part.reduce((a,t)=>a+(latin(t.value)?t.value.length:0),0);
      const strong=part.some(t=>t.word) || glossary.has(key);
      const leftMath=roles[i-1]==="math",rightMath=roles[j]==="math";
      const before=values.slice(Math.max(0,i-7),i).join("");
      const after=values.slice(j,j+6).join("");
      let kind=null;
      if(functionName.test(word))kind="math";
      else if(literal.test(before) && latin(word))kind="en";
      else if(strong && key.length>1)kind="en";
      else if(latin(word) && word.length>=3 && !(word.length===3 && /^[A-Z]+$/.test(word) && (leftMath||rightMath)))kind="en";
      else if(letterCount>=3 && letterCount>=.60*part.length && !/[0-9×]/.test(word) && !part.some(t=>t.prefix||t.suffix))
        kind="en";
      else if(latin(word) && word.length===2 && !leftMath && !rightMath &&
              !cue.test(before) && !predicate.test(after))kind="en";
      if(kind)for(let k=i;k<j;k++)roles[k]=kind;
      i=j;
    }
    // A radical or loop cut out of a word can look like a symbol. Only attach
    // it when its ink actually overlaps the letter, never across whitespace.
    for(let i=0;i<n;i++){
      const t=tokens[i],b=t.box;
      if(!b || t.mathSpan || t.prefix || t.suffix || roles[i]==="zh")continue;
      for(const j of [i-1,i+1]){
        const w=tokens[j]?.box;
        if(roles[j]!=="en" || !w || !b.w || b.h>w.h ||
           Math.min(b.r,w.r)-Math.max(b.l,w.l)<.65*b.w)continue;
        roles[i]="en";
      }
    }
    // A compact group between braces belongs to the expression even if its
    // strokes resemble an isolated Han character. Preserve Chinese annotations.
    for(let i=1;i+1<n;i++){
      if(values[i-1]==="{" && values[i+1]==="}" && tokens[i].ids.length<=4 &&
         values[i].length===1)roles[i]="math";
      const t=tokens[i];
      if(roles[i-1]==="zh" && roles[i+1]==="zh" && t.ids.length>=2 && !t.word &&
         t.raw?.[0]?.[1]<.45 && !latin(t.value) && !relation.test(t.value))roles[i]="zh";
      if(!t.mathSpan && t.ids.length>=4 && t.raw?.[0]?.[1]<.3 && !latin(t.value) &&
         !relation.test(t.value) && (roles[i+1]==="zh" || roles[i-1]==="zh" ||
         (roles[i+1]==="punct" && roles[i+2]==="zh")))roles[i]="zh";
    }
    for(let i=0;i<n;i++){
      if(roles[i])continue;
      const t=tokens[i],s=values[i];
      if(hyphen.test(s) && roles[i-1]==="en" && roles[i+1]==="en"){roles[i]="en";continue;}
      const left=values.slice(Math.max(0,i-10),i).join("");
      const right=values.slice(i+1,i+9).join("");
      const startWord=i===0 || t.space || roles[i-1]==="zh" || roles[i-1]==="punct";
      const endWord=i+1===n || tokens[i+1].space || roles[i+1]==="zh" || roles[i+1]==="punct";
      if(weakLetter.test(s) && startWord && literal.test(left))roles[i]="en";
      else if(weakLetter.test(s) && (cue.test(left)||predicate.test(right)))roles[i]="math";
      else if(startWord && weakLetter.test(s) && (/(?:let|denote|where|given|suppose|solvefor)$/i.test(left) ||
          /^(?:be|is|denotes|belongs|satisfies)/i.test(right) && endWord))roles[i]="math";
      else if(startWord && endWord && /^[aAI]$/.test(s) && (roles[i-1]==="en"||roles[i+1]==="en"))roles[i]="en";
      else if(/^\d+$/.test(s) && n>1 || s==="×" || /^\\[A-Za-z]+/.test(s) && n>1)roles[i]="math";
    }
    // Unresolved ink between delimiters shares the local formula context.
    // Do not propagate across a confirmed word, a Chinese block or punctuation.
    for(let i=0;i<n;){
      if(roles[i]){i++;continue;}
      let j=i+1;
      while(j<n && !roles[j])j++;
      const part=tokens.slice(i,j);
      const hasMath=roles[i-1]==="math" || roles[j]==="math" ||
        (n>1 && part.some(t=>t.role==="math" || /^[-−α-ωΑ-Ωℝℕℤ]$/u.test(t.value)));
      let role="unknown";
      if(hasMath)role="math";
      else if(roles[i-1]==="zh" && roles[j]==="zh" && part.every(t=>t.ids.length>=3))role="zh";
      else if(part.some(t=>latin(t.value)) && (roles[i-1]==="en"||roles[j]==="en"))role="en";
      roles.fill(role,i,j);
      i=j;
    }
    for(let i=0;i<n;i++)if(roles[i]==="punct"){
      const a=roles[i-1],b=roles[i+1];
      roles[i]=a==="zh"||b==="zh"?"zh":a==="en"||b==="en"?"en":
        a==="math"||b==="math"?"math":"unknown";
    }
    return roles;
  }

  function segments(tokens) {
    const runs=[];
    for(const t of tokens) {
      let run=runs.at(-1);
      const role=kinds.includes(t.role)?t.role:"unknown";
      if(!run || run.role!==role){
        run={role,ids:[],text:"",tokens:[],parts:[]};
        runs.push(run);
      }
      if(t.space && run.text && role==="en" && !hyphen.test(run.text.slice(-1)) &&
         !hyphen.test(t.value) && !punctuation(t.value))run.text+=" ";
      run.tokens.push(t);
      run.ids.push(...t.ids);
      if(t.parts)run.parts.push(...t.parts);
      run.text+=(t.prefix||"")+t.value+(t.suffix||"");
    }
    for(const run of runs)run.ids=[...new Set(run.ids)];
    return runs;
  }
  // Reconcile the desktop transcription with the page's original stroke IDs.
  // Reject the entire alignment on a missing, repeated or out-of-range index.
  function aligned(glyphs,members){
    if(!Array.isArray(glyphs) || !glyphs.length || glyphs.length>members.length)return [];
    const seen=new Set(),tokens=[];
    for(const g of glyphs){
      if(typeof g?.value!=="string" || !g.value.trim() || g.value.length>4000 ||
         !Array.isArray(g.ids) || !g.ids.length)return [];
      const ids=[];
      for(const i of g.ids){
        if(!Number.isInteger(i)||i<0||i>=members.length||seen.has(i))return [];
        seen.add(i);
        ids.push(members[i]);
      }
      tokens.push({value:g.value,ids,space:g.space===true,mathSpan:g.role==="math"});
    }
    if(seen.size!==members.length)return [];
    const roles=classify(tokens);
    tokens.forEach((t,i)=>{t.role=roles[i];});
    return segments(tokens);
  }
  // A second decoder may read a word more accurately but place its edges
  // differently. Transfer text only for the very same set of strokes and role.
  function reconcile(runs,glyphs,members){
    const key=r=>r.role+":"+r.ids.slice().sort((a,b)=>a-b).join();
    const texts=new Map(aligned(glyphs,members).map(r=>[key(r),r.text]));
    return runs.map(r=>{
      const alt=texts.get(key(r));
      if(!alt || r.tokens.some(t=>t.edited || t.partial))return r;
      return {...r,text:alt,reviewed:true};
    });
  }
  // Recognize a prose cue despite accidental whitespace in a handwritten
  // word. A lone "a" and unrecognized Latin-looking strings stay ambiguous.
  function proseCue(before,text){
    const words=text.toLowerCase().split(/\s+/);
    const known=s=>s.length>1 && (glossary.has(s) || /^(proof|such|set|assume|number)$/.test(s));
    return literal.test(before) || words.some(known) || known(words.join(""));
  }
  return {classify,segments,kinds,aligned,reconcile,proseCue};
})();
