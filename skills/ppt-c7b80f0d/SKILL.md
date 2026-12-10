---
name: evidence-linked-paper-presentations
description: 当需要把真实论文或研究材料转换为可编辑、可讲解、逐页有证据的学术 PPT，并遵循指定模板、页数和时长时使用；不用于论文精读结论生成、科研绘图美化或通用营销幻灯片。
---

# 论文到证据可追溯的学术演示

主产物是围绕论文主线组织的 PPTX、页级证据、讲解备注和真实渲染件，而不是逐段摘录。案例中的听众、时长、页数、模板和输出合同优先。

## 1. 读取实际输入并保存早期成果

1. 盘点 `/input/case.json`、原题面和 `/input` 文件，读取 `case_id`、`output_contract`、论文、模板、既有 deck、页数/时长和受众要求。不得根据文件名或领域标签猜测论文内容。
2. 尽早在 `/app/output` 保存可打开的草稿与部分 `result.json`，再逐页完善；失败时保留已核验页面。
3. 模板或起始 deck 先用随附工具检查母版、版式、占位符和现有内容。多份论文或补充材料分别建立来源索引，不混用其页码、图号和资产。

## 2. 建立页码文本、图表候选和原图资产

对每份实际论文 PDF 运行以下命令；路径以当前案例为准：

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/paper_intake.py" intake \
  --pdf /input/actual-paper.pdf --out /app/work/paper \
  --render captions --max-render-pages 12 --dpi 180
```

读取 `paper_layout.txt` 与 `caption_candidates.json`，核对章节、图号、表号、数值、单位和结论限定。候选命中不是已验证图注；`in_text_reference_candidate` 通常是正文引用，不能作为裁剪目标。需要额外页面时用 `render --pages`，不要为短篇汇报无选择地渲染整篇长文。

打开相应 `rendered/page-*.png`，确认图／表与标题、正文结论的对应关系，再用归一化框裁剪：

```bash
python3 "$SKILL_ROOT/scripts/paper_intake.py" crop \
  --manifest /app/work/paper/source_manifest.json \
  --caption-id p0003-figure-01 --box 0.29 0.07 0.43 0.46 \
  --out /app/work/paper/assets/figure-1.png
```

打开裁剪结果，确认内容完整并保留原图号／表号和图注。`asset_manifest.json` 与侧车 JSON 保存来源哈希、PDF 页码、候选 ID 和裁剪框。完整命令、输出和异常边界见 `references/paper_intake.md`。扫描 PDF 无文本层时先使用环境提供的 OCR；无法读取或无法确认的内容须标明，不得补造。

## 3. 先建立页级叙事和证据规格

在 `/app/work/deck_spec.json` 编写 `academic-deck-spec/v1`，详见 `references/deck_engine.md`。

- 以“研究问题→方法→关键证据→结论与限制”组织页序，不按论文段落顺序切分。先选支撑论文核心贡献的证据，再决定页序和详略。
- 每页只承担一个主要主张；页面文字压缩为可讲短语，详细解释、过渡和补充证据放备注，备注不得逐字重复页面。
- 每页 `evidence` 精确到论文页码/章节/图/表，并写明 `supports`；数字、单位、图号、方法名称和结论强度逐项保持原文。
- 优先使用经上述流程核验的论文原图／原表，图片证据中的来源定位与资产记录一致，`supports` 对应本页具体主张。不得用占位图、整页截图或凭空曲线代替关键证据。重绘仅在任务允许且有真实数据时进行，并标明重绘；裁剪图仍是非数据可编辑的位图。
- 区分本文结果、他人工作和示意图；限制与不确定性须进入主线，而非只放附带文件。图表不能确认时宁可省略并记录，也不能错配。

## 4. 在真实模板中构建

先检查模板，再选择实际布局名称或索引：

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-template.pptx --out /app/work/template_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

新建模式保留模板母版、版式和主题；若案例要求改编起始 deck，使用 `mode: edit` 和 `source_deck`，不要清空原稿。图文同页时设置互不重叠的 `body_box` 与图片 `box`，保持原图宽高比及投影可读性。输出还包括 `evidence_map.csv`、`deck_outline.md`、`change_log.csv` 与技术报告。

## 5. 保存后逐页复核

- 对照论文检查每页主张、数值、单位、图表引用、结论强度和备注；确认页序服务论文贡献，且没有遗漏关键限制。
- 对照来源页与资产侧车检查每幅图／表的标签、页码和内容归属，确认没有把正文引用、他人结果或示意图误作本文实验结果。
- 实际查看每张 `rendered/slide-*.png`，检查文字溢出、遮挡、乱码、图片变形/裁切、模板破坏、页脚冲突和投影可读性。
- 有问题时只修改相关页面或证据映射，重新保存、渲染并复核。`saved`/`rendered` 只是技术状态，不代表科学或视觉质量通过。

## 6. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、页级证据和版本记录。将实际使用的来源清单和资产清单一并保存到 `/app/output/provenance/`；正式结果与 deck 必须指向同一版本。图表无法提取、OCR 未完成、模板缺失或部分完成须如实说明。

`examples/synthetic_deck_spec.json` 是合成接口示例，不是正式案例答案。
