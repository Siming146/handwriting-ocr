"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
  const fresh = () => ({strokes:[],fixes:{},reviews:{},history:[],source:"手写"});
  let pages=[fresh()], index=0, tool="pen", down=null, selection=null, selected=null;
  let timer=0, animation=0, replaying=false, demo=0, view, lines=[], dirty=false;
  const current=()=>pages[index];
  let generation=0, pending=false, checking=false, rowList=[], focused=null;
  const desktop=location.protocol==="http:"&&["127.0.0.1","localhost"].includes(location.hostname);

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
    const focus=new Set(selected?.ids||focused);
    const width=page.strokes.length>120?Math.max(.7,Math.min(1.6,1.45*k)):2.15;
    let total=0;
    for (const [i,s] of page.strokes.entries()) {
      if (total>=limit) break;
      const n=Math.min(s.length,limit-total);
      ctx.strokeStyle=ctx.fillStyle=focus.has(i)?"#039568":"#192e2c";
      const thick=focus.has(i)?width*1.42:width;
      ctx.lineWidth=thick/k;
      ctx.beginPath(); ctx.moveTo(s[0][0],s[0][1]);
      for(let j=1;j<n;j++) ctx.lineTo(s[j][0],s[j][1]);
      ctx.stroke();
      ctx.beginPath();ctx.arc(s[0][0],s[0][1],thick/(2*k),0,Math.PI*2);ctx.fill();
      total+=s.length;
    }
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
    $("copy").disabled=pending || checking || !lines.length;
    $("review").hidden=$("reviewInfo").hidden=!desktop || !lines.length;
    $("review").disabled=pending || checking;
    $("review").textContent=checking?"复核中…":"本机逐行复核";
    $("reset").hidden=!selection;
    $("replay").textContent=replaying?"停止":"回放";
  }
  function choose(token) {
    selected=token;focused=null;
    $("choices").hidden=!token;
    if(token) {
      $("picked").textContent="第 "+token.ids.map(id=>id+1).join("、")+" 笔";
      $("replace").value=token.value;
      $("alternatives").replaceChildren();
      for(const alt of token.options) {
        const b=document.createElement("button");
        b.textContent=alt;
        b.onclick=()=>fix(alt, /[\u3400-\u9fff]/.test(alt)?"text":token.role==="text" && /^[a-z]$/i.test(alt)?"text":"math");
        $("alternatives").append(b);
      }
    }
    for(const b of $("result").querySelectorAll("button[data-id]"))
      b.classList.toggle("active",!!token&&token.ids.join()===b.dataset.id);
    for(const b of $("result").querySelectorAll(".lineNumber"))b.classList.remove("focus");
    draw();
  }
  function fix(value,role) {
    if (!selected || !value.trim()) return;
    remember();
    current().fixes[selected.ids.join()]={value:value.trim(),role};
    read();
  }
  function attachReview(item, value){
    const {row,key}=item;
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
    const candidates=document.createElement("details"),label=document.createElement("summary");
    label.textContent="查看单字候选";
    candidates.append(label,...Array.from(row.childNodes).filter(child=>child!==item.focus));
    row.append(panel,candidates);
  }
  function addLine(page,ids,line,dense){
    const row=document.createElement("div");
    const members=line.flatMap(t=>t.ids.map(i=>ids[i])).sort((a,b)=>a-b);
    const item={row,members,key:members.join()};
    rowList.push(item);
    lines.push(line);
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
    for(const t of line){
      t.ids=t.ids.map(i=>ids[i]);
      const key=t.ids.join();
      if(Object.hasOwn(page.fixes,key))Object.assign(t,page.fixes[key]);
      const b=document.createElement("button");
      b.textContent=(t.prefix||"")+t.value+(t.suffix||"");b.className=t.role;b.dataset.id=key;
      b.title="第 "+t.ids.map(i=>i+1).join("、")+" 笔";
      b.onclick=()=>choose(t===selected?null:t);
      if(t.space)row.append(" ");
      row.append(b);
    }
    if(page.reviews[item.key])attachReview(item,page.reviews[item.key]);
    $("result").append(row);
  }
  async function read() {
    clearTimeout(timer);
    const job=++generation;
    const page=current(), strokes=page.strokes;
    selected=null;focused=null; $("choices").hidden=true;
    lines=[];rowList=[];pending=true;checking=false;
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
        p.textContent=!selection?"提笔后，这里会按行显示候选。":"未框到笔迹，请重新框选。";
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
      const msg=(selection?"选区 ":"")+ids.length+" 笔 · "+lines.length+" 行 · "+time+" ms";
      const hint=desktop && mode==="mixed" && batches.length>1 && rowList.some(r=>!r.field)
        ?" · 当前为逐笔候选。中文和公式混写时，建议点“本机逐行复核”。"
        :batches.length>1?" · 点击行号高亮原稿。":" · 点击候选查看笔画。";
      tell(msg+(failed?" · "+failed+" 行需要单独框选。":hint)+
           (page.shapes?.length && !selection?" 已略过自动图形。":""),!!failed);
    } catch(e) {tell(e.message||"无法识别这组笔迹。",true);}
    finally {if(job===generation){pending=false;controls();}}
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
    p.history.push({strokes:p.strokes.slice(),fixes:{...p.fixes},reviews:{...p.reviews},shapes:p.shapes?.slice(),view:p.view});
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
      down.changed=true;p.strokes.splice(i,1);p.fixes={};p.reviews={};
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
  $("clear").onclick=()=>{remember();Object.assign(current(),{strokes:[],fixes:{},reviews:{},shapes:[],view:null});go(index);};
  $("reset").onclick=()=>{selection=null;setTool("pen");read();};
  $("mode").onchange=()=>{stop();read();};
  $("prev").onclick=()=>go(index-1);
  $("next").onclick=()=>go(index+1);
  $("newpage").onclick=()=>{pages.push(fresh());go(pages.length-1);setTool("pen");};
  $("unpick").onclick=()=>choose(null);
  $("asMath").onclick=()=>fix($("replace").value,"math");
  $("asText").onclick=()=>fix($("replace").value,"text");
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
  $("save").onclick=()=>{
    const notes=pages.map(({strokes,fixes,reviews,shapes,view,source})=>({strokes,fixes,reviews,shapes,view,source}));
    download("modu-"+Date.now()+".json",JSON.stringify({format:"modu-1",pages:notes}));
    dirty=false;tell("请在下载目录确认已保存的笔迹文件。");
  };
  $("review").onclick=async()=>{
    if(!desktop || checking || pending || down || !lines.length)return;
    const job=generation,page=current();
    checking=true;controls();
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
      tell("复核完成。可编辑各行文字，复制时优先使用复核框内容。");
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
        }
        for(const [key,v] of Object.entries(p.fixes||{})) {
          if(/^\d+(,\d+)*$/.test(key)&&typeof v?.value==="string"&&["math","text"].includes(v.role))
            out.fixes[key]={value:v.value.slice(0,60),role:v.role};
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
  $("demo").onclick=()=>{
    const strokes=INK_DATA.demo[demo++%INK_DATA.demo.length];
    if(index!==pages.length-1 || current().strokes.length || current().history.length)pages.push(fresh());
    Object.assign(pages.at(-1),{strokes:strokes.map(s=>s.map(p=>p.slice())),source:"样例",view:null});
    go(pages.length-1);
    $("replay").click();
  };
  $("about").textContent=INK_DATA.about;
  $("license").textContent=INK_DATA.license;
  window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
  new ResizeObserver(resize).observe(canvas);
  go(0);
})();
