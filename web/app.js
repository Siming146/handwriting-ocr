"use strict";
const $ = id => document.getElementById(id);
const demos = {};
let mode = "page", file = null, url = "", busy = false, edited = false, messageTimer;
const fields = () => Array.from($("rows").querySelectorAll("textarea"));
const transcript = () => fields().map(x => x.value).join("\n");

function notify(text) {
  clearTimeout(messageTimer);
  $("notice").textContent = text;
  $("notice").hidden = false;
  messageTimer = setTimeout(() => $("notice").hidden = true, 4000);
}

function setMode(value) {
  mode = value;
  $("sample").hidden = !demos[mode];
  $("sample").textContent = mode === "page" ? "试用整页笔记" : "试用单行手写样例";
  for (const name of ["page", "line"]) $(name).setAttribute("aria-pressed", name === mode);
  $("tip").textContent = mode === "line" ? "适合已经裁好的单行文字，跳过检测" : "适合笔记、作业和多行文稿";
}

function updateCount() {
  const text = transcript();
  $("count").textContent = text ? Array.from(text.replace(/\s/g, "")).length + " 字" : "";
  $("copyText").disabled = $("save").disabled = busy || !text.trim();
}

function resetResults() {
  edited = false;
  $("boxes").replaceChildren();
  $("rows").replaceChildren();
  $("empty").hidden = false;
  $("empty").querySelector("strong").textContent = "等待识别";
  $("empty").querySelector("p").textContent = "识别完成后，可在这里逐行校对文字";
  $("rows").hidden = true;
  $("stats").textContent = "";
  $("run").querySelector("span").textContent = "开始识别";
  updateCount();
}

function allowReplace() {
  return !edited || confirm("校对内容还未导出，继续将替换当前结果。");
}

function selectFile(next) {
  if (busy || (next && !["image/jpeg","image/png","image/webp"].includes(next.type))) {
    if (!busy) notify("请选择 JPG、PNG 或 WebP 图片");
    return false;
  }
  if (next && next.size > 15 * 1024 * 1024) {
    notify("图片不能超过 15 MB");
    return false;
  }
  if (!allowReplace()) return false;
  resetResults();
  if (url) URL.revokeObjectURL(url);
  file = next;
  url = next ? URL.createObjectURL(next) : "";
  $("intro").hidden = !!next;
  $("drop").classList.toggle("ready", !!next);
  for (const id of ["preview", "change", "actions"]) $(id).hidden = !next;
  if (next) {
    $("source").src = url;
    $("filename").textContent = next.name;
  } else {
    $("source").removeAttribute("src");
    $("filename").textContent = "";
  }
  return true;
}

function showResult(data) {
  resetResults();
  const total = data.lines.length;
  const label = data.mode === "line" ? "单行" : "整页";
  $("stats").textContent = label + " · " + data.recognizer.split("_")[1] + " · " + data.elapsed_ms + " ms";
  $("run").querySelector("span").textContent = "重新识别";
  if (!total) {
    $("empty").querySelector("strong").textContent = "未识别到文字";
    $("empty").querySelector("p").textContent = "请换用更清晰的原稿，或裁出单行重试";
    return;
  }
  $("rows").hidden = false;
  $("empty").hidden = true;
  $("boxes").setAttribute("viewBox", "0 0 " + data.width + " " + data.height);
  data.lines.forEach(({text, score, box}, index) => {
    const row = document.createElement("div");
    row.className = "row";
    const number = document.createElement("span");
    number.textContent = String(index + 1).padStart(2, "0");
    const field = document.createElement("textarea");
    field.rows = 1;
    field.value = text;
    field.spellcheck = false;
    field.setAttribute("aria-label", "第 " + (index+1) + " 行");
    const badge = document.createElement("small");
    badge.textContent = (score * 100).toFixed(1) + "%";
    badge.title = "原始模型分数，仅供校对参考";
    badge.classList.toggle("low", score < 0.9);
    row.append(number, field, badge);
    $("rows").append(row);
    field.addEventListener("input", () => {
      edited = true;
      badge.textContent = field.value === text ? (score * 100).toFixed(1) + "%" : "已改";
      updateCount();
    });
    if (box) {
      const polygon = document.createElementNS("http://www.w3.org/2000/svg","polygon");
      polygon.setAttribute("points", box.map(pt => pt.join(",")).join(" "));
      polygon.addEventListener("click", () => {
        field.focus();
        field.scrollIntoView({block:"nearest"});
      });
      field.addEventListener("focus", () => polygon.classList.add("current"));
      field.addEventListener("blur", () => polygon.classList.remove("current"));
      $("boxes").append(polygon);
    }
  });
  $("rows").scrollTop = 0;
}

async function run() {
  if (!file || busy || !allowReplace()) return;
  busy = true;
  const controls = ["run","file","replace","clear","page","line","size"];
  controls.forEach(key => $(key).disabled = true);
  fields().forEach(item => item.readOnly = true);
  $("run").querySelector("span").textContent = "识别中…";
  updateCount();
  try {
    const response = await fetch("/ocr?mode=" + mode + "&size=" + $("size").value, {
      method:"POST", body:file
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    showResult(data);
  } catch (error) {
    $("run").querySelector("span").textContent = "重试";
    notify(error.message === "Failed to fetch" ? "服务连接失败，请重新启动本机服务" : error.message);
  } finally {
    busy = false;
    controls.forEach(key => $(key).disabled = false);
    fields().forEach(item => item.readOnly = false);
    updateCount();
  }
}

$("page").onclick = () => setMode("page");
$("line").onclick = () => setMode("line");
$("choose").onclick = $("replace").onclick = () => $("file").click();
$("clear").onclick = () => selectFile(null);
$("file").onchange = e => {
  if (e.target.files.length) selectFile(e.target.files[0]);
  e.target.value = "";
};
$("run").onclick = run;
$("copyText").onclick = async () => {
  try {
    await navigator.clipboard.writeText(transcript());
    notify("文字已复制");
  } catch { notify("浏览器未允许复制，请导出 TXT"); }
};
$("save").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([transcript()], {type:"text/plain;charset=utf-8"}));
  link.download = file.name.replace(/\.[^.]*$/, "") + "-识别.txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
window.addEventListener("paste", event => {
  const image = event.clipboardData.files[0];
  if (image) { event.preventDefault(); selectFile(image); }
});
window.ondragover = event => event.preventDefault();
window.ondrop = event => {
  event.preventDefault();
  $("drop").classList.remove("active");
  if (event.dataTransfer.files.length) selectFile(event.dataTransfer.files[0]);
};
$("drop").ondragover = () => $("drop").classList.add("active");
$("drop").ondragleave = () => $("drop").classList.remove("active");
$("sample").onclick = () => {
  if (demos[mode] && selectFile(demos[mode])) run();
};
for (const [key, name] of [["line","Intel-000004.jpg"], ["page","Aliyun-example.png"]]) {
  fetch("/sample." + name.split(".").pop()).then(async response => {
    if (response.status !== 200) return;
    const data = await response.blob();
    demos[key] = new File([data], name, {type:data.type});
    if (mode === key) setMode(mode);
  }).catch(() => {});
}
