---
name: apparatus-and-research-route-diagrams
description: 当需要从装置清单、装配说明、实验步骤或研究计划生成/编辑实验装置图、工艺流程图、材料流向图或技术路线图时使用；不用于判断方案科学合理性、数值拟合或海报设计。
---

# 实验装置与技术路线的结构化绘图

主产物必须准确表达部件、接口、步骤和流向，并可由他人编辑与复跑。案例指定的装置范围、步骤编号和导出要求优先。

## 1. 读取材料与保留原件

读取 `/input/case.json`、原题面和 `/input` 文件，取得 `case_id`、当前 `output_contract`、新建/编辑任务、图型与画布要求。从实际装配说明、方法段落、表格或图注提取部件和连接；PDF 同时渲染相关页面核对空间关系。既有图稿先复制到 `/app/work`，不覆盖原件。尽早在 `/app/output` 保存草图和部分 `result.json`。

## 2. 若任务要求保留已有 SVG 的编辑

当 `/input`、`case.json` 或原任务给出已有 SVG，并要求修改标签、文字、配色或局部样式时，先识别这是不是源文件保留式编辑。不要为了套用绘图流程而把原图重建为通用框图。适用时使用 `scripts/svg_editor.py`，详见 `references/svg_editing.md`：

1. 将原 SVG 复制到 `/app/work`，保留原始文件及其路径、版本和 SHA；用 `inspect-svg` 找到确切图层 ID 和旧文字。目标导出文件名按当前案例约定选择。
2. 每场修改记录 `element_id`、旧内容证据、请求值和实际来源定位。文字用 `set_text`，颜色/线型/字号等受支持样式用 `set_style`；本工具不擅自新增、删除、移动实体或重画连接。
3. 执行编辑并真实渲染预览：

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/svg_editor.py" inspect-svg --svg /app/work/source.svg > /app/work/svg_elements.json
python3 "$SKILL_ROOT/scripts/svg_editor.py" edit-svg --svg /app/work/source.svg --edits /app/work/edits.json --out /app/output --name figure --dpi 300
```

工具保持输入原件不变，验证未请求修改的元素子树，输出编辑后 SVG、逐元素 `edit_map.csv`、`edit_report.json` 及真实 PDF/PNG。`exported` 或 DOM 保留检查不等于文字不遮挡或修改符合科研源意，仍须实际打开最终预览。移动/增删实体、重构路径或非 SVG 原稿需要其他实际可保留源结构的编辑方法；不可用未经证实的重绘冒充原样编辑。若依赖或导出失败，保留可编辑部分结果并如实说明，不伪称全部导出完成。

## 3. 建立实体—连接—步骤—流向规格

只有新建示意图、机制图、流程图、技术路线图或真实数据图表时，在 `/app/work/figure_spec.json` 编写对应规格，详见 `references/figure_engine.md`。已有 SVG 的文字/样式编辑优先使用上节，不把保留式编辑套成从空白重画。

- 部件节点保留来源名称、数量和必要接口标识；同类部件用唯一 ID，不凭外形合并。
- 连接、装配、包含与并列分别表达，不把空间邻接当作管路连接，不补画材料未说明的接口。
- 主序列按来源编号；并行支路、循环回流、终止条件与阶段依赖用相应拓扑表达。步骤编号与正文逐条对应。
- 物料、能量和信息流向使用有向边；分流、合流、回流与废料出口不得出现无来源箭头或反向连接。
- 技术路线按阶段目标、输入输出和依赖组织，而非把所有研究内容并列排列。每个科学/工程元素均填来源锚点。

## 4. 生成可编辑文件

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

输出 SVG、PDF、PNG、`element_map.csv`、规范化规格和技术报告。复杂接口可在 SVG 副本上精细调整，但须保留文本、命名元素和来源映射，并用 `render-svg` 重新导出。

## 5. 对照来源与实际预览

- 按材料顺序核对每个部件、接口、连接方向、步骤编号、回流和阶段依赖；检查是否漏掉关键单元或把并行步骤改成先后关系。
- 实际打开 PNG/PDF，检查箭头端点、接口对齐、标签遮挡、图例一致性、乱码、画布溢出和缩小后的可读性。
- 修改后重新生成映射与导出件；`exported` 不代表连接或流程语义已验收。

## 6. 正式结果

按当前 `output_contract` 生成 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`。结果应指向最终 SVG/PDF/PNG、来源/修改记录和真实状态；部件参数缺失、描述歧义与导出失败分别说明，不用推测值补齐。

`examples/synthetic_figure_spec.json` 是新建图的合成接口示例；`examples/synthetic_editable.svg` 与 `examples/synthetic_edits.json` 是源文件保留式编辑的合成接口示例，均不是正式案例答案。
