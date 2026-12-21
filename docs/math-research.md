# 手写数学符号与公式识别调研

2026 年 12 月 21 日 · 实变函数与测度论

这里记录最初的最近邻检索与公式识别基线。后续的核岭分类器、混合识别流程及同划分比较见[单行识别记录](recognition.md)。

## 哪些错误最值得研究

在 `x\in E` 与 `\epsilon>0` 中，手写的属于号和 epsilon 可能很像。单符号分类器只能看笔迹，而一条公式提供了相邻变量和关系符。上下文也会带来风险，模型可能自动补全一个常见公式，甚至漏掉作者刻意写出的条件。

我们将任务分成三层。

| 任务 | 例子 | 怎么判断对错 |
| --- | --- | --- |
| 单个符号 | `\mu`、`\nu`、`\sigma`、`\emptyset`、`\subseteq` | 第一个候选和前三个候选的命中率，按书写者和符号类别统计混淆 |
| 二维公式 | `\mu(\bigcup_{n=1}^{\infty}E_n)`、`\int_E f\,d\mu` | 符号是否正确，上下标、积分域、嵌套分组是否属于正确的运算符 |
| 整页笔记 | 定理、中文证明、行内公式、跨行推导 | 漏检、公式区域完整性、阅读顺序、公式转写正确性分别计量 |

当前实现覆盖前两层。第三层需要额外的版面定位和公式切分，现有中文 OCR 页面只作为独立工具保留。

## GitHub 和企业技术资料

