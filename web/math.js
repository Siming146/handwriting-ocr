"use strict";
const $ = id => document.getElementById(id);
const canvas = document.querySelector("canvas");
const ctx = canvas.getContext("2d");
const input = $("latex");
const examples = {mixed:["note-set","note-equality","note-article","note-integral"],
                  symbol:["element","sigma","integral","epsilon","subset"],
                  formula:["measure","limit","moment","union"]};
const position = {symbol:0,formula:0,mixed:0};
const tools = String.raw;
let mode = "mixed", image = null, url = "", busy = false, edited = false, drawing = null;
const strokes = [];
const help = {
  mixed: "一行中可混写中文、英文和公式。绿色底纹标出判为数学的部分。",
  symbol: "每次写一个符号，如 μ、σ、∈ 或 ∫。",
  formula: "每次写一条公式，保留分式、上下标和积分限的位置。"
};
const labels = {mixed:"混写",symbol:"单符号",formula:"公式"};
function message(text, warn=false) {
  $("message").textContent = text;
  $("message").classList.toggle("warn",warn);
}
function render(node, source, displayMode=false) {
  try {
    katex.render(source, node, {displayMode, trust:false, maxExpand:300, maxSize:15,
                               throwOnError:true, strict:"ignore"});
    return true;
  } catch {
    node.textContent = source;
    return false;
  }
}
function showNote(text) {
  const line = document.createElement("div");
  let from = 0, ok = true;
  for (const match of text.matchAll(/(?<!\\)\$((?:\\.|[^$\\\n])+?)\$/g)) {
    line.append(text.slice(from,match.index));
    const span = document.createElement("span");
    span.className = "math-fragment";
    if (!render(span,match[1])) ok=false;
    line.append(span);
    from = match.index + match[0].length;
  }
  line.append(text.slice(from));
  $("preview").replaceChildren(line);
  return ok && (text.match(/(?<!\\)\$/g)||[]).length%2===0;
}
function updateMark() {
  const a=input.selectionStart, b=input.selectionEnd;
  const active=(input.value.slice(0,a).match(/(?<!\\)\$/g)||[]).length%2;
  $("mark").disabled=busy || a===b;
  $("mark").textContent=active || input.value[a]==="$" ? "取消公式" : "标为公式";
}
function preview() {
  const text = input.value.trim();
  $("copy").disabled = !text;
  updateMark();
  for (const child of $("choices").querySelectorAll("button")) {
    child.setAttribute("aria-pressed", child.title === text);
  }
  if (!text) $("preview").textContent = "识别后在这里查看结果";
  else if (mode==="mixed") {
    if (!showNote(text)) message("请检查成对的 $ 标记和公式语法。",true);
  } else if (!render($("preview"), text, true)) message("请检查 LaTeX 命令、参数和括号。",true);
}
function resetOutput() {
  input.value = "";
  edited = false;
  $("choices").replaceChildren();
  $("choices").hidden = true;
  $("timing").textContent = "";
  message("");
  preview();
}
function confirmReplace() {
  return !edited || confirm("继续会替换已编辑的内容，是否继续？");
}
function refresh() {
  const ready = image || strokes.length;
  $("undo").disabled = busy || !strokes.length;
  $("erase").disabled = $("run").disabled = busy || !ready;
  $("hint").hidden = !!ready;
  $("image").hidden = !image;
  $("source").textContent = help[mode];
  canvas.hidden = !!image;
  for (const id of ["mixed","symbol","formula","upload","example"]) $(id).disabled = busy;
  $("mark").hidden=mode!=="mixed";
  $("copy").disabled=busy || !input.value.trim();
  $("output-label").textContent=mode==="mixed" ? "混写原文" : "LaTeX";
  $("result-title").textContent=mode==="mixed" ? "识别预览" : "公式预览";
  $("preview").classList.toggle("mixed-preview",mode==="mixed");
  input.placeholder=mode==="mixed" ? "公式用 $…$ 标记。选中文字可切换为公式。" : "可直接修改 LaTeX，预览会同步更新";
  $("example").textContent=mode==="mixed" ? "试用混写样例" : "试用手写样例";
  updateMark();
  $("run").textContent = busy ? "识别中…" : "开始识别";
  input.readOnly = busy;
  for (const b of document.querySelectorAll("#palette button,#choices button")) b.disabled = busy;
}
function switchTo(value) {
  if (value===mode || busy) return;
  mode = value;
  for (const name of Object.keys(labels)) $(name).setAttribute("aria-pressed", name === mode);
  $("glyph").textContent = {mixed:"设 E 可测，x ∈ E",symbol:"μ　∈　∫",formula:"∫ᴇ  f(x) dμ"}[mode];
  $("hint").querySelector("b").textContent = "在这里写" + {mixed:"一行笔记",symbol:"一个符号",formula:"一条公式"}[mode];
  $("choices").hidden = true;
  preview();
  if (input.value) message("已切换模式，点击开始识别可更新结果。");
  refresh();
}
function draw() {
  ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.fillStyle = ctx.strokeStyle = "#172d2a";
  ctx.lineWidth = 8;
  ctx.lineCap = ctx.lineJoin = "round";
  for (const stroke of strokes) {
    ctx.beginPath();
    ctx.arc(stroke[0][0],stroke[0][1],4,0,Math.PI*2);
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(...stroke[0]);
    for (const point of stroke) ctx.lineTo(...point);
    ctx.stroke();
  }
}
function point(e) {
  const box = canvas.getBoundingClientRect();
  return [(e.clientX-box.left)*canvas.width/box.width, (e.clientY-box.top)*canvas.height/box.height];
}
canvas.onpointerdown = e => {
  if (busy || drawing !== null || e.button !== 0) return;
  canvas.setPointerCapture(e.pointerId);
  drawing = e.pointerId;
  strokes.push([point(e)]);
  if (!edited) resetOutput();
  draw();
  refresh();
};
canvas.onpointermove = e => {
  if (drawing !== e.pointerId) return;
  strokes[strokes.length-1].push(point(e));
  draw();
};
canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = e => {
  if (drawing === e.pointerId) drawing = null;
};
function load(next) {
  if (next && (!["image/png","image/jpeg","image/webp"].includes(next.type) || next.size>15*1024*1024)) {
    message("请选择 15 MB 以内的 PNG、JPG 或 WebP。", true);
    return false;
  }
  if (!confirmReplace()) return false;
  if (url) URL.revokeObjectURL(url);
  strokes.length = 0;
  drawing = null;
  image = next;
  url = next ? URL.createObjectURL(next) : "";
  if (next) $("image").src = url;
  else $("image").removeAttribute("src");
  draw();
  resetOutput();
  refresh();
  return true;
}
function insertChoice(latex, collection) {
  const button = document.createElement("button");
  button.title = latex;
  button.setAttribute("aria-label",latex);
  const glyph = document.createElement("span");
  render(glyph,latex);
  button.appendChild(glyph);
  button.onclick = () => {
    if (busy) return;
    if (collection === "choices") input.value = latex;
    else if (mode==="mixed" && !(input.value.slice(0,input.selectionStart).split("$").length%2===0)) {
      input.setRangeText("$"+latex+"$",input.selectionStart,input.selectionEnd,"end");
      input.focus();
    } else {
      const prefix = /\\[a-zA-Z]+$/.test(input.value.slice(0,input.selectionStart)) && /^[A-Za-z]/.test(latex);
      const suffix = /\\[a-zA-Z]+$/.test(latex) && /^[A-Za-z]/.test(input.value.slice(input.selectionEnd));
      input.setRangeText((prefix?" ":"")+latex+(suffix?" ":""),input.selectionStart,input.selectionEnd,"end");
      input.focus();
    }
    edited = true;
    message("已修改，请对照原稿核对。");
    preview();
  };
  $(collection).appendChild(button);
}
async function run() {
  if (busy || (!image && !strokes.length) || !confirmReplace()) return;
  busy = true;
  refresh();
  message("正在本机识别…");
  try {
    const blob = image || await new Promise(resolve => canvas.toBlob(resolve,"image/png"));
    const response = await fetch(mode==="mixed" ? "/mixed" : "/math?mode=" + mode, {method:"POST",body:blob});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    resetOutput();
    input.value = mode==="mixed" ? data.text : data.latex;
    $("timing").textContent = labels[mode] + " · " + data.elapsed_ms + " ms";
    if (mode==="mixed") {
      const options = [["混写结果",data.text],["纯文字候选",data.plain]];
      for (const alt of data.alternatives||[]) options.push(["数学候选",alt]);
      for (const [name,value] of options) {
        if (!value || (name==="纯文字候选" && value===data.text)) continue;
        const b=document.createElement("button");
        b.title = value;
        if (name==="数学候选") render(b,value.slice(1,-1));
        else b.textContent=name;
        b.onclick=()=>{
          if (!confirmReplace()) return;
          input.value=value;
          edited=false;
          message("已切换候选，请对照原稿核对。");
          preview();
        };
        $("choices").append(b);
      }
      $("choices").hidden=$("choices").childElementCount<2;
      message(data.warnings.join(" ") || "请核对变量和上下标。选中原文可调整公式范围。");
    } else if (mode==="symbol") {
      $("choices").hidden = false;
      const label = document.createElement("small");
      label.textContent = "切换候选";
      $("choices").appendChild(label);
      for (const code of [data.latex, ...data.alternatives]) insertChoice(code,"choices");
      message("按分类得分排序，易混符号请结合上下文核对。");
    } else message("请重点核对上下标、括号和积分限。");
    preview();
  } catch (err) { message(err.message || "识别出错，请重试。",true); }
  finally { busy = false; refresh(); }
}
for (const name of Object.keys(labels)) $(name).onclick = () => switchTo(name);
$("mark").onclick = () => {
  let a=input.selectionStart, b=input.selectionEnd;
  const s=input.value;
  if (a===b || busy) return;
  let chosen=s.slice(a,b);
  if (/^\$[^$]+\$$/.test(chosen)) chosen=chosen.slice(1,-1);
  else if (!chosen.includes("$") && (s.slice(0,a).match(/(?<!\\)\$/g)||[]).length%2) {
    a=s.lastIndexOf("$",a-1);
    b=s.indexOf("$",b)+1;
    if (!b) return message("请先补全公式标记。",true);
    chosen=s.slice(a+1,b-1);
  } else if (/[$\n]/.test(chosen)) return message("请一次选择一个完整的文字或公式片段。",true);
  else chosen="$"+chosen+"$";
  input.setRangeText(chosen,a,b,"select");
  edited=true;
  input.focus();
  message("已调整公式范围。");
  preview();
};
input.onselect=updateMark;
document.addEventListener("selectionchange",updateMark);
$("erase").onclick = () => load(null);
$("undo").onclick = () => {
  strokes.pop();
  if (!edited) resetOutput();
  draw();
  refresh();
};
$("upload").onclick = () => $("file").click();
$("file").onchange = e => {
  if (e.target.files[0] && !busy) load(e.target.files[0]);
  e.target.value = "";
};
$("example").onclick = async () => {
  const group = mode;
  const id = examples[group][position[group] % examples[group].length];
  try {
    const response = await fetch("/ink/" + id);
    if (!response.ok) throw new Error();
    const blob = await response.blob();
    if (mode===group && !busy && load(blob)) {
      position[group]++;
      await run();
    }
  } catch { message("样例不可用，请运行 math_assets.py。",true); }
};
$("run").onclick = run;
input.oninput = () => { edited=true; message(""); preview(); };
$("copy").onclick = async () => {
  try { await navigator.clipboard.writeText(input.value); edited=false; message("已复制识别结果。"); }
  catch { input.select(); message("请按 Ctrl+C 复制。"); }
};
window.onpaste = e => {
  if (e.clipboardData.files[0] && !busy) { e.preventDefault(); load(e.clipboardData.files[0]); }
};
window.ondragover = e => e.preventDefault();
window.ondrop = e => {
  e.preventDefault();
  if (e.dataTransfer.files[0] && !busy) load(e.dataTransfer.files[0]);
};
for (const token of tools`\mu \nu \sigma \lambda \epsilon \varepsilon \delta \Omega \mathbb{R} \mathcal{B} \emptyset \in \notin \subset \subseteq \cup \cap \bigcup \bigcap \setminus \forall \exists \int \sum \infty \lim \limsup \liminf \sup \inf \to \leq \geq`.split(" ")) {
  insertChoice(token,"palette");
}
refresh();
