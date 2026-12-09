---
name: evidence-mapped-pathway-diagrams
description: 当需要从论文或实验材料生成/编辑生物机制图、信号通路、分子调控或细胞区室图，并要求实体消歧、激活/抑制语义、可编辑 SVG 和来源证据时使用；不用于统计推断、实验设计或论文写作。
---

# 生物机制与通路的证据映射绘图

每个节点和边都是一项来源约束的机制陈述。案例指定的实体范围、图型和导出要求优先。

## 1. 实际输入与部分成果

读取 `/input/case.json`、原题面和 `/input` 材料，提取当前 `case_id`、`output_contract`、编辑/新建要求与导出合同。PDF 须读取实际正文和图注，必要时渲染页面核对区室与箭头；不得按常见通路补全材料未报告的步骤。既有图稿先复制到 `/app/work` 再编辑。尽早保存 `/app/output` 草图和部分 `result.json`。

## 2. 实体—区室—关系规格

在 `/app/work/figure_spec.json` 编写 `kind: diagram` 规格，字段见 `references/figure_engine.md`。

- 区分基因、转录本、蛋白、复合物、家族、细胞类型和区室；保留来源命名、物种和修饰状态，不用同义名擅自合并不同实体。
- 用 `groups` 表达细胞外、膜、胞质、细胞核等真实区室；跨膜与转运方向必须来自材料。
- `activation` 用箭头，`inhibition` 用 T 端，`binding` 不添加激活含义，`modification`/`transport` 使用可区分线型并标明具体修饰或方向。
- 分支、汇合和反馈环逐条填写 `from`、`to`、`kind` 与来源；不确定关系保留原有限定词，不用实线确定箭头替代。
- 颜色、节点大小或线宽若编码表达量、显著性、置信度或时间点，必须有真实数据与对应图例。

## 3. 构建可编辑图稿

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

保存 SVG、PDF、PNG、`element_map.csv`、规范化规格和技术报告。需要调整节点、边或文字时修改规格或 SVG 副本，保持每个科学元素的来源映射；用 `label_dx`、`label_dy` 和 `rad` 消除局部遮挡，而不是删除关系。

## 4. 语义与视觉复核

- 沿每条边回到来源，核对方向、正负调控、结合/修饰类型、区室和条件；检查是否把相关性画成因果、把家族画成具体成员。
- 对照 `element_map.csv` 检查无来源节点/边、遗漏分支、错误反馈和图例映射。
- 实际查看最终 PNG/PDF，检查箭头端点、T 端方向、跨膜位置、标签遮挡、乱码、画布裁切和反馈环可读性。修复后重新导出并复查。
- `exported` 只表示技术导出完成，不能替代机制与视觉复核。

## 5. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部字段、类型与 `case_id`，链接最终可编辑图稿、导出件、实体/边证据及修改记录。缺失证据、命名歧义和无法判断分别写入允许的不确定性字段或伴随文件；不得伪造完整机制。

`examples/synthetic_figure_spec.json` 是合成接口示例，不是正式案例答案。
