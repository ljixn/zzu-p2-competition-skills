# 源绑定科研图表引擎接口

`figure_engine.py` 从源绑定 JSON 规格生成 SVG、PDF、PNG、映射表和检验报告；`table_source.py` 读取真实表格；`svg_source_editor.py` 执行受约束的局部编辑；`result_contract.py` 核对当前结果结构。实际案例、科学含义、统计适用性及最终视觉效果由 Agent 依据原材料判断，脚本不替代这些评审。

## 1. 环境、命令与输入优先级

依赖 Python 3、Matplotlib、NumPy、Pillow；XLSX 读取需要 openpyxl；SVG 保源编辑及 `render-svg` 需要 CairoSVG。运行不访问网络，不在正式执行时临时下载依赖。缺失依赖必须明确记录，不能把未导出的文件列为完成。

```bash
ENGINE=/skills/weekly-skill/scripts/figure_engine.py
python3 "$ENGINE" bind --spec RAW.json --out BOUND.json
python3 "$ENGINE" validate --spec BOUND.json
python3 "$ENGINE" build --spec BOUND.json --out /app/output
python3 "$ENGINE" build --spec RAW.json --out /app/output --style STYLE.json
```

`bind` 是冻结来源版本的推荐方式。`build` 也可直接处理未绑定规格并自动绑定；已带 `binding_status: bound_from_cells` 的规格不会再次自动绑定。若源单元格或源文件哈希变化，冻结规格构建失败，需由 Agent 核对变化后明确重新绑定，而不是静默采用新值。

共享字段：

```json
{
  "schema_version": "scientific-figure-spec/v1",
  "kind": "chart",
  "case_id": "read-from-case.json",
  "title": "Source-faithful title",
  "canvas": {"width_in": 7, "height_in": 4.5, "dpi": 300, "background": "#FFFFFF", "transparent": false},
  "font": "auto",
  "style": {},
  "notes": "Only source-supported conditions or explicit uncertainty"
}
```

`style` 支持 `font_size`、`label_size`、`title_size`、`tick_size`、`legend_size`、`panel_label_size`、`line_width`、`marker_size`、`cap_size`、`grid` 和 `legend_location`。独立样式文件可含 `canvas`、`font`、`style`；规格内明确字段覆盖预设。字体优先实际可用的 CJK 字体，缺字形验证失败。DPI 支持 72–1200，交付以任务指定尺寸和分辨率为准。

## 2. 表格到单元格绑定

单图 `chart` 或每个 `panels[]` 均可声明：

```json
{
  "type": "bar",
  "data_source": {"file": "/input/data.xlsx", "sheet": "Measurements", "header_row": 1, "rows": [2, 3, 4]},
  "x_column": "condition",
  "series": [{
    "name": "Treatment",
    "y_column": "response",
    "yerr_low_column": "response_lower",
    "yerr_high_column": "response_upper",
    "error_meaning": "The meaning explicitly stated by the source"
  }]
}
```

支持 `.csv`、`.tsv`、`.txt` 和 `.xlsx`。CSV 默认逗号，TSV 默认制表符，文本使用 UTF-8/UTF-8 BOM；XLSX 通过 `data_only=True` 读取缓存值，不重算公式。多工作表文件必须明确 `sheet`，多行题头需指定真实 `header_row`。若给出 `rows`，它们是包含表头位移后的**物理行号**，不是从 0 开始的数据索引，不得重复。

`x_column` 对柱状图提供分类及来源。折线/散点图可在某系列单独设置 `x_column`；数值横轴另设 `x_type: "numeric"`，否则分类值按各系列横坐标位置绘制。源列缺名、重复列名、非裸数值、无效行号均报错；空单元格及声明的 `missing_tokens` 转为 `null`，保留为空隙/空柱，不转为零。

绑定后每个来源锚点含 `file`、`locator`、`sheet`（XLSX）、`column`、`cell`、`header_row` 和原始 `raw_value`。`source_manifest` 含源文件 SHA-256；绑定锚点另存 `normalized_value`，与实际绘图值逐一核对，防止只修改冻结规格数值而保留旧锚点。原始单元格验证的缓存键包含源文件内容哈希，不使用可能过期的路径缓存。手工规格仍可填 `y`、`x` 与 `source`；需要点级来源时使用对应的 `point_sources` 数组。手工单元格锚点也会在构建时回读，但只有人为文本定位时，脚本不能判断科学来源是否正确。

### 热图矩阵绑定

