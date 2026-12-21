# 墨读 · 混合手写笔记中的数学识别

**同一笔迹在这里表示数学，还是普通文字？** 例如 `Let a be a real number.` 中，第一个 a 是变量，第二个 a 是冠词。识别器即使抄对整句话，也可能把数学标记放错位置。

[阅读研究动机、同一笔迹对照实验与复现方法](docs/context.md) · [文字和公式转写实验](probe_context.py) · [自动检测公式范围实验](probe_regions.py)

当前网页仍由使用者选择文字、单个符号或完整公式。自动判断数学范围的实验在命令行单独运行。网页支持画板书写、粘贴或上传静态图片，在本机生成 LaTeX、查看排版并手动校对。模型不会证明公式或检查数学正确性。

**[阅读数学识别调研、实验结果与案例](docs/math-research.md)** · [本机数学识别](http://127.0.0.1:8765/) · [原中文文字识别](http://127.0.0.1:8765/text)

| 模式 | 输入与操作 |
| --- | --- |
| 单个符号 | 在白底上写一个符号，例如 ∈、σ、μ、∫、⊆。从 229 类标签中检索三个不同候选，点击候选可替换结果 |
| 完整公式 | 一次写一条，保留积分限、上下标及分式结构。点“试用手写样例”可依次体验测度积分、反常积分、矩与带下标的并集 |

识别后可在编辑框修改代码，点击常用符号插入光标处。预览由本地 KaTeX 渲染。请检查易混符号及上下标，特别留意缺失的条件。若要识别含多行证明的笔记，请先裁出单个公式。

**基线表现**。本地划分的 1,278 个孤立符号中，首选命中 55.9%，前三候选命中 80.4%。在 Google MathWriting 摘录的 100 条测试公式中，49 条与参考 LaTeX 词元完全一致。尚未验证个人手稿或手机拍摄的整页笔记。详细口径见[实验记录](docs/math-research.md)。

## 在 Windows 上打开

双击 `start.cmd`。启动器优先复用本机已运行的服务，否则在项目内建立虚拟环境，准备资源并启动页面。新机器建议使用 Python 3.12 x64，首次安装需要能访问 PyPI、Hugging Face、Google Cloud Storage 和 npm。可用以下命令手动启动。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe math_assets.py
.\.venv\Scripts\python.exe app.py --open
```

服务只监听 `127.0.0.1`，原稿在本机内存中处理。数学识别依赖与模型准备好后可离线使用。预览和修改不会自动保存，关闭页面前请复制 LaTeX。

## 数学识别实验

```powershell
.\.venv\Scripts\python.exe math_ocr.py data\symbol.png --mode symbol
.\.venv\Scripts\python.exe math_ocr.py data\formula.jpg --mode formula
.\.venv\Scripts\python.exe evaluate_math.py
.\.venv\Scripts\python.exe -m unittest -v
```

前两行路径是自备图片的示例。评测独立使用公开样例，输出到 `outputs/`。权重、原始笔迹、缓存与预测结果不随仓库分发。`math_assets.py` 校验并缓存 [Google MathWriting](https://github.com/google-research/google-research/tree/master/mathwriting)、[Wei Zhuo 的 screen2tex-student](https://huggingface.co/wei2hu0/screen2tex-student) 和 [KaTeX](https://katex.org/)。数据和权重受非商业使用等条款约束，详见调研文档。

## 保留的中文文字识别功能

[中文手写 OCR 前期调研](docs/research.md) · [打开文字识别](http://127.0.0.1:8765/text)

- 手写照片选择 **整页**。拖放、粘贴或选择静态 JPG、PNG、WebP，点“开始识别”。单张最多 15 MB、2500 万像素。
- 已裁好的文字选择 **单行**，尽量让图中只留一行，方向保持正向。默认 Small 响应较快。切换 Medium 后点“重新识别”，整页模式下仅更换识别器。
- 点击原图文字框可定位结果，编辑文字时对应区域高亮。橙色表示模型分数低于 90%，高分也可能认错。复制与导出使用校对后的文字。关闭页面前请导出，修改不会自动保存。
- 服务仅监听 `127.0.0.1`。图片在本机内存中处理，不调用云端 OCR。模型缓存、样例、标注及运行结果均由 Git 忽略。自行导出的文件由浏览器保存，请勿放进源码目录。前台服务可按 Ctrl+C 停止。

### 文字识别样例与命令行

```powershell
# 可选，下载并校验公开示例，跑两档模型并将结果写入 outputs
.\.venv\Scripts\python.exe samples.py
# 已取得示例后，刷新页面即可在整页、单行模式分别试用
.\.venv\Scripts\python.exe ocr.py data\aliyun-example.png --mode page --size small --json
.\.venv\Scripts\python.exe ocr.py data\intel\000004.jpg --mode line --size medium
.\.venv\Scripts\python.exe -m unittest -v
```

示例来自 [Intel 中文手写行项目](https://github.com/intel/handwritten-chinese-ocr-samples) 与 [阿里云通用手写体文档](https://help.aliyun.com/zh/ocr/developer-reference/api-ocr-api-2021-07-07-recognizehandwriting)。仓库不分发第三方图片或模型。`samples.py` 将下载内容放在 `data/`，重复运行会更新 `outputs/` 中同名的样例结果。缺少样例时，两个真实图片测试会跳过，不影响本地图片识别。

### 用自己的标注评估文字识别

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
