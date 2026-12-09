# 论文转学术 PPT：提交说明

## 好任务

把论文转成学术汇报时，难点是围绕研究贡献重组页序，而不是把摘要和正文逐段搬入文本框。本作品针对页级主张与论文图表错配、数字和单位被改写、备注缺失、模板破坏及导出后版面失效等可观察问题。

## 好作品

Skill 先读取实际 `case.json`、论文、模板和输出合同，形成带页级证据与非重复讲解备注的 `deck_spec.json`，再用 `scripts/deck_engine.py` 在真实模板中生成可编辑 PPTX。输出包括 `evidence_map.csv`、`deck_outline.md`、`change_log.csv`，并由 `scripts/render_deck.py` 实际生成 PDF 和逐页 PNG。使用与合成接口示例见 `examples/synthetic_deck_spec.json` 和 `references/deck_engine.md`。

适用条件是运行环境提供 Python、`python-pptx`、Pillow、LibreOffice 与 Poppler。缺材料、缺模板、依赖失败和部分完成均须如实记录，不能用预制答案代替运行。

## 好效果

本地合成 A/B 使用相同 deck 规格、图片和工具权限。最小基线与候选均为 3 页；候选将内容页备注由 0/2 提高到 2/2，证据映射由 0 行提高到 3 行，保存后两页内容页均使用合成模板的 `SYNTHETIC TEMPLATE LAYOUT`，图片/源宽高比由 0.6321 修正为 1.0000。候选实际完成 PPTX 保存后重开及 PDF/三页 PNG 渲染，逐页查看未发现关键遮挡、乱码或图片变形。

候选构建耗时由 629 ms 增至 1304 ms；渲染为 4103 ms 与 4024 ms，不能据此宣称渲染加速。这些是本地合成技术对照，不是官方基础 Agent 成绩或隐藏案例增分证明。
