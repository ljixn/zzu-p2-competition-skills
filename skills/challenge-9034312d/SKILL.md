---
name: apparatus-and-research-route-diagrams
description: 当需要从装置清单、装配说明、实验步骤或研究计划生成/编辑实验装置图、工艺流程图、材料流向图、技术路线图，或根据真实源数据表绘制图表时使用；不用于判断方案科学合理性、数值拟合或海报设计。
---

# 实验装置与技术路线的结构化绘图

主产物必须准确表达部件、接口、步骤和流向，或真实源数据的坐标、系列、误差和单位，并可由他人编辑与复跑。案例指定的装置范围、步骤编号、图型和导出要求优先。

## 1. 读取材料与保留原件

读取 `/input/case.json`、原题面和 `/input` 文件，取得 `case_id`、当前 `output_contract`、新建/编辑任务、图型与画布要求。从实际装配说明、方法段落、表格或图注提取部件和连接；PDF 同时渲染相关页面核对空间关系。既有图稿先复制到 `/app/work`，不覆盖原件。尽早在 `/app/output` 保存草图和部分 `result.json`。

## 2. 若任务要求真实源数据图表

先区分数据图与装置/流程图，不把数值结果套成流程框图。若实际输入已有 CSV、TSV 或扁平 JSON 记录，优先用 `chart.table` 读取，不手工逐个转录数值；完整约定和示例见 `references/figure_engine.md`。

- `table.path` 指向实际数据文件，相对路径以 `figure_spec.json` 所在目录解析；`x_column`、每个系列的 `y_column`、可选 `yerr_column` 必须是真实列名。系列用 `filters` 精确筛选记录，例如 `condition=A`，不根据标签猜测类别。
- 数值横轴使用 `x_kind: numeric`，按实际数值距离绘制；分类横轴使用 `x_kind: category`。`line/scatter` 的全局 `chart.x` 只作为未显式给出 `series.x` 时的默认横坐标，逐系列显式 `x` 优先。
- `table.source` 记录原始科研材料的文件和页码、表号或数据范围。若表格由 PDF、论文或工作簿提取到 `/app/work`，须实际解析并核对原件，同时保留原始材料定位；不得把中间 CSV 说成自动验证了原文。
- 缺失值只保留为空隙，不改写为零。除空单元和 JSON `null` 外，`NA`、`ND` 等标记必须在 `missing_values` 中明确声明。不得自动插值、平滑、拟合或补造统计数据。
- 表格模式不混填手工 `x/y/yerr` 数组。原始行顺序保持不变，分组柱状图和分类系列须共享同一组横轴类别，不能自动拼接缺失类别。

`element_map.csv` 给出每个点的源数据记录和列名；`technical_report.json.source_table` 保存首次读取的源文件 SHA-256、筛选后的记录号和缺失单元。规范化规格内嵌选中的数值，可直接复跑，但它是冻结的数据版本；源数据更新后须从原始规格重新绑定。若输入没有可读取表格，沿用逐系列规格，但必须给每个点填写实际来源定位，不能编出表格路径或哈希。

## 3. 建立实体—连接—步骤—流向规格

若任务为装置或流程图，在 `/app/work/figure_spec.json` 编写 `kind: diagram` 规格，详见 `references/figure_engine.md`；数据图表使用 `kind: chart`，沿用第 2 节的表格绑定或参考文档中的逐系列规格，不转换为装置图。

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
- 对数据图逐点核对 $x$、$y$、误差与来源记录；用实际坐标或像素间距确认非等间距数值轴没有退化为等间距索引，并检查误差棒、图例和单位。不要只核对刻度文字。
- 实际打开 PNG/PDF，检查箭头端点、接口对齐、标签遮挡、图例一致性、乱码、画布溢出和缩小后的可读性。
- 修改后重新生成映射与导出件；`exported` 不代表连接或流程语义已验收。

## 6. 正式结果

按当前 `output_contract` 生成 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`。结果应指向最终 SVG/PDF/PNG、来源/修改记录和真实状态；部件参数缺失、描述歧义与导出失败分别说明，不用推测值补齐。

`examples/synthetic_figure_spec.json` 是示意图合成接口示例；`examples/synthetic_table_spec.json` 与 `examples/synthetic_measurements.csv` 是真实表格绑定的合成接口示例，均不是正式案例答案或真实科研数据。
