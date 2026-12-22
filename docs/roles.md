# 单行手写中的中文、英文与数学

在“混写”模式下，查看原笔迹上不同颜色的范围。一个片段可以包含多个字形和多笔。点片段后，其他笔迹会变淡。点同一片段取消高亮。要把一个变量从英文句子中分出来，展开“逐字校正”，选择对应字形，再点“数学”。

| 例句 | 从左到右的片段 |
| --- | --- |
| 证明 Let x∈E | 中文「证明」 / 英文「Let」 / 数学「x∈E」 |
| 设 E 可测 | 中文「设」 / 数学「E」 / 中文「可测」 |
| 字母 E | 中文「字母」 / 英文「E」 |
| Let a be a real number | 英文「Let」 / 数学「a」 / 英文「be a real number」 |

## 判断方式

1. [轨迹解码](../web/decode.js)先按空间位置、书写顺序和字形模型生成候选。保留每个候选包含的笔画编号。识别连续公式前先标出可能的英文词，减少把英文改写成符号的情况。
2. [行内分类](../web/roles.js)结合字形候选、间隔、运算符、括号、英文词和左右短语判断用途。例如“字母”与“设…可测”会给同一个 E 不同的解释。相邻同类合并，标点随邻近文字或公式。缺少上下文的孤立 x、三横等可保留待核对。
3. [本机复核](../review_ink.py)用另一套文字模型定位字词，用公式模型交叉检查关系符。每笔按横向中心分配给一个字形，一个字形可以包含不连续的笔画。前端检查编号完整、不重复且不越界。复核片段只有在类别、笔画集合都与原片段一致时才更新文字，保留手动校正。编辑复核框只影响转写和复制。

这套分类使用规则和已有模型的候选，只看当前行。跨字连笔、字符粘连、少见缩写、密集上下标和上下文不足都可能导致误判。单个笔画跨越两类时，程序会保留整笔。长行被拆成多个识别批次时，批次间不共享上下文。

## 保存、导出与复现

- “保存笔迹”写出 `modu-1`，包含全部页面、原笔迹及改标。`pages[].roles` 用该页笔画编号记录人工指定的类别。旧文件缺少该字段时自动推断。
- “导出分段”写出 `modu-segments-1`，只包含当前页或选区。`page` 与 `lines[].line` 从 1 开始。`lines[].segments[]` 含 `role`、`ids`、`text` 与 `reviewed`。类别依次可取 `zh`、`en`、`math`、`unknown`。`ids` 从 0 开始，指向当时本页的 `strokes` 数组，可能不连续。`reviewed` 表示本机复核提供了该段文字。导出的片段不包含原始坐标，需配合相同版本的笔迹保存。
- 使用 Node.js 18 以上版本并按[离线笔迹说明](ink.md)准备模型。在项目根目录运行以下命令。

```powershell
python build_tablet.py
python -m unittest test_roles test_role_samples test_evaluate_roles test_review_ink
python evaluate_roles.py --controls --bundle outputs\modu-ink.html --summary
python evaluate_roles.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html
```

`--controls` 将 12 条固定合成笔迹分别做 5 次位置、大小、倾斜及采样点扰动。每条放在单独一页。开发版本的 60 行中有 50 行的全部片段吻合，240 个标注片段中完整匹配 224 个，1,980 笔中分类正确 1,937 笔。这些笔迹来自同一组设计字形，适合检查改动是否造成退步。衡量泛化能力需要另收不同书写者的独立原稿。

## 独立标注笔画范围

参考文件与 `modu-1` 页面一一对应。下面的虚构例子里，中文占第 0 到 4 笔，英文占第 5 到 8 笔与补写的第 14 笔，数学占第 9 到 13 笔。每两个数字是一组首尾都包含的范围。用 `ignore` 排除题号或图形。请先按原笔迹独立标注，再与程序结果比较。

```json
{"pages":[{"lines":[{"line":1,"segments":[["zh",0,4],["en",5,8,14,14],["math",9,13],["ignore",15,15]]}]}]}
```

[评测脚本](../evaluate_roles.py)只把原始坐标数组传给离线包，不提供分行边界、参考类别、改标或复核文字。未标注和明确忽略的笔画不计分。漏识或待核对的已标注笔画按错计。逐笔指标按笔数计权。整段匹配要求类别与整组笔画编号同时一致，忽略转写文字与行号。跨预测行的片段不会合并。检查文字识别质量需另跑[转写回归评测](notebook-eval.md)。

## 定位分行和行内错分

```powershell
python evaluate_roles.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html --html outputs\comparison.html --summary
python evaluate_roles.py data\notebook.json --reference data\reference.json --bundle outputs\modu-ink.html --reference-lines --summary
```

第一条命令保留正常自动分行流程，同时创建可离线查看的 HTML。文件含私人笔迹坐标，请保存在本机。选择新文件名可避免覆盖旧报告。报告按参考行排列上下两份相同笔迹，分别显示程序分类和参考类别，可筛选涉及英文、数学错分或被拆开的行。

第二条命令只用于诊断。`--reference-lines` 根据参考行归属提取笔画，按原始书写顺序逐行送进解码器，不传类别或段界。每笔都要有行归属，含题号在内的忽略笔画仍参与识别。长行跳过自动分批，因此该对照同时改变了分行与批次上下文。给定行界后仍然失效的片段需要进一步检查字形分组和上下文推断。

`confusion` 的行是参考类别，列是预测类别。`lines.exact` 要求去除忽略笔画后整行的笔画集合完全相等，`split` 统计被拆到多行的参考行数，`merged` 统计包含多行原稿的预测行数。两类行计数均忽略只有未计分笔画的行。标注时，请将同一行内仅被忽略笔画隔开的同类片段合为一个片段，用多个范围记录。
