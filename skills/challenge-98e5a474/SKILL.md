---
name: source-bound-scientific-diagrams
description: 当需要从论文、实验记录、数据表或既有 SVG 生成/编辑科研示意图、机制图、流程图，并要求可编辑源文件、来源回链和 PDF/PNG 导出时使用；不用于海报美化、艺术插画、统计方法选择或论文正文写作。
---

# 来源约束的科研示意图生成与编辑

目标是交付能继续编辑、能逐项回溯且实际渲染可用的图稿。案例中的具体任务、图型、尺寸和导出要求优先于本文件的一般流程。

## 1. 读取实际案例与保存部分成果

1. 盘点 `/input/case.json`、原题面及 `/input` 下的真实文件，读取当前 `case_id`、`output_contract`、任务类型（新建或编辑）、目标格式和画布要求。不得由文件名或领域标签猜内容。
2. PDF 使用实际文本提取与页面渲染；表格读取真实单元格；既有 SVG/PPTX 等先在 `/app/work` 复制后再改，保留原件。提供 SVG 源文件时，局部修改必须直接编辑副本，不为改标签、位置或样式而重建整张图；只有 PDF/PNG 时须说明无法保留原矢量源。
3. 尽早向 `/app/output` 写入当前可用的草图和 `result.json` 部分状态，再增量完善。失败或部分完成时保留已核验成果，不用旧 success 覆盖当前失败。

## 2. 先建立科学内容规格

在 `/app/work/figure_spec.json` 中记录 `scientific-figure-spec/v1` 规格，字段见 `references/figure_engine.md`。

- 每个科学实体、分组、关系和数据系列都填写 `source.file` 与精确 `source.locator`；有点级单元格来源时使用 `point_sources`。
- 每个非装饰节点必须填写 `entity_type`，并用 `source_label` 保留来源原名；`species`、`identifier`、`state` 和 `aliases` 仅在来源明确时填写，不仅凭大小写或常见知识推断基因/蛋白、材料/仪器或具体成员。节点属于真实分组时填写 `compartment` 和 `placement: inside|boundary`，并确保几何位置一致；归属未知时留空，不补造区室或层级。
- 先区分包含、并列、上下游、因果、时序与数据编码，再安排布局。抑制、结合、修饰、转运不得统一画成无方向连线。图例必须覆盖图中实际使用的每种非装饰关系类型，缺一即被引擎拒绝；抑制关系的 T 端绘制在节点之上，避免被目标节点遮挡成无方向连线。
- 不补充来源没有的实体、数值、单位、浓度、时间点或因果关系。信息不足时在结果中标注不确定性，不以装饰性箭头补齐机制。
- 对编辑任务列出保留项、修改项及其来源，避免整图重画造成无关变化。

## 3. 生成可编辑主产物

优先使用随附引擎：

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

引擎输出 `figure.svg`、`figure.pdf`、`figure.png`、`element_map.csv`、规范化规格和技术报告。SVG 保留文本与命名元素 ID。新建图需要调整时优先修改规格并重建，保持来源映射。

编辑案例提供的既有 SVG 时，按 `references/svg_editing.md` 先盘点真实元素 ID，再用带预期旧值和来源的编辑单修改副本：

```bash
python3 "$SKILL_ROOT/scripts/svg_editor.py" inspect --svg /app/work/original.svg --out /app/work/svg_inventory.json
python3 "$SKILL_ROOT/scripts/svg_editor.py" edit --svg /app/work/original.svg --edits /app/work/svg_edits.json --element-map /app/work/original_element_map.csv --out /app/output --dpi 300
```

每次编辑使用新的空输出目录，交付 `source_original.svg`、编辑后 `figure.svg`、真实 PDF/PNG、`change_log.csv` 和更新后的来源映射。目标旧值不符或输出不完整时停止并检查当前源文件，不得沿用旧成功结果。

## 4. 保存后双重核验

- **语义核验**：逐项对照实际来源检查实体名称、实体类型、层级、分组/区室归属、箭头方向、关系类型、数值、单位、图例及修改范围；发现无来源内容必须删除或明确标为未决。几何检查通过只表示位置符合声明，不代替科学归属判断。
- **视觉核验**：实际打开最终 PNG/PDF，检查错连、遮挡、文字溢出、乱码、图例错配、画布裁切和小尺寸可读性。原稿编辑还须与原稿渲染对照，确认请求的变化已发生且非目标内容未改变。若有缺陷，只修改相关布局或样式并重新导出、复查。
- 技术报告中的 `exported` 仅表示文件导出成功，不得写成科学或视觉验收已通过。

## 5. 正式结果

按当前 `case.json/output_contract` 逐字段生成 `/app/output/result.json`，保留全部必需字段、原始类型和 `case_id`。主结果指向最终保存的 SVG/PDF/PNG，证据指向 `element_map.csv` 与实际来源；编辑任务还指向 `source_original.svg` 和 `change_log.csv`。状态、不确定性及修改记录必须与最终产物一致。合同未允许的辅助状态放入伴随文件，不污染正式 schema。

`examples/synthetic_figure_spec.json` 与 `examples/synthetic_svg_edits.json` 是接口示例，不是正式案例答案。依赖、字段和限制见 `references/figure_engine.md` 与 `references/svg_editing.md`。
