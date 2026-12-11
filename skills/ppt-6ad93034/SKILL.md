---
name: academic-presentation-generation-editing
description: 当需要生成、局部修改或迭代学术 PPT，保持论文事实、模板约束、讲稿备注、图表来源和版本可回退时使用；不用于文献综述、科研绘图算法或 PPT 软件开发。
---

# 学术演示生成与来源保持编辑

既支持从论文和模板成稿，也支持在既有 deck 副本上做可核验修改。当前案例指定的编辑范围、页数、模板和导出合同优先。

## 1. 实际输入与版本边界

1. 读取 `/input/case.json`、原题面及 `/input` 文件，取得 `case_id`、`output_contract`、目标受众、页数/时长、模板与起始 deck。
2. 论文 PDF 做真实文本提取和页面渲染；既有 PPTX 用 `inspect` 盘点每页标题、正文、布局、母版、备注和形状边界。
3. 起始 deck 只读保留，所有编辑写入 `/app/output/presentation.pptx`。尽早在 `/app/output` 保存草稿和部分 `result.json`，不得用旧 success 覆盖失败运行。

## 2. 建立页面与编辑规格

在 `/app/work/deck_spec.json` 编写 `academic-deck-spec/v1`，详见 `references/deck_engine.md`。

- 新建时按研究问题、方法、关键结果、结论与限制规划页序；编辑时先盘点全部页面，列保留页、目标页、修改字段及不得改变的内容。
- 每页保留一个明确主张和必要要点，数值、单位、术语、图号和引用与源材料一致；不凭印象取整或补造曲线。
- 每页证据填写 `file`、`locator`、`supports`；编辑页写入 `slides`。未修改内容页用 `retained_pages` 补充来源；无法确认的页面会标为 `unverified`，不得补造来源。图表必须来自实际论文/数据，重绘须注明。
- 备注解释过渡、强调点与补充证据，不重复页面文字。编辑已有备注时保留仍成立的内容。
- 用 `replacements` 修改正文、表格单元格及组合内文本，支持跨普通 text run 定位；`shape` 可限定形状，`expected` 可强制匹配次数。软换行、字段和制表符是不可跨越的边界；零匹配、次数不符、页码越界或输出覆盖起始稿均明确失败。
- 替换文字继承起始 run 的格式，未涉及 run 保持原格式。若替换内容需要多种行内格式，先人工分解操作；同步检查正文、表格、图注中的相关数值，避免只改一处。

## 3. 构建或局部编辑并渲染

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-starting-deck.pptx --out /app/work/before_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

新建模式使用 `template`；改编模式使用 `mode: edit` 和 `source_deck`，且输出目录不得与起始稿所在位置形成同文件或别名覆盖。编辑模式输出覆盖全部页面的 `evidence_map.csv`、`deck_outline.md`、`change_log.csv`，另有 `preservation_report.json` 和技术报告。保留修改前后检查文件，使逐页 diff 可复核；重复编辑会复用已生成或旧版来源页脚。

## 4. 内容与视觉复核

- 对照来源检查修改目标是否全部落实、未修改页面是否保持原意，数字/图号/单位/备注是否一致；特别核对正文与表格是否同步。
- `preservation_report.json` 比较非目标页的布局、母版、备注、形状几何、递归文本/表格/组合内容、run 格式、超链接、图片裁切与图像哈希；仍须渲染比较，技术检查不覆盖全部视觉属性。
- 实际查看最终每页 PNG，检查长文本、长标题、图片比例、母版破坏、遮挡、乱码、裁切和整册一致性。
- 比较修改前后检查结果，出现无关页面回退时缩小改动并重跑。技术 `saved`/`rendered` 不等于内容或视觉验收。

## 5. 正式结果

按当前 `output_contract` 生成 `/app/output/result.json`，保留全部字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、证据映射和实际修改记录。部分完成、模板缺槽位、字体缺失或图表不可提取分别说明。

`examples/synthetic_deck_spec.json` 是合成接口示例，不是正式案例答案。
