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

- 新建时按研究问题、方法、关键结果、结论与限制规划页序；编辑时先列保留页、目标页、修改字段及不得改变的内容。
- 每页保留一个明确主张和必要要点，数值、单位、术语、图号和引用与源材料一致；不凭印象取整或补造曲线。
- 每页证据填写 `file`、`locator`、`supports`；图表必须来自实际论文/数据，重绘须注明。
- 备注解释过渡、强调点与补充证据，不重复页面文字。编辑已有备注时保留仍成立的内容。
- 用 `replacements` 做可定位的文本替换；跨 run 文本或复杂图形用案例专属 `python-pptx` 脚本处理，并在 `change_log` 中记录实际变化。

## 3. 构建或局部编辑并渲染

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-starting-deck.pptx --out /app/work/before_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" validate --spec /app/work/deck_spec.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

`validate` 在构建前核对规格的全部机械合同；编辑模式会把每个 `slide_number` 与起始 deck 实际页数对照，版式名不匹配时给出可用版式清单和最接近名称。

新建模式使用 `template`；改编模式使用 `mode: edit` 和 `source_deck`。输出 `evidence_map.csv`、`deck_outline.md`、`change_log.csv` 和技术报告。保留修改前后检查文件，使逐页 diff 可复核。

## 4. 内容与视觉复核

- 对照来源检查修改目标是否全部落实、未修改页面是否保持原意，数字/图号/单位/备注是否一致。
- 实际查看最终每页 PNG，检查长文本、长标题、图片比例、母版破坏、遮挡、乱码、裁切和整册一致性。
- 比较修改前后检查结果，出现无关页面回退时缩小改动并重跑。技术 `saved`/`rendered` 不等于内容或视觉验收。

## 5. 正式结果

按当前 `output_contract` 生成 `/app/output/result.json`，保留全部字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、证据映射和实际修改记录。部分完成、模板缺槽位、字体缺失或图表不可提取分别说明。

`examples/synthetic_deck_spec.json` 是合成接口示例，不是正式案例答案。
