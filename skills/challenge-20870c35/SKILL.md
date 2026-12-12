---
name: audience-adaptive-scientific-presentations
description: 当需要按报告目标、听众、时长和问答压力组织已有科研材料为可讲、可编辑、逐页有证据的学术汇报时使用；不用于论文精读、学术正文成稿或科研图形素材生产。
---

# 面向听众与证据强度的学术汇报组织

核心是把报告目标转成页序、页级主张和问答准备。案例指定的听众、时长、页数、模板和输出合同优先。

## 1. 读取目标与材料

1. 读取 `/input/case.json`、原题面和 `/input` 材料，提取 `case_id`、`output_contract`、汇报场景、听众先验、时长、页数和模板。
2. 对真实论文/研究材料做文本提取与必要页面渲染，核对贡献、方法、关键证据和限制；检查实际模板与起始 deck。区分可直接摘录的文字、扫描页和仅有图形的证据，避免编造原文。
3. 尽早保存 `/app/output` 草稿和部分 `result.json`，再围绕高风险页面迭代。

## 2. 目标—页序—证据—问答规格

在 `/app/work/deck_spec.json` 编写 `academic-deck-spec/v1`，详见 `references/deck_engine.md`。

- 用一句话明确汇报后听众应理解或判断的事项，据此分配背景、方法、结果和限制的时间与页数。
- 每页只有一个主要主张，标题尽量表达该页结论；页序按听众理解决定，而非照搬论文目录。
- 每个主张配真实存在的 `evidence.file`、精确 `locator` 和 `supports`，主张强度与样本范围、对照、因果/相关性及不确定性一致。为文字证据的核心主张填入逐字 `source_excerpt`；扫描页、图形或无文本材料无法可靠摘录时，填 `excerpt_unavailable_reason`，并在备注或复核记录中说明人工核对范围。摘录匹配不等同于定位或语义支持已获证明。
- 备注说明过渡、强调与补充证据，不重复页面。根据时长控制信息密度，避免把讲稿全文堆在页面上。
- 针对机制、数据、对照和局限准备问答要点；页数允许时加入来源支持的备用页，否则在合同允许的伴随文件中提供问答索引。

## 3. 构建可编辑汇报与真实预览

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-template.pptx --out /app/work/template_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

保留母版和布局，输出 `evidence_map.csv`、`deck_outline.md`、`change_log.csv` 与技术报告。构建器检查来源文件存在性及哈希，并对 PDF／UTF-8 文本的摘录做规范化匹配；同一来源文件在一次构建内缓存。来源不存在或所给摘录不匹配时非零退出，不声称成功。未提供摘录或不可摘录理由的旧规格仍可构建，但主论断覆盖缺口会进入技术警告。若提供起始 deck，改用 `mode: edit` 并保持原件不变。

## 4. 保存后复核

- 逐页检查主张是否服务报告目标、证据是否足够、术语和数字是否与来源一致；确认结论不因演讲压缩而夸大。`evidence_map.csv` 保存源文件哈希、摘录、匹配状态和不可摘录理由；据此开展人工复核，同时核对精确 locator，不把全文件出现摘录解释为特定页码或特定论断已获支持。
- 按指定时长检查页数和讲解备注，核对问答要点是否能回到具体页面与来源。
- 实际查看每页 PNG，检查文字溢出、图表错配、遮挡、乱码、模板破坏和投影可读性；修改后重新渲染。
- `saved`/`rendered` 仅是技术状态，不证明汇报内容质量。

## 5. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、页级证据和问答/修改记录。听众或材料信息不足时明确假设与限制，不补造研究结论。

`examples/synthetic_deck_spec.json` 是合成接口示例，不是正式案例答案。
