# 单行手写中的中文、英文与数学

在“混写 · 局部轨迹”模式下，同一笔的不同部分可以有不同颜色。点片段后，其他笔迹会变淡。要把一个变量从英文句子中分出来，选中相关笔迹，在“调整范围”里选一笔，拖动起止点后点“数学”。改标可以撤销。点“连笔示例”查看“明”与 L 共用一笔的情况。分色表示用途，即使分色正确，转写仍可能出错。

| 例句 | 从左到右的片段 |
| --- | --- |
| 证明 Let x∈E | 中文「证明」 / 英文「Let」 / 数学「x∈E」 |
| 设 E 可测 | 中文「设」 / 数学「E」 / 中文「可测」 |
| 字母 E | 中文「字母」 / 英文「E」 |
| Let a be a real number | 英文「Let」 / 数学「a」 / 英文「be a real number」 |

## 判断方式

1. [轨迹解码](../web/decode.js)先按空间位置、书写顺序和字形模型生成候选。保留每个候选包含的笔画编号。识别连续公式前先标出可能的英文词，减少把英文改写成符号的情况。
2. [行内分类](../web/roles.js)结合字形候选、间隔、运算符、括号、英文词和左右短语判断用途。例如“字母”与“设…可测”会给同一个 E 不同的解释。相邻同类合并，标点随邻近文字或公式。缺少上下文的孤立 x、三横等可保留待核对。
3. [局部轨迹分类](../web/fragments.js)沿笔迹按相对于字高的弧长和转角切片，有时间、压力记录时也参考停顿和压力变化。[特征提取](../web/fragment-field.js)沿真实线段累计长度与方向，由小型一维卷积网络读取左右上下文。动态规划结合字形候选和切换代价选类别。紧凑的单字形需要额外的横向连接证据才能切开。选“混写 · 原版”可跳过此步。
4. [本机复核](../review_ink.py)用另一套文字模型定位字词，用公式模型交叉检查关系符。每笔按横向中心分配给一个字形，一个字形可以包含不连续的笔画。前端检查编号完整、不重复且不越界。只有类别与笔画集合都一致、未被拆分或手动校正的片段才会更新文字。编辑复核框只影响转写和复制。

程序只看当前行。短连接、字符粘连、少见缩写、密集上下标和上下文不足都可能导致误判。长行被拆成多个识别批次时，批次间不共享上下文。一个字形被拆开后，转写只保留一次，后续部分显示“…”。

## 训练局部模型

按[离线笔迹说明](ink.md)准备模型并先构建一次，确认有 `models/hanzi-v1.json` 和 `data/mathwriting-2024-excerpt.tgz`。训练环境需要 Node.js 18 及以上、Python 3.10 及以上、PyTorch 2、NumPy、Pillow 和 requests。默认在 CPU 上组合 1,500 行训练样例，训练 22 轮。

```powershell
python train_fragments.py
python build_tablet.py
```

如需个性化，将第一条命令换成 `python train_fragments.py --notebook data/dev.json --reference data/dev-reference.json`。只使用开发稿，独立评测稿应单独保存。模型有 23,747 个参数，卷积核按层量化为 8 位，生成约 35 KB 的 `models/fragment-context-v1.json`。重新构建会将权重写进本机网页数据与离线 HTML。个人权重、含个人权重的离线包和含原始笔迹的报告都应留在本机。缺少模型时仍可使用整笔分类和手动区间改标。

## 保存、导出与复现

- “保存笔迹”写出 `modu-1`，包含全部页面、原笔迹及改标。`pages[].roles` 用该页笔画编号记录人工指定的类别，`pages[].ranges` 在同一编号下记录局部覆盖列表，每项为 `[起点,终点,类别]`。可读取没有这些字段的旧文件。
- “导出分段”写出 `modu-segments-1`，只包含当前页或选区。`page` 与 `lines[].line` 从 1 开始。`lines[].segments[]` 含 `role`、`ids`、`text` 与 `reviewed`。类别依次可取 `zh`、`en`、`math`、`unknown`。`ids` 从 0 开始，指向当时本页的 `strokes` 数组，可能不连续。`reviewed` 表示本机复核提供了该段文字。导出的片段不包含原始坐标，需配合相同版本的笔迹保存。
- 每个导出片段的 `parts` 逐项列出 `[笔画编号,起点,终点,类别]`。笔画编号和点编号均从 0 开始。相邻部分共用分界点，每条边只属于一个部分，例如 `[14,0,12,"zh"]` 和 `[14,12,36,"en"]`。两个片段的 `ids` 可以同时包含同一笔，精确定位请使用 `parts`。
- 在项目根目录运行以下命令。

