---
name: academic-template-layout-adaptation
description: 当需要把论文、图表或既有 PPT 真实套入指定模板，保持母版/版式继承、字体颜色、图表比例、整册一致性和可编辑导出时使用；不用于生成科研结论、营销设计或替代论文精读。
---

# 学术 PPT 模板与格式适配

主产物必须真实继承指定模板，而非仅模仿配色。当前案例的模板、起始 deck、页数和输出合同优先。

## 1. 输入盘点与模板检查

1. 读取 `/input/case.json`、原题面和 `/input` 文件，取得 `case_id`、`output_contract`、模板、起始 deck、论文/图表与页数要求。
2. 用 `inspect` 检查模板的全部母版、布局、占位符和主题；对起始 deck 记录每页布局、文本、字体、图片和边界。论文 PDF 真实提取并渲染必要页面。
3. 原件保持不变，编辑在 `/app/work` 或 `/app/output` 的副本上进行。尽早保存可打开草稿和部分 `result.json`。

## 2. 内容—槽位—约束规格

在 `/app/work/deck_spec.json` 编写 `academic-deck-spec/v1`，详见 `references/deck_engine.md`。

- 先按论文主线确定每页主张，再选择实际布局名称或索引；标题、正文、图片和页脚进入正确槽位，不覆盖母版。
- 保持主题字体、字号层级、主题色、页脚和页码；缺占位符时使用与模板一致的替代布局或有记录的文本框，不擅自重设整套主题。
- 长标题和正文通过改写、换行或分页解决，不靠压到不可读字号硬塞。整册采用一致的对齐、留白和间距。
- 图片使用 `box` 等比适配，保留图号、单位与图例；每页及每张图片都有精确证据映射。
- 备注与页面结论对应但不重复；编辑任务明确保留和修改范围。
- 同时存在起始 deck 和独立目标模板时，在 `edit` 模式同时给出 `source_deck`、`template` 和每页目标 `layout`；不得只在原稿上改字后就声称完成换模板。`body_box` 可用于重排保留的源正文。

## 3. 真实继承、保存与渲染

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/actual-template.pptx --out /app/work/template_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

新建模式从 `template` 加载并保留母版/布局。只修补原稿时使用 `mode: edit` 和 `source_deck`；跨模板改编时再提供 `template`，并为源稿每页指定目标 `layout`。跨模板模式默认 `clear_template_slides: true`，要求完整页映射，继承目标母版并保留可编辑文字、图片、表格和备注；有意删页或重排页序时改用 `build` 明确生成。输出 `evidence_map.csv`、`change_log.csv`、技术报告和逐页渲染。

## 4. 整册与逐页复核

- 检查保存后 PPTX 的实际母版/布局名称、槽位、字体、主题色、页脚和页码，确认不是只改封面或前几页。
- 对照论文/数据检查每页文字、数字、图号、图注、图片与备注，避免模板适配改变科学内容。
- 实际查看所有 PNG，检查文本溢出、图片变形/裁切、乱码、遮挡、布局漂移和批量不一致；仅修改相关页面并重跑渲染。
- 技术报告的边界与密度检查只是预警，`saved`/`rendered` 不代表视觉或科学验收。跨模板迁移若警告图表、组合对象或其他对象未支持，必须显式重建并复核，不能把该页作为完整成品交付。

## 5. 正式结果

按当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`，链接最终 PPTX、PDF/PNG、页级证据与版本记录。模板缺版式、字体缺失、图表失效或部分完成分别说明，不伪造模板继承或渲染成功。

`examples/synthetic_deck_spec.json` 是合成接口示例，不是正式案例答案。
