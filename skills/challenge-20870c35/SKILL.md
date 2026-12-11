---
name: audience-adaptive-scientific-presentations
description: 当需要按报告目标、听众、时长和问答压力组织已有科研材料为可讲、可编辑、逐页有证据的学术汇报时使用；不用于论文精读、学术正文成稿或科研图形素材生产。
---

# 面向听众与证据强度的学术汇报组织

核心是把报告目标和听众需要转成页序、页级主张、讲解时间、证据映射和来源化问答。案例指定的听众、时长、页数、模板、起始 deck 和输出合同优先。

## 1. 读取目标与实际材料

1. 读取 `/input/case.json`、原题面和 `/input` 材料，提取 `case_id`、`output_contract`、汇报场景、听众先验、时长、页数、模板和起始 deck。
2. 对真实论文/研究材料做文本提取与必要页面渲染，核对贡献、方法、关键证据、数字、图表和限制；检查实际模板与起始 deck。不得根据领域标签或文件名补造内容。
3. 尽早保存 `/app/output` 草稿和部分 `result.json`，再围绕高风险页面迭代。

## 2. 编写目标—听众—叙事—证据—问答规划

在 `/app/work/deck_spec.json` 编写 **`academic-deck-spec/v2`**，完整规格见 `references/presentation_planning.md`，最小合成接口例见 `examples/synthetic_presentation_plan.json`。

- `report_goal` 写清汇报后听众应理解或判断的事项、可检查的成功标准和结论强度边界。
- `audience_profile` 明确先验知识、关注点、术语解释策略和证据深度；据此实际改变页序、背景、讲解或问答，而非只改听众标签。
- `narrative` 说明讲述路径及其理由。每个主页面填写叙事角色、唯一结论式标题、一个主张、服务目标、听众需要、保留理由和讲解秒数。次要细节移入要点或备注，遵循规划的标题宽度限制。
- 每页主张填写 `claim_strength`、适用范围和强度理由；因果主张还需来源特异的因果依据。每个论断和数字都配真实 `evidence.file`、精确 `locator`、`supports` 和 `evidence_type`。有原文摘录时填入 `source_excerpt` 供机器匹配；不能把摘录匹配当作语义正确证明。
- `delivery` 记录承上过渡、强调、限定和补充讲解，不重复可见页面。按总时长分配主页面时间，备用页不挤占主讲时间。
- `questions` 覆盖机制、数据、对照和局限。准备好的回答必须有回答要点、来源、主页面链接；需要时添加页数限制内的 `backup_qa` 页面并双向绑定。材料不足或类别不适用时如实标记并写理由，不编答案。
- 在 `excluded_content` 记录重要但不上页的材料及听众、时长、冗余或证据方面的取舍原因。

若只需对既有 deck 做局部保源修补、不要求完整重规划，可沿用 `examples/synthetic_deck_spec.json` 所示 `academic-deck-spec/v1`；不得用局部修补路径规避完整汇报任务的目标、听众和问答要求。

## 3. 编译规划并构建可编辑汇报

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/plan_deck.py" --spec /app/work/deck_spec.json --out /app/output/planning
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/output/planning/build_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

`plan_deck.py` 在构建前检查目标/听众结构、页面角色和时间、四类问答、来源文件、可选摘录、因果依据、备注重复、备用页双向链接及标题规划限制，失败时非零退出。先修正规划，不要手工绕过其生成的 `build_spec.json`。

构建保留母版和布局，输出 `presentation.pptx`、`evidence_map.csv`、`deck_outline.md`、`change_log.csv` 与技术报告。规划目录同时包含：

- `presentation_plan.json`：完整目标、听众、页面、证据和问答规划；
- `coverage_report.json`：页数、时间、角色、问答和摘录检查覆盖；
- `qa_map.csv`：问答—回答—来源—页面映射；
- `content_decisions.csv`：上页与舍弃内容的原因。

每个 `ready` 问答由编译器自动写入关联主页面备注，并在有备用页时同步写入备用页备注；即使合同不允许伴随 CSV，回答也不会只停留在中间台账。保留与合同兼容的规划/问答交付物，不自行扩张交付范围；未解决问题在 `result.json` 明示，不伪造可回答状态。

`v2 build` 清除模板示例页但保留母版、布局和主题，避免保留页导致页码与问答映射错位。`v2 edit` 必须为最终 deck 的每一页提供规划并保持原起始 deck 不变；局部修补使用旧 `v1 edit`，不得将其描述为完整 deck 覆盖。

## 4. 保存后复核

- 逐页核对标题、主张、数字、单位、图表、样本范围和限定词；检查结论强度是否与来源匹配。结构校验通过不等于科学正确。
- 对照 `presentation_plan.json` 检查页面是否服务报告目标，页序、术语和证据深度是否真正适配听众，重要舍弃是否有合理依据。
- 按指定时长复核各页时间预算和备注；逐条检查问答回答能否回到主页面及具体来源，未解决项是否明确。
- 实际查看每页 PNG，检查标题/正文重叠、文字溢出、图表错配、遮挡、乱码、模板破坏和投影可读性；修改规划后重新编译、构建和渲染。
- 分别记录实际完成的来源复核与视觉复核。`planned`、`saved`、`rendered`、`structurally_valid` 均是限定状态，不证明汇报质量或增益。

## 5. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，链接最终 PPTX、真实 PDF/PNG、页级证据以及合同允许的规划、问答和修改记录。听众或材料信息不足时明确假设、部分完成状态和限制，不补造研究结论或验证结果。

`examples/` 中的文件均为合成接口示例，不是正式案例答案，也不证明正式案例的科学质量、平台增益或分数。
