---
name: apparatus-and-research-route-diagrams
description: 当需要从装置清单、装配说明、实验步骤或研究计划生成/编辑实验装置图、工艺流程图、材料流向图或技术路线图时使用；不用于判断方案科学合理性、数值拟合或海报设计。
---

# 实验装置与技术路线的结构化绘图

主产物必须准确表达部件、接口、步骤和流向，并可由他人编辑与复跑。案例指定的装置范围、步骤编号和导出要求优先。

## 1. 读取材料与保留原件

读取 `/input/case.json`、原题面和 `/input` 文件，取得 `case_id`、当前 `output_contract`、新建/编辑任务、图型与画布要求。从实际装配说明、方法段落、表格或图注提取部件和连接；PDF 同时渲染相关页面核对空间关系。既有图稿先复制到 `/app/work`，不覆盖原件。尽早在 `/app/output` 保存草图和部分 `result.json`。

## 2. 建立实体—连接—步骤—流向规格

在 `/app/work/figure_spec.json` 编写 `kind: diagram` 规格，详见 `references/figure_engine.md`。

具有明确主序列或阶段依赖的新图，优先使用 `layout: {"mode":"layers","layers":[...]}`：按材料顺序列出各层节点，将真正的并行支路放进同一层，省略节点的 `x/y/w/h`。引擎据此计算确定性几何布局并处理中英混排换行。层序只安排已有节点的位置，连接方向仍由 `edges.from/to` 逐条依据材料确定；不得把布局先后顺序当作补造关系的依据。空间装配关系本身比流程顺序更重要的复杂装置，继续使用显式坐标。

- 部件节点保留来源名称、数量和必要接口标识；同类部件用唯一 ID，不凭外形合并。
- 连接、装配、包含与并列分别表达，不把空间邻接当作管路连接，不补画材料未说明的接口。
- 主序列按来源编号；并行支路、循环回流、终止条件与阶段依赖用相应拓扑表达。步骤编号与正文逐条对应。
- 物料、能量和信息流向使用有向边；分流、合流、回流与废料出口不得出现无来源箭头或反向连接。
- 技术路线按阶段目标、输入输出和依赖组织，而非把所有研究内容并列排列。每个科学/工程元素均填来源锚点。

## 3. 生成可编辑文件

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

输出 SVG、PDF、PNG、`element_map.csv`、规范化规格和技术报告。复杂接口可在 SVG 副本上精细调整，但须保留文本、命名元素和来源映射，并用 `render-svg` 重新导出。

## 4. 对照来源与实际预览

- 按材料顺序核对每个部件、接口、连接方向、步骤编号、回流和阶段依赖；检查是否漏掉关键单元或把并行步骤改成先后关系。
- 实际打开 PNG/PDF，检查箭头端点、接口对齐、标签遮挡、图例一致性、乱码、画布溢出和缩小后的可读性。
- 修改后重新生成映射与导出件；`exported` 不代表连接或流程语义已验收。

## 5. 正式结果

按当前 `output_contract` 生成 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`。结果应指向最终 SVG/PDF/PNG、来源/修改记录和真实状态；部件参数缺失、描述歧义与导出失败分别说明，不用推测值补齐。

`examples/synthetic_figure_spec.json` 是合成接口示例，不是正式案例答案。
