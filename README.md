# 墨读 · 中文手写识别

从手写笔记照片或单行裁图中提取文字，在本机对照原图校对并导出 TXT。当前使用开源模型推理，支持中文横排为主的图片。暂未实现作者鉴别、实时笔迹轨迹输入、公式转 LaTeX 或复杂分栏重排。

[查看 GitHub 项目、大厂技术报告、样例实测与实验计划](docs/research.md)

## 在 Windows 上打开

双击 `start.cmd`。启动器优先复用本机已运行的服务，否则创建虚拟环境并启动 [本地页面](http://127.0.0.1:8765/)。在当前计算机已装好依赖和两档模型。新机器建议安装 Python 3.12 x64，首次安装依赖和获取模型需联网。命令行也可启动。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe app.py --open
```

- 手写照片选择 **整页**。拖放、粘贴或选择静态 JPG、PNG、WebP，点“开始识别”。单张最多 15 MB、2500 万像素。
- 已裁好的文字选择 **单行**，尽量让图中只留一行，方向保持正向。默认 Small 响应较快。切换 Medium 后点“重新识别”，整页模式下仅更换识别器。
- 点击原图文字框可定位结果，编辑文字时对应区域高亮。橙色表示模型分数低于 90%，高分也可能认错。复制与导出使用校对后的文字。关闭页面前请导出，修改不会自动保存。
- 服务仅监听 `127.0.0.1`。图片在本机内存中处理，不调用云端 OCR。模型缓存、样例、标注及运行结果均由 Git 忽略。自行导出的文件由浏览器保存，请勿放进源码目录。前台服务可按 Ctrl+C 停止。

## 样例与命令行

```powershell
# 可选，下载并校验公开示例，跑两档模型并将结果写入 outputs
.\.venv\Scripts\python.exe samples.py
# 已取得示例后，刷新页面即可在整页、单行模式分别试用
.\.venv\Scripts\python.exe ocr.py data\aliyun-example.png --mode page --size small --json
.\.venv\Scripts\python.exe ocr.py data\intel\000004.jpg --mode line --size medium
.\.venv\Scripts\python.exe -m unittest -v
```

示例来自 [Intel 中文手写行项目](https://github.com/intel/handwritten-chinese-ocr-samples) 与 [阿里云通用手写体文档](https://help.aliyun.com/zh/ocr/developer-reference/api-ocr-api-2021-07-07-recognizehandwriting)。仓库不分发第三方图片或模型。`samples.py` 将下载内容放在 `data/`，重复运行会更新 `outputs/` 中同名的样例结果。缺少样例时，两个真实图片测试会跳过，不影响本地图片识别。

## 用自己的标注评估

创建 UTF-8 文件 `data/truth.tsv`。每行是相对标注文件的图片路径、一个制表符、人工核对的原文，不带标题行。整页参考文本按阅读顺序合在一行。请将原稿错别字也按原样录入。

```text
lines/001.jpg	今天下雨。
lines/002.jpg	明天见！
```

```powershell
.\.venv\Scripts\python.exe evaluate.py data\truth.tsv --mode line --size small
.\.venv\Scripts\python.exe evaluate.py data\truth.tsv --mode line --size medium
```

`cer` 为所有样本的字符编辑距离之和除以参考文本总字符数，越低越好。`exact_match` 为完全匹配的样本占比。两项均忽略空白，保留标点、大小写和繁简差异。未检测到文字按空串计分。另报首张耗时和随后样本的耗时中位数。评测脚本不会自动把模型预测用作参考文本。

模型见 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)，推理实现见 [RapidOCR](https://github.com/RapidAI/RapidOCR)。当前为 CPU 推理基线，未做定制训练。