| 来源 | 可以复用的部分 | 对实变函数手稿的意义 |
| --- | --- | --- |
| Google [MathWriting 论文](https://arxiv.org/abs/2404.10690)、[代码与数据](https://github.com/google-research/google-research/tree/master/mathwriting)、[格式说明](https://github.com/google-research/google-research/blob/master/mathwriting/archive_readme.md) | InkML 笔迹、规范化 LaTeX、单独的 6,423 份符号笔迹。按官方资料，完整公式测试集有 7,644 条 | 同一份笔迹可分别测试轨迹与图像输入。单符号来自训练笔迹，不能直接当作官方独立测试集 |
| 好未来 [SAN 项目](https://github.com/tal-tech/SAN) 和 [论文](https://arxiv.org/abs/2203.01601) | 把 LaTeX 按语法组织成树，再按结构预测。作者同时发布 [HME100K](https://github.com/Phymond/HME100K)，包含真实场景手写公式 | 适合研究分母范围、上下标挂接、嵌套大括号。真实照片可用于检查从数位笔转向纸面拍摄时的差距 |
| 百度 [PaddleOCR 3.0 技术报告](https://arxiv.org/html/2507.05595v1) 和 [公式识别流程](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/formula_recognition.md) | 文档中先定位公式区域，再由 PP-FormulaNet 系列把裁图转成 LaTeX | 如果处理整页讲义，先区分漏掉了公式、裁坏了积分限或公式本身读错了 |
| [CoMER](https://github.com/Green-Wood/CoMER) 与 [BTTR](https://github.com/Green-Wood/BTTR) | 前者建模已读区域覆盖情况，后者用双向训练的 Transformer 识别手写表达式 | 比较嵌套条件的漏读与重复，关注长下标和相邻求和项 |
| [UniMERNet 论文](https://arxiv.org/abs/2404.15254) 与 [实现](https://github.com/opendatalab/UniMERNet) | UniMER-Test 将手写、屏幕截图和印刷公式分开，手写部分 HWE 有 6,332 个样本 | 单独看手写子集，避免大量印刷公式掩盖手写失败 |
| Wei Zhuo [screen2tex-student 模型说明](https://huggingface.co/wei2hu0/screen2tex-student) | 小型 INT8 编解码器，可在 CPU 上将一张单公式图片转为 LaTeX | 本项目实测的整式模型。模型卡列出的训练来源含 MathWriting、CROHME 和 HME100K，不能据此推断对个人笔记的泛化能力 |

本次实际运行了 MathWriting 笔迹检索和 screen2tex 公式推理，其他项目只做了资料核对。未购买或调用云端 OCR 服务。

## 单符号实验

`math_assets.py` 从 Google 完整压缩包头部流式读取 `symbols/`，不解包整个压缩包。按同一规则把笔划栅格化。标签仅用于建立样本索引和评估，不写入图像。`symbol_search.py` 用局部梯度方向直方图、低分辨率笔迹密度和余弦相似度检索，保留分数最高的三个不同标签。无需训练神经网络。

**划分方式**。从 6,423 个样本中去掉官方小样本包里的 100 个单符号。按类别对其余样本的 ID 做固定哈希排序，每类保留约五分之一作测试，保证每个类别至少有一个参考样本。参考库含 5,045 个样本、229 类。测试集中有 1,278 个样本、227 类。两个单例类没有测试样本。官方未发布书写者 ID，不能保证书写者独立。以下是本地样本级诊断。

| 数据范围 | 首选命中 | 前三候选命中 |
| --- | ---: | ---: |
| 全部预留样本 | 714 / 1,278（55.9%） | 1,027 / 1,278（80.4%） |
| 其中 25 类实变函数常见符号 | 81 / 138（58.7%） | 115 / 138（83.3%） |
| 从索引与划分中排除的 100 个摘录符号 | 56 / 100 | 78 / 100 |

25 类范围在 `evaluate_math.py` 的 `focus` 中列出，包含积分、量词、集合关系和希腊字母。该分组用于探索，具体每类只有数个样本。对照实验中，通用公式解码器处理同样的 100 个摘录符号，按 LaTeX 词元完全一致计有 35 个匹配。它使用开放词表，单符号检索只在 229 个标签内选择，两种任务的约束不同。

**错误定位**。4 个 `\in` 中仅 1 个首选正确，另外 3 个首选分别是 `\epsilon`、`F`、`c`，但 4 个都能在前三候选找到。5 个 `\subseteq` 中有 2 个首选正确，有 2 个被猜成 `\le`。这提示应保留候选，并用整条公式判断上下文。`\bigcup` 与 `\cup` 这样的差异在孤立小图中很难判定，字形大小和上下界位置都值得保留。

## 公式实验

本机使用 i7-13620H，ONNX Runtime 采用 CPU、算子内 4 线程。使用 screen2tex 20.9M student 的 INT8 编码器和普通缓存解码器，贪心生成，最多 256 步。不进行语义纠错或根据参考答案修复输出。KaTeX 仅用于显示。未训练、微调或占用 GPU。

| 范围 | 结果 |
| --- | --- |
| MathWriting 官方摘录中 `test/` 的全部 100 条 | 49 条 LaTeX 词元完全一致 |
| 参考词元与编辑数 | 共 1,858 个参考词元，183 次编辑，词元错误率 9.85% |
| 除首张以外 99 条的本机识别时间中位数 | 72.5 ms，含图像解码与模型执行，不含笔迹栅格化和网页传输 |

按标注的 `normalizedLabel` 比较，忽略空白，反斜杠命令作为一个词元，保留花括号、上下标和标点。严格匹配会把多余分组也记为差异。没有用数学等价判断替代原文转写判断。此处未运行完整官方测试集，也没有专门的实变函数课程笔记测试集。

**可复查的验证集案例**。下列演示均取自 `valid/`，不计入上述 100 条测试。

| 样本 ID | 标注和实际表现 |
| --- | --- |
| `000453d57c3d334d` | `\int_{E}f(x)\mu(dx)` 完整读出，积分域和测度符号都正确 |
| `012c517a05e2c2d4` | 参考为 `\int x^{k}d\mu(x)=m_{k}`。输出在 `x^{k}` 外多了一层花括号，数学显示相同，严格匹配失败 |
| `00061be0501a1fa8` | 标注的并集下标是 `\sigma\in\sigma(T_{0})`，模型只输出 `\sigma\in\sigma`。漏掉的条件改变了数学内容 |
| `00235ec3dee919dd` | 上下限分别为无穷和零的正弦积分，模型保留了上下限、分子和分母 |

## 下一步研究问题

**在不增加无依据改写的条件下，公式上下文能否缓解手写关系符和希腊字母的混淆？**

1. 选取 `\in / \epsilon`、`\nu / v`、`\mu / u`、`\subseteq / \le`、`\emptyset / \phi` 五组。按书写者分别采集孤立符号和含该符号的短公式。保留不常见但书写明确的反例，避免模型只靠猜常见公式得分。
2. 从同一条公式标出目标符号。对照单符号裁图、原始完整公式、遮去相邻非目标内容的公式，保持目标符号像素一致。固定同一识别器、输入大小和解码预算，另列当前检索器作为基线。
3. 以目标符号正确率、无依据替换率、上下标归属错误和推理延迟为主要指标。按书写者分组比较。若完整上下文只在常见写法上有效，或增加无依据替换，则不能声称改善了忠实转写。

先做少量人工标注的诊断。若错误集中在区域丢失或笔迹过细，优先验证裁切与分辨率。若上下文确实有稳定收益，再考虑训练阶段的结构约束。

## 复现与来源

运行 `python math_assets.py` 和 `python evaluate_math.py`。逐样本预测与指标汇总保存在 `outputs/symbol-evaluation.json`、`outputs/mathwriting-test.json` 和 `outputs/mathwriting-symbols.json`。最后一个文件是公式解码器在孤立符号上的额外对照。原始图片、权重、索引、逐条预测均留在本地。

[Google 数据许可说明](https://github.com/google-research/google-research/blob/master/mathwriting/archive_readme.md) 标明默认 CC BY-NC-SA 4.0，另列出源于 Wikipedia 的表达式条款。[Wei Zhuo 模型卡](https://huggingface.co/wei2hu0/screen2tex-student) 标明权重为 CC BY-NC-SA 4.0。当前配置用于非商业研究。KaTeX 使用本地缓存的发行包并保留 MIT 许可文件。
