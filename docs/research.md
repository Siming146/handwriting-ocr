# 中文手写识别调研与首轮验证

调研日期为 2026 年 12 月 21 日。任务暂按“从手写照片或扫描件逐字转写”理解。重点是中文横排、忠实保留原文与便于人工校对。手写板实时输入需要笔画轨迹，判断书写者身份另属笔迹鉴别。

## 先看哪些资料

- **要把一页笔记变成文字**，先看 [百度 PP-OCRv6 的手写分类指标](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PP-OCRv6/PP-OCRv6.md) 和 [整页中文手写识别论文](https://arxiv.org/abs/2107.01547)。前者提供可部署的检测和识别模型，后者解释漏行、切断字、相邻行粘连为什么会拖累整页结果。
- **要研究模型为什么会认错字**，先看 [Intel 的中文手写行识别实现](https://github.com/intel/handwritten-chinese-ocr-samples) 和 [微软 TrOCR](https://www.microsoft.com/en-us/research/publication/trocr-transformer-based-optical-character-recognition-with-pre-trained-models/)。把同一行裁图交给不同识别器，才能把读字错误与定位错误分开。
- **要研究少量真数据能做什么**，先看 [Google 的手写识别系统论文](https://research.google/pubs/a-scalable-handwritten-text-recognition-system/)。如果已有书写轨迹，可以试验合成行图对真实照片的帮助。如果只有照片，先测目标书写者之间的差异。

## GitHub 实现与复现边界

| 项目 | 输入、方法和已有资源 | 对本项目的用途与局限 |
| --- | --- | --- |
| [PaddlePaddle / PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) 与 [RapidAI / RapidOCR](https://github.com/RapidAI/RapidOCR) | 前者提供检测与文字识别模型，后者提供包括 ONNX Runtime 在内的推理实现 | 已实测。整页先检测、判断行方向、再读字。裁好的单行跳过前两步。识别器可独立切换 |
| [Intel / handwritten-chinese-ocr-samples](https://github.com/intel/handwritten-chinese-ocr-samples) | 用卷积网络和 CTC 识别中文手写行，包含 PyTorch 训练、OpenVINO 部署与示例图 | 单行研究首选参考。Intel 已声明停止维护，本次仅使用其五张公开样例图 |
| [grsgth / 中文手写整页识别](https://github.com/grsgth/Offline-Chinese-Handwriting-Text-Page-Spotter-with-Text-Kernel) | 通过文本核心区域联合检测与识别，含 HWDB2 解码、训练和评测代码 | 可比较预测行框与标注行框。作者要求配置数据路径，权重另行获取 |
| [xyttyx / Chinese_OCR](https://github.com/xyttyx/Chinese_OCR) | CRNN + CTC，附 DGRL 格式转换与行图训练脚本 | 适合学习行识别的训练和对齐。作者使用自己的评测口径，不能拿其分数和整页 OCR 排名 |
| [microsoft / unilm · TrOCR](https://github.com/microsoft/unilm/blob/master/trocr/README.md) 和 [chineseocr / trocr-chinese](https://github.com/chineseocr/trocr-chinese) | 微软提供 Transformer 识别方案，社区项目另提供中文手写权重入口和 ONNX 测试 | 微软的 [handwritten 模型卡](https://huggingface.co/microsoft/trocr-base-handwritten) 标明 IAM 微调、单行输入。中文仓库需另核验权重、字典与数据划分 |
| [pavlo-melnyk / offline-HCCR](https://github.com/pavlo-melnyk/offline-HCCR) | 对切好的单个汉字做 3755 类分类 | 适用于字格、单字候选。连笔、多行照片需要额外切分 |

除已注明的本机测试外，其他仓库仅查阅了论文、文档或代码结构。链接到模型或数据不代表可以随仓库再发布，使用前须核对来源与授权。

## 企业技术报告、论文与工程实践

### 百度飞桨

[PaddleOCR 3.0 技术报告](https://arxiv.org/html/2507.05595v1) 讨论 PP-OCRv5 如何筛选和标注手写样本、训练时用辅助分支指导轻量识别网络，以及复杂书写的评估。它对数据清理有参考价值，特别是识别生僻字和不规范写法时如何复核标签。

[PP-OCRv6 论文](https://arxiv.org/abs/2606.13108) 给出了轻量模型的结构和计算开销。[官方分场景表](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PP-OCRv6/PP-OCRv6.md) 中中文手写的结果如下。

| 官方模型 | 中文手写检测 Hmean | 中文手写识别准确率 | 全场景识别加权平均 |
| --- | ---: | ---: | ---: |
| v6 tiny | 79.4% | 40.1% | 73.5% |
| v6 small | 80.5% | 57.6% | 81.3% |
| v6 medium | 83.7% | 62.1% | 83.2% |
| v5 server | 80.3% | 58.0% | 78.1% |

这是百度内部评测，检测 Hmean 衡量定位，识别准确率衡量读字。两者不能相乘得到整页准确率，也不能用 1 减去表格数字估计本项目的字符错误率。v6 medium 比 small 在中文手写识别上高 4.5 个百分点。这个差距值得在目标字迹上复测，实际成本见下文。

### Intel、Google 和微软

- [Intel 的中文手写识别论文](https://arxiv.org/abs/2006.15619) 研究纯卷积加 CTC，并把单字样本按文本模板拼接成训练行。可检验合成数据的收益能否延伸到真实连笔和不规则字间距。
- [Google Research 的离线手写系统](https://arxiv.org/abs/1904.09150) 研究将已有在线轨迹渲染为图像，以及把手写行识别器接入混合印刷和手写的 OCR 系统。另有 [Gboard 技术文章](https://www.research.google/blog/rnn-based-handwriting-recognition-in-gboard/)，它以带时间戳的触点序列建模，普通照片缺少这类信息。
- [Microsoft Research 的 TrOCR](https://www.microsoft.com/en-us/research/publication/trocr-transformer-based-optical-character-recognition-with-pre-trained-models/) 用视觉 Transformer 编码图像，再用文本 Transformer 生成序列。若引入这种模型，应另外检查将原稿错别字自动改成常见搭配的情况。原样转写与润色应保留两份结果。

### 国内产品接口

以下是能力和输入输出文档。本次没有开通、调用或付费购买云端 OCR 服务，也没有上传手稿。

| 官方入口 | 可借鉴的产品设计 |
| --- | --- |
| [阿里云 RecognizeHandwriting](https://help.aliyun.com/zh/ocr/developer-reference/api-ocr-api-2021-07-07-recognizehandwriting) | 支持手写中英文与数字，返回文字块和坐标。本文下载了文档给出的公开笔记样例，在本机运行 |
| [腾讯云 HandwritingEssayOCR](https://cloud.tencent.com/document/api/866/119449) | 面向作文，考虑分栏、混排、阅读顺序与标题、段落、行的层级。旧的 [GeneralHandwritingOCR](https://cloud.tencent.com/document/api/866/36212) 已列入旧版服务，接入时要留意 |
| [ModelScope 中文手写 OFA 模型卡](https://www.modelscope.cn/models/damo/ofa_ocr-recognition_handwriting_base_zh/summary) | 另一条中文手写模型线索，未验证权重下载、许可或推理环境 |

## 本机跑通了什么

Windows、Intel Core i7-13620H、Python 3.12.7、RapidOCR 3.10.1、ONNX Runtime 1.32.0，CPU 推理。算子内线程设为 4，算子间线程设为 1。未启用 GPU，未训练或微调。整页检测器固定为 small，选择 medium 只替换识别器，不能照搬百度的整套 medium 数据。

使用 `python samples.py` 对 [Intel 的五张示例行图](https://github.com/intel/handwritten-chinese-ocr-samples/tree/59e799b1d199eee2b4cf1b3e22ee6bfcf0c529ea/images) 按文件名顺序各跑两遍。权重已在本机。计时包含图像解码、预处理、模型执行和结果整理，排除下载、文件读取、解释器导入、浏览器传输和排队。每种配置第二遍只有五个样本，表中为一次运行记录。

| 流程 | 第一张耗时 | 第二遍单张中位耗时 | 第二遍有文字返回 |
| --- | ---: | ---: | ---: |
| 单行 small | 261.6 ms | 22.4 ms | 5 / 5 |
| 单行 medium | 1570.2 ms | 704.4 ms | 5 / 5 |
| 以整页流程处理同样的裁行，small | 404.4 ms | 158.7 ms | 5 / 5 |

整页流程在第三组复用了已加载的 small 识别器。第三组只用于检查增加检测步骤的影响。两次独立运行中，单行 small 的第二遍中位数为 20.7 和 22.4 ms，medium 为 726.5 和 704.4 ms。

- **具体错字**。在 `000004.jpg` 上，small 把“主”读成“生”，medium 恢复了“主”，两者给出的末尾标点也不同。两种模型都可能漏字。Intel README 列出的是预测示例，不具备独立真值的作用。
- **整页笔记**。用 [阿里云手写体文档中的示例图](https://help.aliyun.com/zh/ocr/developer-reference/api-ocr-api-2021-07-07-recognizehandwriting) 测试 1080 × 1277 的手写笔记，输出 21 个文字块。此次脚本耗时 1.65 秒，能定位标题和主要段落，圆圈序号、引号、省略号仍有误。该页比较工整，无法代表潦草手稿。
- **初步决定**。默认用 small 处理整页。已有紧裁单行时直接识别。只有少数行可疑时，用单行 medium 复查并对照原图。模型分数仅供排序和提示，不能据此保证没有误读。

## 数据和最小验证实验

1. [SCUT-HCCDoc 官方入口](https://github.com/HCIILAB/SCUT-HCCDoc_Dataset_Release) 提供相机拍摄的中文手写文档，含 12,253 张图片和 116,629 行。官方明确限制为非商业研究用途，训练数据需要申请。[复旦中文识别基准](https://github.com/FudanVI/benchmarking-chinese-text-recognition) 和[配套论文](https://arxiv.org/abs/2112.15093) 提供手写子集划分与跨域基线。优先遵循原始数据的授权和测试划分。
2. [CASIA 数据说明](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/datasets/handwritten_datasets.en.md) 区分单字和连续文本。研究单字用 HWDB 1.x，连续文本用 HWDB 2.x。拍照任务还要另测反光、斜拍、阴影、横线和网格纸。
3. [OmniHandwritingOCR 论文](https://arxiv.org/abs/2608.18586) 将手写文字与手写公式分开评测，并讨论生成式模型对原文的无依据修改。若任务是学生作业，单独标注涂改、原稿错别字和公式，避免自动纠正掩盖转写错误。

**待验证的问题**。在同一批笔记上，误差主要来自漏检、切分与阅读顺序，还是识别器本身？优先为 3 位以上书写者各选若干页，分别覆盖工整、连笔和格线干扰，先标 30–50 行作诊断。按书写者分开调参与测试，样本少时逐人报告。

| 对照 | 固定条件 | 记录内容 |
| --- | --- | --- |
| 同页 small 与人工裁行 small | 同一份参考文本、阅读顺序和识别器 | 整页 CER、人工裁行按原顺序重组后的 CER、漏检行数及错序例子 |
| 人工裁行 small 与 medium | 同一批行图、标点规则及 CPU 线程 | CER、整行完全正确率、预热后中位延迟、总耗时和峰值内存 |
| 原图与简单预处理 | 同一识别器和测试样本 | 对阴影、网格、连笔分组统计，检查细笔画损失 |

如果人工裁行带来的降错幅度稳定大于替换识别器，优先改检测、切分和排序。若反过来，优先研究识别器适配。两者都没有改善时，先复核真值、图像清晰度和错别字处理规则。没有真实标注前不启动大规模训练。
