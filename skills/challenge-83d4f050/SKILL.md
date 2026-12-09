---
name: evidence-mapped-pathway-diagrams
description: 当需要从论文或实验材料生成/编辑生物机制图、信号通路、分子调控或细胞区室图，并要求实体消歧、激活/抑制语义、可编辑 SVG 和来源证据时使用；不用于统计推断、实验设计或论文写作。
---

# 生物机制与通路的证据映射绘图

每个节点和边都是一项来源约束的机制陈述。案例指定的实体范围、图型和导出要求优先。

## 1. 实际输入与部分成果

读取 `/input/case.json`、原题面和 `/input` 材料，提取当前 `case_id`、`output_contract`、编辑/新建要求与导出合同。PDF 须读取实际正文和图注，必要时渲染页面核对区室与箭头；不得按常见通路补全材料未报告的步骤。既有图稿先复制到 `/app/work` 再编辑；提供 SVG 源文件时优先直接编辑副本，不为局部修改重建整张图。只有 PDF/PNG 时须说明无法保留原矢量源的限制。尽早保存 `/app/output` 草图和部分 `result.json`。

## 2. 实体—区室—关系规格

在 `/app/work/figure_spec.json` 编写 `kind: diagram` 规格，字段见 `references/figure_engine.md`。

- 每个非装饰节点必须填写 `entity_type`，区分基因、转录本、蛋白、复合物、家族、细胞类型和小分子等；`source_label` 保留来源原名，显示名规范化时不得丢失原名。物种、实体 ID、修饰状态和同义名仅在有依据时填写，不仅凭大小写判断基因/蛋白，不用同义名擅自合并不同实体。引擎将基因/转录本默认绘为斜体矩形、复合物为六边形、家族为虚线菱形、小分子/代谢物为椭圆，并自动补充对应实体图例；这些图面区分必须与实际 `entity_type` 一致。来源或任务已有明确绘图规范时，用显式 `shape`、`font_style`、`border_style` 覆盖默认值；需要自定义图例时设置 `auto_entity_legend: false`。
- 用 `groups` 表达细胞外、膜、胞质、细胞核等真实区室；已定位节点填写 `compartment`，并以 `placement: inside` 或 `boundary` 表示区内或跨膜。跨膜蛋白可使用横跨薄 `membrane` 组的节点，转运方向必须来自材料；定位不明时留空并报告，不凭常见通路补画。
- `activation` 用实线箭头，`inhibition` 用实线 T 端，`binding` 用无箭头实线；`modification` 用虚线箭头并写明磷酸化/泛素化等具体修饰和位点（来源有时），`transport` 用点划箭头并标明方向，`recruitment` 用长划点线空心箭头。主图与图例必须呈现相同的端点和线型；每种实际使用的非装饰关系都必须进入图例，不得漏掉反馈或依赖关系。
- 分支、汇合和反馈环逐条填写 `from`、`to`、`kind` 与来源；不确定关系保留原有限定词，不用实线确定箭头替代。
- 颜色、节点大小或线宽若编码表达量、显著性、置信度或时间点，必须有真实数据与对应图例。

## 3. 构建可编辑图稿

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

保存 SVG、PDF、PNG、`element_map.csv`、规范化规格和技术报告。需要调整新建图的节点、边或文字时修改规格，保持每个科学元素的来源映射；用 `label_dx`、`label_dy` 和 `rad` 消除局部遮挡，而不是删除关系。

编辑既有 SVG 时，按 `references/svg_editing.md` 先盘点真实元素 ID，再执行带预期旧值和来源的编辑单：

```bash
python3 "$SKILL_ROOT/scripts/svg_editor.py" inspect --svg /app/work/original.svg --out /app/work/svg_inventory.json
python3 "$SKILL_ROOT/scripts/svg_editor.py" edit --svg /app/work/original.svg --edits /app/work/svg_edits.json --element-map /app/work/original_element_map.csv --out /app/output --dpi 300
```

每次编辑使用新的空输出目录。保留 `source_original.svg`、编辑后 `figure.svg`、真实 PDF/PNG、`change_log.csv` 和更新后的来源映射。目标已变化或输出不完整时不得沿用旧成功结果。

## 4. 语义与视觉复核

- 沿每条边回到来源，核对方向、正负调控、结合/修饰类型、区室和条件；检查是否把相关性画成因果、把家族画成具体成员。
- 对照 `element_map.csv` 检查无来源节点/边、实体类型与来源名不一致、物种/ID/状态错配、区室归属矛盾、遗漏分支、错误反馈和图例映射；逐类核对基因斜体、蛋白/复合物/家族/小分子形状及其实体图例，不把仅写在 CSV 中的类型当作图面已表达。几何检查通过不等于生物定位正确。
- 实际查看最终 PNG/PDF，检查箭头端点、T 端方向、跨膜位置、标签遮挡、乱码、画布裁切和反馈环可读性。原稿编辑还须对照 `source_original.svg` 的渲染结果，确认非目标内容未改变。修复后重新导出并复查。
- `exported` 只表示技术导出完成，不能替代机制与视觉复核。

## 5. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部字段、类型与 `case_id`，链接最终可编辑图稿、导出件、实体/边证据及修改记录。缺失证据、命名歧义和无法判断分别写入允许的不确定性字段或伴随文件；不得伪造完整机制。

`examples/synthetic_figure_spec.json` 与 `examples/synthetic_svg_edits.json` 是合成接口示例，不是正式案例答案。