```powershell
python build_tablet.py
python -m unittest test_roles test_role_samples test_evaluate_roles test_review_ink test_fragments test_evaluate_joins
python evaluate_roles.py --controls --bundle outputs\modu-ink.html --summary
python evaluate_roles.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html
```

`--controls` 将 12 条固定合成笔迹分别做 5 次位置、大小、倾斜及采样点扰动。每条放在单独一页。加 `--classic` 可复测原版。这些笔迹来自同一组设计字形，适合检查改动是否造成退步。衡量泛化能力需要另收不同书写者的独立原稿。

## 独立标注笔画范围

参考文件与 `modu-1` 页面一一对应。下面的虚构例子里，中文占第 0 到 4 笔，英文占第 5 到 8 笔与补写的第 14 笔，数学占第 9 到 13 笔。每两个数字是一组首尾都包含的范围。用 `ignore` 排除题号或图形。请先按原笔迹独立标注，再与程序结果比较。

```json
{"pages":[{"lines":[{"line":1,"segments":[["zh",0,4],["en",5,8,14,14],["math",9,13],["ignore",15,15]]}]}]}
```

[评测脚本](../evaluate_roles.py)只把原始坐标数组传给离线包，不提供分行边界、参考类别、改标或复核文字。未标注和明确忽略的笔画不计分。漏识或待核对的已标注笔画按错计。逐笔指标按笔数计权。整段匹配要求类别与整组笔画编号同时一致，忽略转写文字与行号。跨预测行的片段不会合并。检查文字识别质量需另跑[转写回归评测](notebook-eval.md)。

## 定位分行和行内错分

```powershell
python evaluate_roles.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html --compare --html outputs\comparison.html --summary
python evaluate_roles.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html --reference-lines --summary
```

第一条命令保留正常自动分行流程，同时创建可离线查看的 HTML。文件含私人笔迹坐标，请保存在本机。选择新文件名可避免覆盖旧报告。报告按参考行对齐原版、新版和参考，可筛选错分增减、一笔多类等情况。逐笔与整段评测把一笔归到弧长占比最大的类别。弧长指标逐边计分，每条边沿用整笔参考类别。这三项都无法直接验证真实连写的笔内分界。

第二条命令只用于诊断。`--reference-lines` 根据参考行归属提取笔画，按原始书写顺序逐行送进解码器，不传类别或段界。每笔都要有行归属，含题号在内的忽略笔画仍参与识别。长行跳过自动分批，因此该对照同时改变了分行与批次上下文。给定行界后仍然失效的片段需要进一步检查字形分组和上下文推断。

## 模拟跨类别连写

```powershell
python evaluate_joins.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html
```

[连写评测](../evaluate_joins.py)使用相同参考行界，每行最多选一对相邻且类别不同的笔。选择笔端距离最小、间隔不超过该行笔画尺寸第 80 百分位的 1.2 倍的一对，以直线连接。可先加 `--plan-only` 核对数量和输入摘要。模型只收到点序列。连接线不计分，`both_majorities_correct` 要求原始两侧各有超过一半的弧长判对。`joined_sides` 是两侧合并后的弧长准确率。该测试检验同一笔能否输出两个类别，不能代替带点级标注的自然连写评测。

`confusion` 的行是参考类别，列是预测类别。`lines.exact` 要求去除忽略笔画后整行的笔画集合完全相等，`split` 统计被拆到多行的参考行数，`merged` 统计包含多行原稿的预测行数。两类行计数均忽略只有未计分笔画的行。标注时，请将同一行内仅被忽略笔画隔开的同类片段合为一个片段，用多个范围记录。
