# 论文转学术 PPT：提交说明

## 好任务

把论文转成学术汇报时，难点是围绕研究贡献重组页序，而不是把摘要和正文逐段搬入文本框。本作品针对页级主张与论文图表错配、数字和单位被改写、备注缺失、模板破坏及导出后版面失效等可观察问题。题面还要求他人能「按记录复跑出同一版式」，因此除生成能力外，还需要可复现的环境记录和可复用的页级工作模板。

## 好作品

Skill 先读取实际 `case.json`、论文、模板和输出合同，形成带页级证据与非重复讲解备注的 `deck_spec.json`，再用 `scripts/deck_engine.py` 在真实模板中生成可编辑 PPTX。输出包括 `evidence_map.csv`、`deck_outline.md`、`change_log.csv`，并由 `scripts/render_deck.py` 实际生成 PDF 和逐页 PNG。使用与合成接口示例见 `examples/synthetic_deck_spec.json` 和 `references/deck_engine.md`。

本版只补充复跑与复用材料，**不修改任何执行代码和 `SKILL.md`**：

- `references/reproduction.md`：实测依赖版本（Python 3.12.4、python-pptx 1.0.2、Pillow 12.1.1、LibreOffice 24.2.7.2、Poppler 24.02.0）、安装方式、字体核对、复跑步骤、OOXML 比较方法，以及加密/扫描 PDF、占位符不足、字体缺失、页数超限等限制与处置。
- `assets/page_outline_template.md`：页级大纲空白模板，含主线四行（问题/方法/关键证据/限制）、逐页主张、图表编号、证据定位、讲解备注、限定条件和版面约束，并附交付前自查清单。
- `assets/evidence_map_template.csv`：与引擎输出同构的证据映射表头及一行标注为合成示例的记录。

适用条件是运行环境提供 Python、`python-pptx`、Pillow、LibreOffice 与 Poppler。缺材料、缺模板、依赖失败和部分完成均须如实记录，不能用预制答案代替运行。

## 好效果

执行路径与最高分基线版本完全一致：`SKILL.md`、`scripts/deck_engine.py`、`scripts/render_deck.py`、`examples/synthetic_deck_spec.json`、`GITHUB_URL.txt` 均逐字节相同，因此不会引入新的构建或版式回归。新增三份文本通过 UTF-8、CSV 结构与字段覆盖检查，证据模板列名与引擎实际输出的 `evidence_map.csv` 表头一致。

此前的本地合成 A/B（同一 deck 规格、图片和工具权限）中，最小基线与候选均为 3 页；候选将内容页备注由 0/2 提高到 2/2，证据映射由 0 行提高到 3 行，保存后两页内容页均使用合成模板的 `SYNTHETIC TEMPLATE LAYOUT`，图片/源宽高比由 0.6321 修正为 1.0000，并实际完成 PPTX 保存后重开及 PDF/三页 PNG 渲染。候选构建耗时由 629 ms 增至 1304 ms；渲染为 4103 ms 与 4024 ms，不能据此宣称渲染加速。

这些是本地合成技术对照与文档核验，不是官方基础 Agent 成绩、隐藏案例结果或具体增分预测。

## 公开作品

本题作品所在 GitHub 目录记录于提交包根目录的 `GITHUB_URL.txt`，公开说明、脚本与模板资源与本版同步，便于未登录复核。
