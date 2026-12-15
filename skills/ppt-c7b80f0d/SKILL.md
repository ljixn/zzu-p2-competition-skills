---
name: evidence-linked-paper-presentations
description: 当需要把真实论文或研究材料转换为可编辑、可讲解、逐页有证据的学术 PPT，并遵循指定模板、页数和时长时使用；不用于论文精读结论生成、科研绘图美化或通用营销幻灯片。
---

# 论文到证据可追溯的学术演示

主产物是围绕论文主线组织的 PPTX、页级证据、讲解备注和真实渲染件，而不是逐段摘录。案例中的听众、时长、页数、模板和输出合同优先。

## 1. 读取实际输入并保存早期成果

1. 盘点 `/input/case.json`、原题面和 `/input` 文件，读取 `case_id`、`output_contract`、论文、模板、既有 deck、页数/时长和受众要求。
2. 对论文 PDF 同时做文本提取和必要页面渲染，核对章节、图号、表号、数值、单位和结论限定。模板或起始 deck 先用随附工具检查母版、版式、占位符和现有内容。
3. 尽早在 `/app/output` 保存可打开的草稿与部分 `result.json`，再逐页完善；失败时保留已核验页面。

## 2. 先建立页级叙事和证据规格

在 `/app/work/deck_spec.json` 编写 `academic-deck-spec/v1`，详见 `references/deck_engine.md`。

- 以“研究问题→方法→关键证据→结论与限制”组织页序，不按论文段落顺序切分。
- 每页只承担一个主要主张；页面文字压缩为可讲短语，详细解释、过渡和补充证据放备注，备注不得逐字重复页面。
- 每页 `evidence` 精确到论文页码/章节/图/表，并写明 `supports`；数字、单位、图号、方法名称和结论强度逐项保持原文。
- 使用论文原图时从实际 PDF 提取或裁剪并保留图号；不得用占位图或凭空曲线代替。重绘仅在任务允许且有真实数据时进行，并标明重绘。
- 区分本文结果、他人工作和示意图；限制与不确定性须进入主线，而非只放附带文件。
- 每条 `evidence` 必须写明 `role`、`source_quote`、`unit`、`condition` 和 `uncertainty`；`role` 只能取 `own_result`、`other_work`、`schematic`、`method` 或 `limitation`。短原文引用不得改写数字、单位或结论强度。

## 3. 先绑定论文证据再写页面

先建立页码文本、图/表候选和可选裁剪记录；候选是线索，不是金标准：

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/paper_intake.py" --pdf /path/to/paper.pdf --out /app/work/paper-intake
```

人工确认候选后，才把确认的 `caption_id`、PDF 页码、裁剪框和源哈希用于页面。正文中的 “Figure 1 shows…” 只是引用线索，不能直接当作图注裁剪。输出侧车必须记录哪些项经过人工核对、哪些仍是待核项。

## 4. 在真实模板中构建

先检查模板，再选择实际布局名称或索引：

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-template.pptx --out /app/work/template_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" validate --spec /app/work/deck_spec.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

`validate` 在构建前核对规格的全部机械合同，并把每页 `layout` 与模板实际存在的版式逐项对照；版式名不匹配时直接给出可用版式清单和最接近名称，减少往返。

新建模式保留模板母版、版式和主题；若案例要求改编起始 deck，使用 `mode: edit` 和 `source_deck`，不要清空原稿。输出还包括 `evidence_map.csv`、`deck_outline.md`、`change_log.csv` 与技术报告。

## 5. 保存后逐页复核

- 对照论文检查每页主张、数值、单位、图表引用、结论强度和备注；确认页序服务论文贡献，且没有遗漏关键限制。
- 实际查看每张 `rendered/slide-*.png`，检查文字溢出、遮挡、乱码、图片变形/裁切、模板破坏、页脚冲突和投影可读性。
- 有问题时只修改相关页面或证据映射，重新保存、渲染并复核。`saved`/`rendered` 只是技术状态，不代表科学或视觉质量通过。
- 渲染完成后运行确定性交付审计，把硬错误与 `needs_review` 区分开：

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" audit \
  --deck /app/output/presentation.pptx \
  --paper /path/to/paper.pdf \
  --rendered /app/output/rendered \
  --out /app/output/audit_report.json
```

## 6. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、页级证据和版本记录。正式结果与 deck 必须指向同一版本；图表无法提取、模板缺失或部分完成须如实说明。

`examples/synthetic_deck_spec.json` 是合成接口示例，不是正式案例答案。

在写入 `result.json` 后，若案例提供机器可读 `output_contract`，运行通用合同校验，不要猜测隐藏 schema：

```bash
python3 "$SKILL_ROOT/scripts/result_contract.py" \
  --case /input/case.json \
  --result /app/output/result.json \
  --output-dir /app/output
```
