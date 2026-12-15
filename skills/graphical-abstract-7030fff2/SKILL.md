---
name: editable-evidence-graphical-abstracts
description: 当需要把论文或研究材料压缩为“问题—方法—核心结果—结论”的单页 Graphical Abstract，并要求可编辑源文件、数据/图例映射、来源回链和投稿导出时使用；不用于论文正文、统计分析或装饰性封面。
---

# 来源约束的可编辑图形摘要

图形摘要只压缩论文已有主线，不创造新机制或新结果。当前案例的面板、尺寸、格式与编辑要求优先。

## 1. 案例、材料与早期保存

读取 `/input/case.json`、原题面和 `/input` 实际材料，提取 `case_id`、`output_contract`、目标读者、尺寸、格式及新建/编辑要求。阅读真实摘要、方法、关键结果、结论与限制；PDF 渲染相关页面以核对图号和空间关系。编辑任务先复制原稿到 `/app/work`。尽早在 `/app/output` 保存首版和部分 `result.json`。

## 2. 先定主线与面板证据

在 `/app/work/figure_spec.json` 编写 `kind: graphical_abstract` 规格，用 `panels` 和 `reading_order` 建立单页复合图稿；字段见 `references/figure_engine.md`。

- 将研究问题、方法路线、核心结果和结论分配到明确面板或阅读区，保持“问题→方法→结果→结论”的阅读顺序。
- 只上图理解主线所必需的实体、关系和数值；每个节点、边、分组和数据映射均记录精确来源。
- 核心结果的颜色、长度、面积或位置编码必须与真实数据一致，图例、单位、比例尺和条件标签不得省略或错配。
- 结论强度保持原文范围：相关不改成因果，体外结论不扩展为体内疗效，探索性结果不写成确证。
- 细节不足时保留限定或不确定性，不用常见机制、装饰图标或虚构曲线填满画布。
- 科学关系只用已声明的边类型表达：相关不得画成单向因果箭头；机制推测用虚线并在图例/备注中标明；实体层级、空间关系、条件与尺度必须显式。
- 有实际 source data 时，核心结果面板使用 `chart`，数值和误差条来自指定行列；缺失值保留为 gap，不得改为零。

## 3. 生成与导出

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/proof.py" --spec /app/work/figure_spec.json --out /app/work/proof
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

`validate` 会一次性列出全部结构问题（以 ` | ` 连接），错误信息附带合法取值与已声明节点清单；图例与连接不一致时返回 `status: valid` 并附 `warnings`，须逐条处理后再进入 build。

交付可编辑 SVG、PDF、PNG、`element_map.csv`、规范化规格、`evidence_index.json` 和技术报告。来源核验报告区分 blocking / warning / manual review；PDF 抽取失败不得冒充科学通过。

已有 SVG 编辑任务先复制原稿，写 `changes.json` 后按元素 ID 精确修改，要求 `expect` 旧文本完全匹配：

```bash
python3 "$SKILL_ROOT/scripts/amend.py" --svg /app/work/source-copy.svg --changes /app/work/changes.json --out /app/work/amended
python3 "$SKILL_ROOT/scripts/figure_engine.py" render-svg --svg /app/work/amended/figure.svg --out /app/output --dpi 300
```

## 4. 保存后复核

- 逐面板检查“问题—方法—结果—结论”是否均来自论文且互相一致，核对实体、因果方向、数值、单位、图例和结论范围。
- 实际查看最终 PNG/PDF，检查阅读顺序、视觉焦点、面板标签、文字溢出、遮挡、乱码、比例尺、画布裁切及单页缩小可读性。
- 对 `evidence_index.json` 中所有 warning/manual review 项逐条核对，不得仅因技术导出成功而视为科学通过。
- 编辑任务核对原件 hash 未变、副本 hash 与最终导出一致、未修改图元仍在最终 SVG 中。
- 重复运行应保持同一语义结构；`exported` 仅是技术状态，不替代科学或视觉验收。

## 5. 正式结果

依据当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，并链接最终图稿、导出件、来源/修改记录。主结果和正式字段必须描述同一最终版本；材料缺失、结果未报告和视觉复核限制分别说明。

使用 finalize 工具动态透传合同字段，不要猜隐藏 schema：

```bash
python3 "$SKILL_ROOT/scripts/finalize.py" \
  --case /input/case.json \
  --output-dir /app/output \
  --status "complete" \
  --uncertainty "state material and visual review limits" \
  --change-log "source copied; ID-level edits recorded"
```

`examples/synthetic_figure_spec.json` 是合成接口示例，不是正式案例答案。
