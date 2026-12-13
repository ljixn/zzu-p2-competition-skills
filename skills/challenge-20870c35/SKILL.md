---
name: audience-adaptive-scientific-presentations
description: 当需要按报告目标、听众、时长和问答压力组织已有科研材料为可讲、可编辑、逐页有证据的学术汇报时使用；不用于论文精读、学术正文成稿或科研图形素材生产。
---

# 面向听众与证据强度的学术汇报组织

核心是把报告目标转成页序、页级主张和问答准备。案例指定的听众、时长、页数、模板和输出合同优先。

## 1. 读取目标与材料

1. 读取 `/input/case.json`、原题面和 `/input` 材料，提取 `case_id`、`output_contract`、汇报场景、听众先验、时长、页数和模板。
2. 对真实论文/研究材料做文本提取与必要页面渲染，核对贡献、方法、关键证据和限制；检查实际模板与起始 deck。
3. 尽早保存 `/app/output` 草稿和部分 `result.json`，再围绕高风险页面迭代。

## 2. 目标—页序—证据—问答规格

在 `/app/work/deck_spec.json` 编写 `academic-deck-spec/v1`，详见 `references/deck_engine.md`。

- 用一句话明确汇报后听众应理解或判断的事项，据此分配背景、方法、结果和限制的时间与页数。
- 每页只有一个主要主张，标题尽量表达该页结论；页序按听众理解决定，而非照搬论文目录。先读 `references/narrative_blueprints.md`，根据真实汇报任务选择证据评审、组会或答辩的讲述路径；无真实对照时不增设 `comparison` 页面。
- 内容页在旧 `academic-deck-spec/v1` 中填写 `narrative_role`、`audience_question` 和正整数 `seconds`，说明本页叙事职责、所答听众问题和建议讲述时间。完整合成接口例见 `examples/synthetic_narrative_spec.json`，只复用其组织方法，不复制其合成科研内容。
- 每个主张配 `evidence.file`、精确 `locator` 和 `supports`，主张强度与样本范围、对照、因果/相关性及不确定性一致。
- 备注说明过渡、强调与补充证据，不重复页面。根据时长控制信息密度，避免把讲稿全文堆在页面上。
- 针对机制、数据、对照和局限准备问答要点；页数允许时加入来源支持的备用页，否则在合同允许的伴随文件中提供问答索引。

## 3. 构建可编辑汇报与真实预览

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-template.pptx --out /app/work/template_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

保留母版和布局，输出 `evidence_map.csv`、`deck_outline.md`、`change_log.csv` 与技术报告。叙事标签随原讲稿写入实际 speaker notes，`narrative_review` 保存角色顺序和主讲时间；备用页不占主讲时长。使用任一标签后，其他内容页标签不全或主讲时间超限会进入警告，应修正后交付；未使用标签的旧规格保持原备注行为。若提供起始 deck，改用 `mode: edit` 并保持原件不变，局部编辑的覆盖只描述请求修改的页面。

## 4. 保存后复核

- 逐页检查主张是否服务报告目标、证据是否足够、术语和数字是否与来源一致；确认结论不因演讲压缩而夸大。
- 按指定时长检查页数、角色顺序和讲解备注：结果、方法、对照与限制的排列是否真正服务当前听众，页面回答的问题是否与主张一致，备用页是否未计主讲时长；核对问答要点是否能回到具体页面与来源。
- 实际查看每页 PNG，检查文字溢出、图表错配、遮挡、乱码、模板破坏和投影可读性；修改后重新渲染。
- `saved`/`rendered` 仅是技术状态，不证明汇报内容质量。

## 5. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、页级证据和问答/修改记录。听众或材料信息不足时明确假设与限制，不补造研究结论。

`examples/` 中两个 JSON 均为合成接口示例，不是正式案例答案。叙事示例只用于复用接口和页序组织方式，严禁把其听众、A/B 数值、样本范围或结论当作真实材料内容。
