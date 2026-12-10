---
name: editable-evidence-graphical-abstracts
description: 当需要把论文或研究材料压缩为“问题—方法—核心结果—结论”的单页 Graphical Abstract，并要求可编辑源文件、数据/图例映射、来源回链和投稿导出时使用；不用于论文正文、统计分析或装饰性封面。
---

# 来源约束的可编辑图形摘要

图形摘要只压缩论文已有主线，不创造新机制或新结果。当前案例的面板、尺寸、格式与编辑要求优先。

## 1. 案例、材料与早期保存

读取 `/input/case.json`、原题面和 `/input` 实际材料，提取 `case_id`、`output_contract`、目标读者、尺寸、格式及新建/编辑要求。阅读真实摘要、方法、关键结果、结论与限制；PDF 渲染相关页面以核对图号和空间关系。编辑任务先复制原稿到 `/app/work`。尽早在 `/app/output` 保存首版和部分 `result.json`。

## 2. 先定主线与面板证据

新建单页图形摘要时，在 `/app/work/figure_spec.json` 编写 `kind: graphical_abstract` 规格，字段见 `references/figure_engine.md`。用 `panels` 将研究问题、方法路线、核心结果和结论放入同一画布，以 `reading_order` 固定阅读顺序；仅做独立示意图或独立图表时才使用 `kind: diagram` 或 `kind: chart`。

- 问题和方法面板使用 `kind: diagram` 表达来源支持的实体、空间关系和方法顺序；核心结果有实际数据时使用 `kind: chart`，不得用装饰性柱形或节点代替真实数值编码；范围受限的结论使用 `kind: text` 并附来源。
- 每个面板设置唯一 `id`、语义 `role`、短标题、面板字母和不重叠的 `rect`；核心结果不能另存为一张脱离主线的独立图。
- 只上图理解主线所必需的实体、关系和数值；每个节点、边、分组、数据系列和结论文字均记录精确来源。
- 核心结果的颜色、长度、面积或位置编码必须与真实数据一致，图例、单位、比例尺和条件标签不得省略或错配。
- 结论强度保持原文范围：相关不改成因果，体外结论不扩展为体内疗效，探索性结果不写成确证。
- 细节不足时保留限定或不确定性，不用常见机制、装饰图标或虚构曲线填满画布。

## 3. 生成与导出

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

交付单页可编辑 SVG、PDF、PNG、`element_map.csv`、规范化规格和技术报告。SVG 中保留文字及各面板图元；来源表用 `panel_id`、`panel_role` 和 `reading_index` 回链到对应面板。需要面板级微调时优先修改 `rect`、规格或 SVG 副本，使用 `label_dx`、`label_dy` 和 `rad` 处理局部避让，再真实导出。

## 4. 保存后复核

- 逐面板检查“问题—方法—结果—结论”是否均来自论文且互相一致，核对实体、因果方向、数值、单位、图例和结论范围。
- 实际查看最终 PNG/PDF，检查阅读顺序、视觉焦点、面板标签、文字溢出、遮挡、乱码、比例尺、画布裁切及单页缩小可读性。
- 重复运行应保持同一语义结构；`exported` 仅是技术状态，不替代科学或视觉验收。

## 5. 正式结果

依据当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，并链接最终图稿、导出件、来源/修改记录。主结果和正式字段必须描述同一最终版本；材料缺失、结果未报告和视觉复核限制分别说明。

`examples/synthetic_figure_spec.json` 是合成接口示例，不是正式案例答案。
