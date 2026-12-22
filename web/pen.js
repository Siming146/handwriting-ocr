"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
  const fresh = () => ({strokes:[],fixes:{},roles:{},ranges:{},reviews:{},history:[],source:"手写"});
  const names={zh:"中文",en:"英文",math:"数学",unknown:"待核对"};
  const palette=Object.fromEntries(InkRoles.kinds.map(role=>[
    role,getComputedStyle(document.querySelector(".legend ."+role)).getPropertyValue("--ink").trim()
  ]));
  const colors=new Map();
  let mixDemo=0;
  let pages=[fresh()], index=0, tool="pen", down=null, selection=null, selected=null;
  let timer=0, animation=0, replaying=false, demo=0, view, lines=[], dirty=false;
  const current=()=>pages[index];
  let generation=0, pending=false, checking=false, rowList=[], focused=null;
  const desktop=location.protocol==="http:"&&["127.0.0.1","localhost"].includes(location.hostname);

  // Coordinates are page stroke IDs and inclusive point indices. Neighbours
  // share a vertex, but no drawn edge. Leave the original samples untouched.
  function setRange(page,[id,a,b],role) {
    if(a===0 && b===page.strokes[id].length-1) {
      page.roles[id]=role;delete page.ranges[id];
      return;
    }
    const next=[[a,b,role]];
    for(const [lo,hi,old] of page.ranges[id]||[]){
      if(hi<=a || b<=lo)next.push([lo,hi,old]);
      else {
        if(lo<a)next.push([lo,a,old]);
        if(hi>b)next.push([b,hi,old]);
      }
    }
    // Never mutate entries stored in undo history.
    page.ranges[id]=next.sort((p,q)=>p[0]-q[0]);
  }
  function pageToken(t,ids,page) {
    const mapped=t.ids.map(i=>ids[i]);
    const fixed=page.fixes[mapped.join()];
    const base=t.parts?.length?t.parts:t.ids.map(i=>[i,0,page.strokes[ids[i]].length-1,t.role]);
    const parts=[];
    let edited=!!fixed;
    for(const [i,a,b,kind] of base){
      const id=ids[i],role=page.roles[id]||fixed?.role||kind;
      if(page.roles[id])edited=true;
      let at=a;
      for(const [lo,hi,override] of page.ranges[id]||[]){
        if(hi<=a)continue;
        if(lo>=b)break;
        if(at<lo)parts.push([id,at,lo,role]);
        at=Math.min(b,hi);
        parts.push([id,Math.max(a,lo),at,override]);
        edited=true;
      }
      if(at<b || a===b)parts.push([id,at,b,role]);
    }
    const role=parts.every(p=>p[3]===parts[0][3])?parts[0][3]:"unknown";
    return {...t,...fixed,ids:mapped,parts,role,edited};
  }
  function byStroke(map,parts) {
    for(const p of parts) {
      if(!map.has(p[0]))map.set(p[0],[]);
      map.get(p[0]).push(p);
    }
  }
  function tell(s, warn=false) {
    $("message").textContent=s;
    $("message").classList.toggle("warn",warn);
  }
  function strokeBounds(strokes) {
    const a=[Infinity,Infinity,-Infinity,-Infinity];
    for(const s of strokes) for(const [x,y] of s) {
      a[0]=Math.min(a[0],x);a[2]=Math.max(a[2],x);
      a[1]=Math.min(a[1],y);a[3]=Math.max(a[3],y);
    }
    return a;
  }
  function fit(page) {
    const r=canvas.getBoundingClientRect();
    if (!page.strokes.length) return [0,0,r.width,r.height];
    const [x,y,X,Y]=strokeBounds(page.strokes), m=Math.max(3,Math.max(X-x,Y-y)*(page.strokes.length>120?.025:.075));
    return [x-m,y-m,X-x+2*m,Y-y+2*m];
  }
  function resize() {
    const page=current(), r=canvas.getBoundingClientRect(), d=Math.min(devicePixelRatio||1,3);
    canvas.width=Math.round(r.width*d); canvas.height=Math.round(r.height*d);
    const [x,y,w,h]=page.view ||= fit(page);
    const k=Math.min(r.width/w,r.height/h);
    view={k,d,x:(r.width-w*k)/2-k*x,y:(r.height-h*k)/2-k*y};
    draw();
  }
  function point(e) {
    const r=canvas.getBoundingClientRect();
    return [(e.clientX-r.left-view.x)/view.k,(e.clientY-r.top-view.y)/view.k,
            Math.round(e.timeStamp),e.pressure||0];
  }
  function draw(limit=Infinity) {
    const page=current(), {x,y,k,d}=view;
    ctx.resetTransform();ctx.clearRect(0,0,canvas.width,canvas.height);
    ctx.setTransform(d*k,0,0,d*k,d*x,d*y);
    ctx.lineCap=ctx.lineJoin="round";
    if(selection) {
      const [a,b,c,e]=selection;
      ctx.fillStyle="#20976814";ctx.fillRect(a,b,c-a,e-b);
      ctx.strokeStyle="#1f8e6b";ctx.lineWidth=1.3/k;
      ctx.setLineDash([5/k,4/k]);ctx.strokeRect(a,b,c-a,e-b);ctx.setLineDash([]);
    }
    const focus=new Set(focused), active=new Map();
    if(selected)byStroke(active,selected.scope||selected.parts);
    const colorize=$("colorInk").checked;
    const width=page.strokes.length>120?Math.max(.7,Math.min(1.6,1.45*k)):2.15;
    function paint(s,from,to,color,thick) {
      if(from>to)return;
      ctx.strokeStyle=ctx.fillStyle=color;
      ctx.lineWidth=thick/k;
      ctx.beginPath();ctx.moveTo(s[from][0],s[from][1]);
      for(let j=from+1;j<=to;j++)ctx.lineTo(s[j][0],s[j][1]);
      ctx.stroke();
      if(from===to){
        ctx.beginPath();ctx.arc(s[from][0],s[from][1],thick/(2*k),0,Math.PI*2);ctx.fill();
      }
    }
    let total=0;
    for (const [i,s] of page.strokes.entries()) {
      if (total>=limit) break;
      const last=Math.min(s.length,limit-total)-1;
      const muted=selected || (focus.size&&!focus.has(i));
      const parts=colors.get(i);
      if(muted || !parts || !colorize) {
        paint(s,0,last,muted?"#becbc9":"#192e2c",focus.has(i)?width*1.42:width);
      }else for(const [,a,b,role] of parts)
        paint(s,a,Math.min(b,last),palette[role],focus.has(i)?width*1.42:width);
      total+=s.length;
    }
    // Draw the exact selection last so a later stroke cannot cover it.
    for(const [i,parts] of active)for(const [,a,b,role] of parts)
      paint(page.strokes[i],a,b,colorize?palette[role]:"#192e2c",width*1.55);
    $("empty").hidden=!!page.strokes.length;
  }
  function controls() {
    const p=current(), count=p.strokes.length;
    $("detail").textContent=p.source+" · "+count+" 笔 · "+p.strokes.reduce((a,s)=>a+s.length,0)+" 点";
    $("pageNo").textContent=(index+1)+" / "+pages.length;
    $("prev").disabled=!index; $("next").disabled=index===pages.length-1;
    $("undo").disabled=!p.history.length;
    $("clear").disabled=$("replay").disabled=!count;
    $("save").disabled=!pages.some(p=>p.strokes.length);
    $("copy").disabled=$("export").disabled=pending || checking || !lines.length;
    $("review").hidden=$("reviewInfo").hidden=!desktop || !lines.length;
    $("review").disabled=pending || checking;
    $("review").textContent=checking?"复核中…":"本机逐行复核";
    $("reset").hidden=!selection;
    $("replay").textContent=replaying?"停止":"回放";
  }
  function describe([id,a,b]) {
    return "第 "+(id+1)+" 笔 · "+(a===b?"单点":"第 "+(a+1)+"–"+(b+1)+" 点");
  }
  function updateRange(event) {
    if(!selected)return;
    const part=selected.parts[Number($("part").value)];
    $("limits").hidden=!part || part[2]-part[1]<2;
    selected.scope=null;
    if(part) {
      const [id,a,b,role]=part, from=$("from"), to=$("to");
      if(!event){
        from.min=a;from.max=Math.max(a,b-1);from.value=a;
        to.min=Math.min(a+1,b);to.max=b;to.value=b;
      }else if(+from.value>=+to.value){
        if(event.target===from)to.value=+from.value+1;
        else from.value=+to.value-1;
      }
      const lo=+from.value,hi=+to.value;
      from.nextElementSibling.value=lo+1;to.nextElementSibling.value=hi+1;
      if(selected.parts.length>1 || lo!==a || hi!==b)selected.scope=[[id,lo,hi,role]];
    }
    const label=selected.scope?.[0] || (selected.parts.length===1 && selected.parts[0]);
    $("picked").textContent=names[selected.role]+" · "+(label?describe(label):selected.ids.length+" 笔");
    $("replace").hidden=$("alternatives").hidden=!!(selected.span||selected.partial||selected.scope);
    draw();
  }
  $("part").onchange=()=>updateRange();
  $("from").oninput=$("to").oninput=updateRange;
  function choose(token,button) {
    selected=token;focused=null;
    $("choices").hidden=!token;
    if(token) {
      const list=$("part");
      list.replaceChildren();
      list.hidden=token.parts.length===1;
      if(!list.hidden)list.add(new Option("全部高亮笔迹","-1"));
      token.parts.forEach((part,i)=>list.add(new Option(describe(part),i)));
      $("replace").value=token.value;
      $("alternatives").replaceChildren();
      for(const alt of token.options||[]) {
        const b=document.createElement("button");
        b.textContent=alt;
        b.onclick=()=>fix(alt, /[\u3400-\u9fff]/.test(alt)?"zh":token.role==="en" && /^[a-z]$/i.test(alt)?"en":"math");
        $("alternatives").append(b);
      }
    }
    for(const b of $("result").querySelectorAll("button[data-id]"))
      b.classList.toggle("active",!!token&&b===button);
    for(const b of $("result").querySelectorAll(".lineNumber"))b.classList.remove("focus");
    if(token)updateRange();else draw();
  }
  function fix(value,role) {
    if(!selected || pending || checking || down || replaying)return;
    if(!$("replace").hidden && !value.trim())return;
    remember();
    if(!$("replace").hidden)current().fixes[selected.ids.join()]={value:value.trim(),role};
    for(const part of selected.scope||selected.parts)setRange(current(),part,role);
    read();
  }
  function showRuns(item,review){
    const runs=InkRoles.segments(item.line);
    item.runs=review?InkRoles.reconcile(runs,review.glyphs,item.members):runs;
    item.group.replaceChildren();
    for(const id of item.members)colors.delete(id);
    for(const run of item.runs){
      const parts=run.parts?.length?run.parts:run.tokens.flatMap(t=>t.parts);
      run.parts=parts;
      const b=document.createElement("button"),label=document.createElement("small");
      b.className=run.role;b.dataset.id=run.ids.join();
      const partial=parts.some(([id,a,z])=>a>0||z<current().strokes[id].length-1);
      label.textContent=names[run.role]+" · "+run.ids.length+" 笔"+(partial?"（含局部）":"");
      b.title=(run.reviewed?"本机复核":"笔迹候选")+" · 点击定位或改类别";
      b.append(label,run.text);
      const token={ids:run.ids,parts,value:run.text,role:run.role,span:true};
      b.onclick=()=>choose(selected===token?null:token,b);
      item.group.append(b);
      byStroke(colors,parts);
    }
  }
  function attachReview(item, value){
    const {row,key}=item;
    showRuns(item,value);
    const panel=document.createElement("div");
    panel.className="comparison";
    const field=document.createElement("textarea");
    const preferFormula=value.formula&&!/[\u3400-\u9fff]|[a-zA-Z]{4,}/.test(value.text);
    field.value=value.choice??(value.mixed||(preferFormula?value.formula:value.text||value.formula||""));
    field.rows=2;field.setAttribute("aria-label","复核转写");
    function revise(){
      current().reviews[key]={...value,choice:field.value};
      dirty=true;
    }
    field.oninput=revise;
    panel.append(field);
    const choices=[["混写",value.mixed],["文字",value.text],["公式",value.formula]].filter(([,s])=>s);
    if(choices.length>1){
      for(const [label,content] of choices){
        const b=document.createElement("button");b.textContent=label;
        b.onclick=()=>{field.value=content;revise();};
        panel.append(b);
      }
    }
    item.field=field;
    row.insertBefore(panel,item.details);
  }
  function addLine(page,ids,line,dense){
    const row=document.createElement("div");
    const mapped=line.map(t=>pageToken(t,ids,page));
    const members=[...new Set(mapped.flatMap(t=>t.ids))].sort((a,b)=>a-b);
    const group=document.createElement("div"),details=document.createElement("details");
    group.className="segments";
    const label=document.createElement("summary");
    label.textContent="逐字校正";
    details.append(label);
    const item={row,members,key:members.join(),group,details,line:InkFragments.expand(mapped)};
    rowList.push(item);
    // Keep the original glyph string for copy. Extra fragments are visual aliases.
    lines.push(mapped);
    if(dense) {
      row.className="denseRow";
      const focus=document.createElement("button");
      focus.className="lineNumber";focus.textContent="第 "+lines.length+" 行";focus.title="高亮这一行原笔迹";
      focus.onclick=()=>{
        const previous=focused;
        choose(null);focused=previous===members?null:members;
        for(const n of $("result").querySelectorAll(".lineNumber"))n.classList.toggle("focus",!!focused&&n===focus);
        draw();
      };
      item.focus=focus;
      row.append(focus);
    }
    row.append(group,details);
    for(const t of item.line){
      const b=document.createElement("button");
      b.textContent=(t.prefix||"")+t.value+(t.suffix||"");b.className=t.role;b.dataset.id=t.ids.join();
      b.classList.toggle("partial",!!t.partial);
      b.title=t.parts.length===1?describe(t.parts[0]):"第 "+t.ids.map(i=>i+1).join("、")+" 笔";
      b.onclick=()=>choose(t===selected?null:t,b);
      if(t.space)details.append(" ");
      details.append(b);
    }
    if(page.reviews[item.key])attachReview(item,page.reviews[item.key]);
    else showRuns(item);
    $("result").append(row);
  }
  async function read() {
    clearTimeout(timer);
    const job=++generation;
    const page=current(), strokes=page.strokes;
    selected=null;focused=null; $("choices").hidden=true;
    lines=[];rowList=[];colors.clear();pending=true;checking=false;
    $("result").replaceChildren();draw();controls();
    try {
      const start=performance.now();
      const ids=strokes.map((_,i)=>i).filter(i=>{
        if(!selection)return !page.shapes?.includes(i);
        const [x,y,X,Y]=selection;
        return strokes[i].some(([a,b])=>a>=x&&a<=X&&b>=y&&b<=Y);
      });
      if (!ids.length) {
        const p=document.createElement("p");
        p.textContent=!selection?"每行会按用途分段。点片段可高亮对应的原笔迹。":"未框到笔迹，请重新框选。";
        $("result").append(p);
        tell(page.source==="华为"?"仅显示笔迹层，自动图形不参与整页识别。":"原笔迹不会被替换。");
        return;
      }
      const mode=$("mode").value;
      const batches=inkBatches(strokes,ids,mode);
      let failed=0;
      for(const [n,batch] of batches.entries()){
        if(batches.length>1){
          tell("正在分行识别 "+(n+1)+" / "+batches.length);
          await new Promise(resolve=>setTimeout(resolve,0));
          if(job!==generation)return;
        }
        let rows;
        try {
          rows=InkEngine.read(batch.ids.map(i=>strokes[i]),mode,batch.oneLine);
        }catch(error){
          if(batches.length===1)throw error;
          failed++;
          rows=[[{ids:batch.ids.map((_,i)=>i),value:"待框选",role:"unknown",options:[]}]];
        }
        for(const line of rows)addLine(page,batch.ids,line,batches.length>1);
      }
      const time=Math.round(performance.now()-start);
      const msg=(selection?"选区 ":"")+ids.length+" 笔 · "+lines.length+" 行 · "+
        rowList.reduce((n,r)=>n+r.runs.length,0)+" 段 · "+time+" ms";
      const hint=" · 点片段高亮原笔迹，文字仅供核对。";
      tell(msg+(failed?" · "+failed+" 行需要单独框选。":hint)+
           (page.shapes?.length && !selection?" 已略过自动图形。":""),!!failed);
    } catch(e) {tell(e.message||"无法识别这组笔迹。",true);}
    finally {if(job===generation){pending=false;draw();controls();}}
  }
  function stop() {
    generation++;pending=false;checking=false;
    clearTimeout(timer);cancelAnimationFrame(animation);
    replaying=false;down=null;
  }
  function go(i) {
    stop();index=i;selection=null;selected=null;resize();read();
  }
  function remember() {
    const p=current();
    p.history.push({strokes:p.strokes.slice(),fixes:{...p.fixes},roles:{...p.roles},
      ranges:{...p.ranges},reviews:{...p.reviews},shapes:p.shapes?.slice(),view:p.view});
    if(p.history.length>40)p.history.shift();
    dirty=true;
  }
  function setTool(id) {
    for(const b of $("tools").children)b.setAttribute("aria-pressed",String(b.id===id));
    tool=id;
    if(id!=="select" && selection){selection=null;read();}
  }
  function eraseAt([x,y]) {
    const p=current(), radius=11/view.k;
    const hit=s=>s.some(([a,b],j)=>{
      const [u,v]=s[j-1]||[a,b], dx=a-u,dy=b-v;
      const t=Math.min(1,Math.max(0,((x-u)*dx+(y-v)*dy)/(dx*dx+dy*dy||1)));
      return Math.hypot(x-u-t*dx,y-v-t*dy)<radius;
    });
    const i=p.strokes.findLastIndex(hit);
    if(i>=0) {
      if(!down.changed)remember();
      down.changed=true;p.strokes.splice(i,1);p.fixes={};p.reviews={};colors.clear();
      for(const name of ["roles","ranges"])
        p[name]=Object.fromEntries(Object.entries(p[name]).filter(([id])=>+id!==i)
          .map(([id,v])=>[+id>i?+id-1:+id,v]));
      p.shapes=p.shapes?.filter(a=>a!==i).map(a=>a>i?a-1:a);
    }
  }
  function move(e) {
    const pos=point(e),[x,y]=pos, p=current();
    if(down.tool==="select") {
      const [a,b]=down.start;
      selection=[Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)];
    } else if(down.tool==="eraser") eraseAt(pos);
    else {
      const s=p.strokes.at(-1),last=s.at(-1);
      if(Math.hypot(x-last[0],y-last[1])*view.k>.25)s.push(pos);
    }
  }
  canvas.onpointerdown=e=>{
    if($("onlyPen").checked && e.pointerType!=="pen"){
      tell("仅用笔已开启。浏览器未报告手写笔输入时，请取消勾选。");return;
    }
    if(down || (e.button!==0 && e.button!==5)) return;
    e.preventDefault();stop();canvas.setPointerCapture(e.pointerId);
    selected=null;focused=null;selection=null;$("choices").hidden=true;
    down={id:e.pointerId,start:point(e),tool:e.button===5?"eraser":tool};
    if(down.tool==="pen") {remember();current().strokes.push([down.start]);}
    else move(e);
    draw();
  };
  canvas.onpointermove=e=>{
    if(down?.id!==e.pointerId)return;
    const events=e.getCoalescedEvents?.();
    for(const ev of events?.length?events:[e])move(ev);
    draw();
  };
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=e=>{
    if(down?.id!==e.pointerId)return;
    if(e.type==="pointerup")move(e);
    const wait=down.tool==="pen"?380:0;
    down=null;draw();controls();timer=setTimeout(read,wait);
  };
  for(const b of $("tools").children)b.onclick=()=>setTool(b.id);
  $("undo").onclick=()=>{const p=current();if(p.history.length){Object.assign(p,p.history.pop());dirty=true;go(index);}};
  $("clear").onclick=()=>{remember();Object.assign(current(),{strokes:[],fixes:{},roles:{},ranges:{},reviews:{},shapes:[],view:null});go(index);};
  $("reset").onclick=()=>{selection=null;setTool("pen");read();};
  $("mode").onchange=()=>{stop();read();};
  $("prev").onclick=()=>go(index-1);
  $("next").onclick=()=>go(index+1);
  $("newpage").onclick=()=>{pages.push(fresh());go(pages.length-1);setTool("pen");};
  $("unpick").onclick=()=>choose(null);
  $("asMath").onclick=()=>fix($("replace").value,"math");
  $("asZh").onclick=()=>fix($("replace").value,"zh");
  $("asEn").onclick=()=>fix($("replace").value,"en");
  $("colorInk").onchange=()=>draw();
  $("replay").onclick=()=>{
    if(replaying){stop();read();return;}
    stop();replaying=true;choose(null);controls();
    const n=current().strokes.reduce((a,s)=>a+s.length,0),start=performance.now();
    const frame=now=>{
      const k=Math.floor((now-start)*n/Math.max(900,Math.min(n*9,6000)));
      if(k>=n){stop();read();return;}
      draw(k);animation=requestAnimationFrame(frame);
    };
    tell("按保存顺序等速回放，未还原真实停顿。");animation=requestAnimationFrame(frame);
  };
  function download(name,value) {
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([value],{type:"application/octet-stream"}));
    a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),15000);
  }
  $("export").onclick=()=>{
    const rows=rowList.map((item,i)=>({line:i+1,segments:item.runs.map(({role,ids,parts,text,reviewed})=>
      ({role,ids,parts,text,reviewed:!!reviewed}))}));
    const doc={format:"modu-segments-1",page:index+1,selection,mode:$("mode").value,lines:rows};
    download("modu-segments-"+Date.now()+".json",JSON.stringify(doc,null,2));
    tell("已导出当前"+(selection?"选区":"页")+"的分段。笔画和点均从 0 编号，范围包含首末点。");
  };
  $("save").onclick=()=>{
    const notes=pages.map(({strokes,fixes,roles,ranges,reviews,shapes,view,source})=>
      ({strokes,fixes,roles,ranges,reviews,shapes,view,source}));
    download("modu-"+Date.now()+".json",JSON.stringify({format:"modu-1",pages:notes}));
    dirty=false;tell("请在下载目录确认已保存的笔迹文件。");
  };
  $("review").onclick=async()=>{
    if(!desktop || checking || pending || down || !lines.length)return;
    const job=generation,page=current();
    checking=true;choose(null);controls();
    try{
      for(const [j,item] of rowList.entries()){
        if(item.field)continue;
        tell("本机复核中 "+(j+1)+" / "+rowList.length);
        const data=item.members.map(i=>page.strokes[i].map(([x,y])=>[x,y]));
        const res=await fetch("/review-ink",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
        const alt=await res.json();
        if(job!==generation)return;
        if(!res.ok)throw Error(alt.error||"本机复核不可用。");
        page.reviews[item.key]=alt;
        attachReview(item,alt);
      }
      tell("复核完成。笔画范围与类别一致的片段已更新文字。复制使用转写框内容。");
    }catch(e){if(job===generation)tell(e.message,true);}
    finally{if(job===generation){checking=false;controls();}}
  };
  $("copy").onclick=async()=>{
    const value=lines.map((line,j)=>rowList[j].field?.value??line.map((t,i)=>{
      const han=/[\u3400-\u9fff]/;
        return (t.space&&!t.prefix&&!han.test(t.value)&&!han.test(line[i-1]?.value)?" ":"")+
               (t.prefix||"")+t.value+(t.suffix||"");
    }).join("")).join("\n");
    try {await navigator.clipboard.writeText(value);tell("已复制为纯文字。");}
    catch {prompt("请复制识别文字",value);}
  };
  function restore(data,huawei) {
    if(!Array.isArray(data.pages)||!data.pages.length||data.pages.length>1000)throw Error("笔记页数不支持。");
    let points=0;
    return data.pages.map(p=>{
      if(!Array.isArray(p.strokes)||p.strokes.length>25000) throw Error("该页笔画数不支持。");
      for(const s of p.strokes) {
        if(!Array.isArray(s)||!s.length||(points+=s.length)>600000 ||
           !s.every(pt=>Array.isArray(pt)&&pt.length>=2&&pt.length<=4&&pt.every(Number.isFinite)&&Math.max(Math.abs(pt[0]),Math.abs(pt[1]))<1e7))
          throw Error("笔迹点过多或格式不支持。");
      }
      const out={...fresh(),source:huawei?"华为":"笔迹",strokes:p.strokes};
      const shapes=p.shape_indices||p.shapes;
      if(Array.isArray(shapes))out.shapes=shapes.filter(Number.isInteger);
      if(!huawei){
        for(const [key,v] of Object.entries(p.reviews||{})){
          if(!/^\d+(,\d+)*$/.test(key)||!v||typeof v!=="object")continue;
          out.reviews[key]=Object.fromEntries(["text","formula","mixed","choice"].filter(k=>typeof v[k]==="string").map(k=>[k,v[k].slice(0,4000)]));
          if(InkRoles.aligned(v.glyphs,key.split(",").map(Number)).length)out.reviews[key].glyphs=v.glyphs;
        }
        for(const [key,role] of Object.entries(p.roles||{}))
          if(/^\d+$/.test(key)&&+key<p.strokes.length&&InkRoles.kinds.includes(role))out.roles[key]=role;
        for(const [key,ranges] of Object.entries(p.ranges||{})) {
          if(!/^(0|[1-9]\d*)$/.test(key)||+key>=p.strokes.length||!Array.isArray(ranges))
            throw Error("局部分类引用了无效笔画。");
          let previous=0;
          for(const part of ranges) {
            if(!Array.isArray(part)||part.length!==3)throw Error("局部分类格式有误。");
            const [a,b,role]=part;
            if(!Number.isInteger(a)||!Number.isInteger(b)||a<previous||a>=b||
               b>=p.strokes[key].length||!InkRoles.kinds.includes(role))
              throw Error("局部分类范围重叠、越界或类别无效。");
            previous=b;
          }
          out.ranges[key]=ranges;
        }
        for(const [key,v] of Object.entries(p.fixes||{})) {
          if(/^\d+(,\d+)*$/.test(key)&&typeof v?.value==="string"&&[...InkRoles.kinds,"text"].includes(v.role))
            out.fixes[key]={value:v.value.slice(0,60),role:v.role==="text"?(/[\u3400-\u9fff]/.test(v.value)?"zh":"en"):v.role};
        }
        if(Array.isArray(p.view)&&p.view.length===4&&p.view.every(v=>Number.isFinite(v)&&Math.abs(v)<1e7)&&Math.min(...p.view.slice(2))>0)out.view=p.view;
      }
      return out;
    });
  }
  $("open").onclick=()=>$("file").click();
  $("file").onchange=async e=>{
    const f=e.target.files[0];e.target.value="";
    if(!f)return;
    try {
      if(f.size>32*1024*1024)throw Error("请导入 32 MB 以内的单页或分册。");
      const isHuawei=!f.name.toLowerCase().endsWith(".json");
      const data=isHuawei?await readHiNote(await f.arrayBuffer()):JSON.parse(await f.text());
      if(!isHuawei&&data.format!=="modu-1")throw Error("请选择本站保存的 JSON 笔迹。");
      const imported=restore(data,isHuawei);
      if(!imported.some(p=>p.strokes.length))throw Error("没有找到可读取的手写笔画。");
      if(pages.length===1&&!current().strokes.length&&!dirty)pages=[];
      const begin=pages.length;
      pages.push(...imported);go(begin);
      if(!pending&&!$("message").classList.contains("warn"))
        tell("已导入 "+imported.length+" 页手写层。可以切换页面，或框选一行重新识别。");
    }catch(err){tell("导入失败。"+err.message,true);}
  };
  function example(strokes,source){
    if(index!==pages.length-1 || current().strokes.length || current().history.length)pages.push(fresh());
    Object.assign(pages.at(-1),{strokes:strokes.map(s=>s.map(p=>p.slice())),source,view:null});
    $("mode").value=INK_DATA.fragments?"mixed":"classic";
    go(pages.length-1);
  }
  $("mixDemo").onclick=()=>example(INK_DATA.mixedExamples[mixDemo++%INK_DATA.mixedExamples.length],"合成混写");
  $("joinDemo").onclick=()=>{
    example(INK_DATA.joinedExample,"模拟连笔");
    tell("示例原文为“证明 Let x∈E”。“明”和 L 共用一笔。点彩色片段查看分界，转写仍可能有错。");
  };
  if(!INK_DATA.fragments){
    $("mode").value="classic";
    $("mode").querySelector('[value="mixed"]').disabled=true;
    $("joinDemo").hidden=true;
  }
  $("demo").onclick=()=>{
    example(INK_DATA.demo[demo++%INK_DATA.demo.length],"真实公式");
    $("replay").click();
  };
  $("about").textContent=INK_DATA.about;
  $("license").textContent=INK_DATA.license;
  window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
  new ResizeObserver(resize).observe(canvas);
  go(0);
})();
