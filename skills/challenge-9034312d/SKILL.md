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

- 部件节点保留来源名称、数量和必要接口标识；同类部件用唯一 ID，不凭外形合并。材料明确给出装置类型时，用 `role` 选择 `vessel`、`reactor`、`pump`、`valve`、`instrument`、`heat_exchanger`、`column`、`filter`、`input`、`output` 或 `waste`；类型不明时用 `generic`，不得为了图面好看推测设备。
- 连接、装配、包含与并列分别表达，不把空间邻接当作管路连接。材料明确给出接口时，在节点 `ports` 中保留接口 ID 与方位，并以边的 `from_port`、`to_port` 绑定端点；没有接口依据时省略端口，不补画虚构接口。接口方位和 `via` 只用于排布既有连接，不代表新增科学关系。
- 主序列按来源编号；来源存在步骤或阶段编号时，将原编号写入节点 `step`，由引擎生成编号徽标，不自行重排或补号。并行支路、循环回流、终止条件与阶段依赖用相应拓扑表达；回流、跨区支路用 `via` 绕行其他部件，避免与正向管路叠合。
- 物料、能量和信息流向使用有向边；分流、合流、回流与废料出口不得出现无来源箭头或反向连接。每条边核对实际 `from`、`to` 和可选端口，而不是只核对标签。
- 技术路线按阶段目标、输入输出和依赖组织，而非把所有研究内容并列排列。每个科学/工程元素均填来源锚点；显式接口继承所属部件的来源，独立接口证据应写入节点 `source.locator`。

## 3. 生成可编辑文件

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

输出 SVG、PDF、PNG、`element_map.csv`、规范化规格和技术报告。复杂接口可在 SVG 副本上精细调整，但须保留文本、命名元素和来源映射，并用 `render-svg` 重新导出。

## 4. 对照来源与实际预览

- 按材料顺序核对每个部件、接口、连接方向、步骤编号、回流和阶段依赖；检查是否漏掉关键单元或把并行步骤改成先后关系。逐项确认 `role` 有材料依据，`step` 与原文完全一致，端口映射没有互换 `from`/`to`。
- 实际打开 PNG/PDF，检查箭头端点、接口对齐、标签遮挡、图例一致性、乱码、画布溢出和缩小后的可读性；特别查看分流、回流及 `via` 各线段是否穿过其他设备或切断标签。
- 修改后重新生成映射与导出件；`exported` 不代表连接或流程语义已验收。

## 5. 正式结果

按当前 `output_contract` 生成 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`。结果应指向最终 SVG/PDF/PNG、来源/修改记录和真实状态；部件参数缺失、描述歧义与导出失败分别说明，不用推测值补齐。

`examples/synthetic_figure_spec.json` 是合成接口示例，不是正式案例答案。
