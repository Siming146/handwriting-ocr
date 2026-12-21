"use strict";
const $ = id => document.getElementById(id);
const canvas = document.querySelector("canvas");
const ctx = canvas.getContext("2d");
const input = $("latex");
const examples = {symbol:["element","sigma","integral","epsilon","subset"],
                  formula:["measure","limit","moment","union"]};
const position = {symbol:0,formula:0};
const tools = String.raw;
let mode = "symbol", image = null, url = "", busy = false, edited = false, drawing = null;
const strokes = [];
const help = {
  symbol: "每次写一个符号，如 μ、σ、∈ 或 ∫。",
  formula: "每次写一条公式，保留分式、上下标和积分限的位置。"
};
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
function preview() {
  const text = input.value.trim();
  $("copy").disabled = !text;
  for (const child of $("choices").querySelectorAll("button")) {
    child.setAttribute("aria-pressed", child.title === text);
  }
  if (!text) $("preview").textContent = "识别后在这里查看结果";
  else if (!render($("preview"), text, true)) message("请检查 LaTeX 命令、参数和括号。",true);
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
  return !edited || confirm("继续会替换已编辑的 LaTeX，是否继续？");
}
function refresh() {
  const ready = image || strokes.length;
  $("undo").disabled = busy || !strokes.length;
  $("erase").disabled = $("run").disabled = busy || !ready;
  $("hint").hidden = !!ready;
  $("image").hidden = !image;
  $("source").textContent = help[mode];
  canvas.hidden = !!image;
  for (const id of ["symbol","formula","upload","example"]) $(id).disabled = busy;
  $("run").textContent = busy ? "识别中…" : "开始识别";
  input.readOnly = busy;
  for (const b of document.querySelectorAll("#palette button,#choices button")) b.disabled = busy;
}
function switchTo(value) {
  if (value===mode || busy) return;
  mode = value;
  for (const name of ["symbol","formula"]) $(name).setAttribute("aria-pressed", name === mode);
  $("glyph").textContent = mode==="symbol" ? "μ　∈　∫" : "∫ᴇ  f(x) dμ";
  $("hint").querySelector("b").textContent = mode==="symbol" ? "在这里写一个符号" : "在这里写一条公式";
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
    else {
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
    const response = await fetch("/math?mode=" + mode, {method:"POST",body:blob});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    resetOutput();
    input.value = data.latex;
    $("timing").textContent = (mode==="symbol"?"单符号":"公式") + " · " + data.elapsed_ms + " ms";
    if (mode==="symbol") {
      $("choices").hidden = false;
      const label = document.createElement("small");
      label.textContent = "切换候选";
      $("choices").appendChild(label);
      for (const code of [data.latex, ...data.alternatives]) insertChoice(code,"choices");
      message("按笔迹相似度排序，易混符号请结合上下文核对。");
    } else message("请重点核对上下标、括号和积分限。");
    preview();
  } catch (err) { message(err.message || "识别出错，请重试。",true); }
  finally { busy = false; refresh(); }
}
$("symbol").onclick = () => switchTo("symbol");
$("formula").onclick = () => switchTo("formula");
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
  try { await navigator.clipboard.writeText(input.value); edited=false; message("LaTeX 已复制。"); }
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