```json
{
  "type": "heatmap",
  "data_source": {"file": "/input/matrix.csv"},
  "y_column": "gene",
  "matrix_columns": ["sample_1", "sample_2", "sample_3"],
  "cbar_label": "Source-defined normalized expression"
}
```

每行是源表的一行，每列对应 `matrix_columns` 的一列。可用已有 `y` 数组代替 `y_column`，长度必须相符。热图数据单元格以矢量矩形绘制并逐一分配 SVG ID；色标可包含非数据栅格渐变，验证针对数据坐标轴和实际数据单元格。

### 箱线图预统计绑定

每个系列通过 `summary_columns` 指定同一物理行中的 `min`、`q1`、`median`、`q3`、`max` 五列，生成 `summary` 与 `summary_sources`。可按需另给 `outliers` 及 `outlier_sources`。箱线图领域定义及离群值含义来自任务和来源，不由脚本猜测。

## 3. 字面值图表、误差线与图注

柱状图示例：

```json
{
  "kind": "chart",
  "chart": {
    "type": "bar",
    "x": ["Control", "Treatment"],
    "x_label": "Condition",
    "y_label": "Response (a.u.)",
    "series": [{
      "name": "Reported mean",
      "y": [1.2, 2.4],
      "yerr": [0.1, 0.2],
      "error_meaning": "SE, as defined in source Table 2 note",
      "source": {"file": "/input/data.csv", "locator": "columns condition,response,SE; rows 2–3"}
    }]
  }
}
```

对称误差可为 `yerr: [..]`；非对称误差写成 `yerr: {"low": [...], "high": [...]}`。误差值非负，上下图面端点分别为 $y-y_{low}$ 和 $y+y_{high}$。对应来源使用 `yerr_point_sources`，或非对称的 `yerr_low_sources`、`yerr_high_sources`。`element_map.csv` 的 `raw_value` 保存来源误差量，`plotted_value` 保存图面端点，不能混用。误差帽以点为单位，不随横轴数据量级缩放。

折线/散点系列的 `x` 可为数值或分类字符串，缺省为索引；为散点分配独立 SVG 对象，折线主路径与点位分别保留。缺失 `x` 不可绘制并触发规格错误，缺失 `y` 保留为空隙。

来源明确要求的文本注释可用：

```json
"annotations": [{
  "id": "sample-size",
  "text": "n = 6; source-stated significance code: * P < 0.05",
  "coordinates": "axes", "x": 0.03, "y": 0.92, "font_size": 8,
  "source": {"file": "/input/legend.txt", "locator": "Figure 3 legend, sample sizes and significance"}
}]
```

`coordinates: "axes"` 使用 0–1 轴分数坐标，`"data"` 使用数值数据坐标。脚本只负责文本、来源和 SVG ID，不推算样本量、误差定义或统计显著性。

## 4. 箱线图与多面板

原始观测箱线图：

```json
{"type": "boxplot", "series": [{"name": "Observed", "y": [1.1, 1.8, 2.4, 4.2], "source": {"file": "/input/observations.csv", "locator": "response column"}}]}
```

`point_sources` 若使用必须与 `y` 等长，不得用空数组冒充完整点级映射。原始观测箱线图由 Matplotlib 计算常规箱体统计并在技术报告中明确警告名单；不可称为来源预统计值。预统计形式：

```json
{"type": "boxplot", "series": [{
  "name": "Source quartiles",
  "summary": {"min": 1, "q1": 2, "median": 3, "q3": 4, "max": 5},
  "summary_sources": {
    "min": {"file": "/input/summary.csv", "locator": "min column"},
    "q1": {"file": "/input/summary.csv", "locator": "q1 column"},
    "median": {"file": "/input/summary.csv", "locator": "median column"},
    "q3": {"file": "/input/summary.csv", "locator": "q3 column"},
    "max": {"file": "/input/summary.csv", "locator": "max column"}
  },
  "source": {"file": "/input/summary.csv", "locator": "Summary row 3"}
}]}
```

多面板不使用 `chart`，而使用：

```json
{
  "layout": {"nrows": 1, "ncols": 2, "sharex": false, "sharey": false},
  "panels": [
    {"id": "A", "label": "a", "type": "line", "series": []},
    {"id": "B", "label": "b", "type": "bar", "x": ["Control"], "series": []}
  ]
}
```

每个面板直接采用单图 `chart` 的字段，可各自使用 `data_source`。默认共享坐标为 false；只有任务和来源允许时才开启。不同图型、单位和量程需要独立轴时不得强行共享。示例中空系列仅用于展示结构，实际构建会拒绝。

