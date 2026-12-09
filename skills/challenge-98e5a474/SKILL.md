---
name: source-bound-scientific-diagrams
description: 当需要从论文、实验记录、数据表或既有 SVG 生成/编辑科研示意图、机制图、流程图，并要求可编辑源文件、来源回链和 PDF/PNG 导出时使用；不用于海报美化、艺术插画、统计方法选择或论文正文写作。
---

# 来源约束的科研示意图生成与编辑

目标是交付能继续编辑、能逐项回溯且实际渲染可用的图稿。案例中的具体任务、图型、尺寸和导出要求优先于本文件的一般流程。

## 1. 读取实际案例与保存部分成果

1. 盘点 `/input/case.json`、原题面及 `/input` 下的真实文件，读取当前 `case_id`、`output_contract`、任务类型（新建或编辑）、目标格式和画布要求。不得由文件名或领域标签猜内容。
2. PDF 使用实际文本提取与页面渲染；表格读取真实单元格；既有 SVG/PPTX 等先在 `/app/work` 复制后再改，保留原件。
3. 尽早向 `/app/output` 写入当前可用的草图和 `result.json` 部分状态，再增量完善。失败或部分完成时保留已核验成果，不用旧 success 覆盖当前失败。

## 2. 先建立科学内容规格

在 `/app/work/figure_spec.json` 中记录 `scientific-figure-spec/v1` 规格，字段见 `references/figure_engine.md`。

- 每个科学实体、分组、关系和数据系列都填写 `source.file` 与精确 `source.locator`；有点级单元格来源时使用 `point_sources`。
- 先区分包含、并列、上下游、因果、时序与数据编码，再安排布局。抑制、结合、修饰、转运不得统一画成无方向连线。
- 不补充来源没有的实体、数值、单位、浓度、时间点或因果关系。信息不足时在结果中标注不确定性，不以装饰性箭头补齐机制。
- 对编辑任务列出保留项、修改项及其来源，避免整图重画造成无关变化。

## 3. 生成可编辑主产物

优先使用随附引擎：

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

引擎输出 `figure.svg`、`figure.pdf`、`figure.png`、`element_map.csv`、规范化规格和技术报告。SVG 保留文本与命名元素 ID。需要手工调整 SVG 时，在副本上编辑，再用 `render-svg` 真实导出；不要只保存 SVG 而缺少预览。

## 4. 保存后双重核验

- **语义核验**：逐项对照实际来源检查实体名称、层级、箭头方向、关系类型、数值、单位、图例及修改范围；发现无来源内容必须删除或明确标为未决。
- **视觉核验**：实际打开最终 PNG/PDF，检查错连、遮挡、文字溢出、乱码、图例错配、画布裁切和小尺寸可读性。若有缺陷，只修改相关布局或样式并重新导出、复查。
- 技术报告中的 `exported` 仅表示文件导出成功，不得写成科学或视觉验收已通过。

## 5. 正式结果

按当前 `case.json/output_contract` 逐字段生成 `/app/output/result.json`，保留全部必需字段、原始类型和 `case_id`。主结果指向最终保存的 SVG/PDF/PNG，证据指向 `element_map.csv` 与实际来源，状态、不确定性及修改记录必须与最终产物一致。合同未允许的辅助状态放入伴随文件，不污染正式 schema。

`examples/synthetic_figure_spec.json` 是接口示例，不是正式案例答案。依赖、字段和限制见 `references/figure_engine.md`。
