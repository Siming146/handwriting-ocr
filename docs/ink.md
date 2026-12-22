# 笔记里的手写轨迹识别

## 试用和导入

- 电脑上打开[本机手写笔记](http://127.0.0.1:8765/)。下载[离线版](http://127.0.0.1:8765/tablet)或将 `outputs/modu-ink.html` 复制到平板，在支持本地 JavaScript 的浏览器打开。系统文件预览器可能禁用脚本。文件内嵌模型、脚本和中文模板，启用形状模型、词频和局部轨迹分类后约 8.28 MB。请勿将包含私人笔迹或个人权重的文件提交到仓库。
- 点“混写示例”切换三条合成笔迹。中文、英文和数学会在同一行内分色。点“连笔示例”查看一笔跨两个类别的情况，选中局部轨迹可单独改标。点“公式示例”可回放公开数据里的真实公式。详见[行内分段与评测](roles.md)。
- 直接书写时先试 `x ∈ E`，稍停后点击结果里的字符，查看对应的原笔画。只框选中间几笔，观察没有左右变量时的候选。页面使用提笔后约 380 毫秒的等待时间合并快速连写。浏览器能识别手写笔时可勾选“仅用笔”，忽略手掌和手指触摸。
- 支持的华为笔记版本可尝试从笔记的分享或导出菜单选择 hinote，具体选项参见[华为笔记分享和导出](https://consumer.huawei.com/cn/support/content/zh-cn16007782/)和[导出文件位置](https://consumer.huawei.com/cn/support/content/zh-cn16061498/)。打开“导入笔记”选择 `.hinote`。读取依赖文件内的 PENCILENGINE 手写层，不能直接访问另一个应用中正在写的笔迹。仅有图片或普通 PDF 时，此入口不尝试还原笔顺。手机备忘录、其他应用和其他系统版本可能没有这种导出选项。
- 混写和数学模式下长页自动分行识别。点击结果中的行号可高亮原笔迹。若上下标、补笔或相邻行混在一起，可框选一行或一个符号。点击“查看整页”退出选区。识别密集数学式可切换“数学”，避免先匹配汉字。单字模式请只框选一个字形。候选保留对应的笔画序号，支持点选和改标。回放采用等速，原笔迹不会被识别结果覆盖。
- 电脑本机页面可选“本机逐行复核”。点击后，浏览器将每行的横纵坐标交给本机 `/review-ink`。服务在内存中绘制行图，用文字模型返回的字符位置估计公式边界，从原始笔迹里取出对应的完整笔画给公式模型。初次使用可能需要下载模型。混写候选用 `$…$` 标出公式。没有分出公式且汉字不超过两个时，再尝试整行公式。可切换候选并直接编辑，复制时优先采用复核框内容。离线 HTML 不会发起复核请求，可导入已有复核结果。更新后需重新下载离线版。
- 本机复核依据文字模型识别出的关系符号、运算符和花括号等线索提取公式。字符位置不可靠、公式片段多于六个或没有找到线索时，保留整行结果。只有类别和笔画集合都与离线分段吻合时，复核文字才会更新相应片段。没有汉字的行可能误把英文当公式，文字模型已读成汉字的符号也可能漏检。模型没有利用前后行的定义判断变量，请核对大小写、上下标和范数。
- “保存笔迹”导出本页及其他页的轨迹和手动校正，文件可再次导入。保留原始华为文件，本站的 JSON 只保存手写数据和本站编辑信息，不包含华为笔记中的背景、图片、录音等。删除笔画后笔画序号会变，橡皮会清除本页文字校正和复核结果，保留其他笔画的类别标记。可以撤销。
- 若要检验特定用户的误判，优先保留同一页的原始笔迹文件、对应的人工转写和一段原速录屏。录屏帮助辨认停顿、分笔、补笔和修改，无法精确恢复触笔采样点与压力。笔迹里有个人信息时可只写一小段匿名样例。

## 输入和算法

1. [画板](../web/pen.js)从 Pointer Events 保存每次落笔到抬笔的一组 `[x,y,t,pressure]` 坐标。保留浏览器提供的合并事件，坐标向下为正。时间来自当前页面事件时钟，压力由设备和浏览器提供，缺失时不能用它推断真实力度。当前识别模型使用坐标、顺序、方向和分笔，未把压力或真实书写速度当成训练特征。
2. [笔记导入](../web/read-note.js)在浏览器内存中读取有页描述的 ZIP 和对应的笔画记录，另有 [Python 对照实现](../hinote.py)。限制 32 MiB、128 页、15,000 笔及 250,000 点。参考 [Huawei Notes Exporter](https://github.com/sduoafvuosbfsdad/Huawei-Notes-Exporter/tree/1c4c34142d40baefc1a11b96192912b6cd78f5fd)，保留 MIT 声明。该格式适配来自社区，未获得华为内部接口或兼容保证。
3. [长页分行](../web/ink-lines.js)结合回笔位置和相邻笔画的纵向距离确定行，再将短小的补笔归入邻近行。混写和数学模式超过 120 笔或 65,536 点时启用，过长的行会分批处理。主要面向从左到右的单栏笔记。[混写识别](../web/decode.js)在候选字块上按规范笔顺比对 3,755 个汉字模板。模板由 [Hanzi Writer Data](https://github.com/chanind/hanzi-writer-data) 2.0.1 的中线抽样生成，授权文本在离线文件内。英文采用有限词表和字母候选，变量用途结合普通文字线索和邻近运算符判断。连笔、非规范笔顺及词表外语句仍会出错。
4. [连续笔画分组](../ink_groups.py)在顺序相距不超过 6 笔的笔画对之间判断是否同属一个符号。用几何位置、笔划走向和相邻关系训练提升树，然后合并连通的笔画。若没有权重，回退到几何规则。
5. [单字模型](../trajectory.py)按每笔弧长重采样，提取笔画方向、位置、时序和笔画数，形成 463 维描述，做 229 类核岭分类。离线版用分行量化和权重残差，解码后两组浮点矩阵约 14 MB，整页运行的峰值内存未测。
6. 对有数学线索的片段，[连续公式模型](../train_ink_context.py)还使用笔迹相对行的位置、相邻笔画和尺寸，经过 160 单元隐藏层预测 75 类候选。模型由 CROHME 2012 训练集的 1,338 条去重公式、16,969 个符号训练 24 轮。网页的附加模型参数约 146 KB。模型得分未校准。浏览器内默认推理使用笔迹点序列，[本机复核](../review_ink.py)单独使用行图。

7. [汉字形状模型](../web/han-shape.js)把笔尖移动的长度累积到 8×8 个位置和 4 个方向。不同笔顺或同一线段上的断笔能给出近似的特征。训练使用公开模板的平移、错位、倾斜、抖动、漏笔和局部连笔模拟。两层网络将 256 个特征映射到 128 维后，按与各字向量的余弦相似度排序。强笔顺匹配、邻字形状及通用词频参与选择。纯数学模式跳过汉字形状候选。模型未使用真实中文笔记训练，连笔和罕见字仍可能出错。
8. [求和号检测](../web/ink-sums.js)检查一笔或两笔写成的折线及上下限的空间关系。在分行和分组时保留关联，识别后按 `∑_{下限}^{上限}` 排列，单个符号仍可选中。独立的 Σ 不强行加入上下限。未实现通用的二维公式解析和跨行推理。

## 如何理解结果

用[离线回归脚本](notebook-eval.md)对照两版。以下 CROHME 结果来自加入汉字形状和求和号规则之前的历史构建。当前构建未重新跑完整的 CROHME 表达式集。

| 检查 | 本机结果 | 可支持的结论 |
| --- | --- | --- |
| 公开华为笔记 hinote_1.0.5 样本 | 2 页、18 笔、1,166 点 | JS 与 Python 逐点相符，含自动图形。样本主要是试笔，验证读取能力 |
| [MathWriting](https://github.com/google-research/google-research/tree/master/mathwriting) 1,278 个留出单符号 | 网页单字模型首选 920（72.0%），前三 1,161（90.8%），原图片模型 844（66.0%）、1,079（84.4%） | 给定单个完整字形的识别。实变函数相关 25 类首选 103/138。按样本划分，未隔离书写者 |
| [CROHME 2012](https://www.isical.ac.in/~crohme/CROHME_data.html) 442 条去重数学表达式 | 仅分组模块 F1 为 89.72% | 只要求同一符号的笔画集合完全一致，不考察符号本身 |
| 同 442 条表达式，按网页混写流程同时要求分组和符号正确 | 关掉连续公式模型时微平均 F1 为 60.28%，开启时为 80.21% | 开启后 5,604 个预测中有 4,527 个与 5,684 个参考符号完全匹配 |
| 逐式检查每个符号的分组和身份 | 关掉连续公式模型时 16/442，开启时 103/442（23.3%） | 没有检查上下标、分式层级、阅读顺序或语义。不能作为整式 LaTeX 准确率 |

CROHME 按原始训练、测试顺序去重。训练分类器只使用训练数据。看过评测错例后调整过候选选择规则，以上结果用于开发对照，不能替代独立盲测。主要混淆仍有 `x/×`、`n/M`、`lim/W`。这两套识别数据均不能衡量真实中文、英文和数学混写时的角色判断准确率。

离线浏览器回归测试在 Windows Chrome 进行。模拟 6 笔输入 `x ∈ E`，整行结果为 `x ∈ E`，框选中间 2 笔首选为 `ε`，仍可切换到 `∈`。保存和重开 JSON 后结果一致。另用模拟手写笔检验压力字段记录。断网后读取公开华为文件、试写和修改均未请求 HTTP 资源。尚未在华为平板或原生华为笔记中验证。公开样本中每笔从零重新计时，无法精确还原笔间停顿。

PENCILENGINE 的 1.2 笔画记录存在 184 字节和 204 字节两种头部布局。读取器根据分段目录区分二者，并校验扩展记录长度和页尾。单元测试使用合成样本覆盖扩展记录、裁剪笔迹和损坏数据。能读出所有坐标仅说明导入完整，分行和转写需另行评估。

## 训练可选汉字模型

先运行一次 `build_tablet.py` 生成 `models/hanzi-v1.json`，再用安装 PyTorch 2 和 NumPy 的 Python 运行下面的训练命令。本机用 PyTorch 2.12.0+cu126 和 NumPy 1.26.0。未安装 CUDA 时可以指定 `--device cpu`。训练只读取笔顺模板，运行网页不需要 PyTorch。

```powershell
.\.venv\Scripts\python.exe build_tablet.py
python train_hanzi.py --steps 2400 --batch 768
.\.venv\Scripts\python.exe -m pip download --no-deps jieba==0.42.1 -d .cache
.\.venv\Scripts\python.exe build_tablet.py
```

量化后的权重保存到 `models/hanzi-shape-v1.json`。本机 RTX 4050 Laptop 单次运行约 13 秒，PyTorch 报告的峰值已分配显存约 92 MiB，不含 CUDA 上下文。词频步骤可跳过。构建时读取 [Jieba 0.42.1](https://pypi.org/project/jieba/0.42.1/) 的词典，只保留压缩字频和常见双字词，校验压缩包并把[许可](https://github.com/fxsjy/jieba/blob/v0.42.1/LICENSE)嵌入离线文件。启动中的旧版服务需重启以加载新增脚本路径。

## 复现

首先按 [README](../README.md) 准备项目虚拟环境和 MathWriting 数据。可选连续模型需要本地的 CROHME 2012 原始 `ICFHR_package.zip`，按数据发布方的条件获取，以下假定放在 `data/`。训练分组树需要额外的 scikit-learn，推理和导出无需安装它。Node 用于检查实际浏览器算法。

```powershell
.\.venv\Scripts\python.exe -m pip install scikit-learn
.\.venv\Scripts\python.exe train_ink_groups.py data\ICFHR_package.zip
.\.venv\Scripts\python.exe train_ink_context.py data\ICFHR_package.zip
.\.venv\Scripts\python.exe build_tablet.py
.\.venv\Scripts\python.exe evaluate_trajectory.py --node
.\.venv\Scripts\python.exe evaluate_tablet.py data\ICFHR_package.zip --no-context
.\.venv\Scripts\python.exe evaluate_tablet.py data\ICFHR_package.zip
.\.venv\Scripts\python.exe -m unittest -q
```

本机实验分组训练使用 scikit-learn 1.5.1，单独的训练环境与项目虚拟环境共用数值权重文件。公开 [HiNote 样本](https://github.com/sduoafvuosbfsdad/Huawei-Notes-Exporter/blob/1c4c34142d40baefc1a11b96192912b6cd78f5fd/tests/data/hinote-test-file.zip) 可放在 `.cache/hinote-study/tests/data/hinote-test-file.zip` 启用跨实现验证。样本、训练权重、用户笔记及独立 HTML 不随 Git 发布。此构建仅供本地非商业研究，另见 [MathWriting 许可](https://github.com/google-research/google-research/blob/master/mathwriting/archive_readme.md)。