## 5. 输出与技术检查

构建输出：

- `figure.svg`：保留文字和数据图元的可编辑矢量文件，具名点级、误差线和面板 ID；
- `figure.pdf`、`figure.png`：按实际配置导出，报告像素尺寸、DPI、颜色模式及字体；
- `figure_spec.normalized.json`：带完整数值与来源规格的规范化输入；
- `element_map.csv`：`source_cell`、`raw_value`、`plotted_value`、`svg_element_id`、面板、角色和误差含义；
- `validation_report.json`：来源覆盖、回读单元格、清单哈希、几何反算、缺字形和画布越界文字；
- `technical_report.json`：导出与验证状态、警告和文件哈希。

SVG 校验读取实际 M/L/C/Q/H/V 绝对路径坐标，对二次和三次 Bézier 曲线通过导数求真实极值，按 SVG 点单位计算误差。坐标变换、相对命令及未支持的路径形式不会默认为通过。聚合箱线图观测、离群值与来源摘要图元标注为 aggregate，而不伪装一对一几何。非目标缺失值保留为空，不纳入几何通过数。`status: exported` 仅意味着自动技术检查已完成，不证明来源语义、统计适用性或最终视觉质量。

## 6. SVG 保源编辑

```bash
EDITOR=/skills/weekly-skill/scripts/svg_source_editor.py
python3 "$EDITOR" inspect --svg INPUT.svg --out INVENTORY.json
python3 "$EDITOR" edit --input INPUT.svg --plan PLAN.json --out /app/output --dpi 300
```

计划格式：

```json
{
  "schema_version": "source-preserving-svg-edit-plan/v1",
  "case_id": "actual-case-id",
  "edits": [{
    "selector": {"id": "text_12"},
    "operation": "set_text",
    "expected_old": "Old source label",
    "value": "Revised source label",
    "reason": "Actual workorder requirement",
    "source": {"file": "/input/workorder.txt", "locator": "label revision instruction"}
  }]
}
```

操作仅含 `set_text`、`set_attribute`、`set_style_property`。允许属性为填充、描边、透明度、字体和文字对齐等白名单样式；不允许修改 `d`、坐标变换或任意路径数据。`expected_old` 必须存在且等于实际旧值，允许为 `null`，以避免陈旧计划误改。

编辑输出 `original.svg`、`figure.svg`、`figure.pdf`、`figure.png`、`change_manifest.json`、`edit_validation.json` 和 `technical_report.json`。输入 SVG 的重复 ID、缺来源、无修改理由、来源文件不存在或非白名单操作均失败。来源文件存在不等于 locator 足以授权语义修改；Agent 必须打开材料核对实际指令和数据，技术报告会明确保留这一复核要求。输入路径若会被输出 `figure.svg` 或 `original.svg` 覆盖，将在写入前失败。校验允许目标及其具名祖先因目标变化而变化，其余具名元素需保持序列化内容一致。外部 SVG 的结构超出这些约束时，应说明局限并选择有依据的重建流程，不强行声称保源编辑成功。

## 7. 动态结果合同

```bash
python3 /skills/weekly-skill/scripts/result_contract.py \
  --case /input/case.json --result /app/output/result.json \
  --report /app/output/result_contract_validation.json
```

校验 `case_id` 与当前案例一致，支持 `output_contract` 直接提供的 JSON Schema 子集，或 `schema`/`json_schema` 包装；支持常见类型、`required`、`properties`、字段映射、`items`、`enum`、`const`、`additionalProperties: false`、数组/字符串长度和数值上下限。布尔值与数值区分处理，非有限 JSON 常量被拒绝。未知结构或未支持的合同约束直接失败，不推定默认格式或静默忽略约束。该工具只验证结构与案例身份；主产物、来源和视觉/语义说明仍需 Agent 按真实任务核验。

## 8. 兼容的科研示意图接口

原引擎的 `kind: diagram` 保留用于兼容：节点、组和边按归一化坐标手工布置，支持 `rounded`、`rect`、`ellipse`、`diamond` 和 `activation`、`inhibition`、`binding`、`modification`、`transport`、`flow`、`dependency`。来源锚点与旧版一致。`kind: chart` 的数据绑定与 SVG 几何检查不自动迁移为机制/通路图的科学判定。本题重点是真实数值驱动的数据图表，不借此处理超出任务范围的科研插画。

示例文件全部是合成接口材料，不含正式固定案例、白板或预生成正式答案。
