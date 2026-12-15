# Graphical Abstract 提交说明

## 好任务

Graphical Abstract 要把“研究问题—方法—核心结果—结论”压缩为单页可核验视觉语言。常见失败是实体张冠李戴、通路方向错误、数据编码与图例不一致、只交付不可编辑位图。本题聚焦科学表达、可编辑性和来源可复核。

## 好作品

Skill 使用 `scientific-figure-spec/v1` 的 `graphical_abstract` 复合规格，固定四个阅读面板并可为每个面板选择 diagram、chart 或 text。`figure_engine.py` 输出可编辑 SVG、PDF、PNG、`element_map.csv` 和技术报告。`proof.py` 读取来源文件并核验 quote、页码、行列与数值来源，输出 `evidence_index.json`。`amend.py` 在复制 SVG 上按 ID 精确修改并记录旧值/新值 ledger。`finalize.py` 动态透传 `output_contract`，生成含状态、不确定性、变更记录和哈希的 `result.json`。

适用条件是运行环境提供 Python、Matplotlib、NumPy、Pillow；PDF 证据核验需要 `pdftotext`，SVG 再渲染可用 CairoSVG 或其他真实渲染器。缺依赖、材料不足和部分完成均如实记录，不用预制答案或装饰图形替代。

## 好效果

本地合成接口示例覆盖四面板、diagram、真实数据 chart 和条件受限结论。`validate` 校验面板不重叠、阅读顺序完整、图例/连接一致；`build` 输出稳定 SVG 元素 ID；`proof` 区分 blocking 与 warning；`amend` 要求旧文本完全匹配，防止误改；`finalize` 保证 result 与最终产物哈希一致。这些是合成技术对照，不是官方隐藏案例成绩或基础 Agent 对照证明。
