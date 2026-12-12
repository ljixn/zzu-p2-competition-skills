---
name: source-linked-scientific-charts
description: 当需要从真实表格、实验记录或既有图表生成/编辑柱状图、折线图、散点图、箱线图、热图或多面板科研图表，并要求源单元格映射、保源编辑、可编辑 SVG 和投稿导出时使用；不用于选择统计方法、虚构显著性或科研示意图插画。
---

# 数据到图元可回溯的科研图表

将源数据、图元、标注和导出件绑定。当前 `case.json`、任务说明和实际材料规定的图型、字段、单位、统计含义、尺寸与格式优先；样式预设不得覆盖明确要求。

## 1. 读取案例并选择工作流

1. 读取 `/input/case.json`、实际任务说明和 `/input` 材料，取得 `case_id`、`output_contract`、新建/编辑要求及目标产物。每个实际案例使用独立输出位置，不沿用上例 `result.json`。
2. 新图或由源数据重建图：使用 `figure_engine.py` 的表格绑定流程。CSV/TSV 使用物理行，XLSX 明确工作表与表头行；PDF 仅用于核对文献定位，不把图片中估读的数值冒充源表数值。
3. 保留原 SVG 结构的标签/样式修改：使用 `svg_source_editor.py`。原件可编辑时才称保源编辑；仅位图输入需要重建时明确说明。数值变化应由绑定规格重建，不手工替换 SVG 路径坐标。
4. 在 `/app/output` 尽早保存可用的部分图稿和诚实的部分 `result.json`，标明尚缺内容；工具失败后不得报告成功。

## 2. 从真实单元格建立冻结规格

参考 `examples/source_bound_bar_spec.json` 编写 `scientific-figure-spec/v1`。通过 `data_source`、列选择和物理行号绑定数据，避免将数值二次手抄进规格。缺值为 `null`，不得当作 0；含单位的字符串须先核对来源和任务约定，不静默去单位。

```bash
SKILL_ROOT=/skills/weekly-skill
ENGINE="$SKILL_ROOT/scripts/figure_engine.py"
python3 "$ENGINE" bind --spec /app/work/figure_spec.json \
  --out /app/work/figure_spec.bound.json
python3 "$ENGINE" validate --spec /app/work/figure_spec.bound.json
python3 "$ENGINE" build --spec /app/work/figure_spec.bound.json --out /app/output
```

构建会重新读取绑定单元格、核对锚点与实际绘图值，并核对源文件哈希，然后生成唯一图元 ID、来源映射和 SVG 几何反算报告。不要把 `status: exported` 解释为科学正确性认证。图型、误差线、箱线图、多面板、图注及样式的完整接口见 `references/figure_engine.md`。

- 保持原始精度、量级、单位及误差线含义；不自行推断 SD、SE、置信区间或显著性。只有任务明确要求的统计处理才可进行，并单独记录方法。
- 预统计箱线图填写五个来源统计量；原始观测箱线图必须按任务要求调用引擎计算并保留技术警告，不能混作来源预计算结果。
- 样本量、显著性、误差说明通过有来源的 `annotations` 记录。多面板分别配置来源、单位及共享/独立坐标。
- 样式可用 `examples/journal_style_profile.json` 的格式写入独立 JSON，通过 `--style` 加载；比较调整前后 `element_map.csv`，确保数值未改变。

## 3. 保留原稿的局部编辑

先盘点真实目标 ID 与修改前值，再依据实际工作单撰写计划：

```bash
EDITOR="$SKILL_ROOT/scripts/svg_source_editor.py"
python3 "$EDITOR" inspect --svg /app/work/original.svg --out /app/work/svg_inventory.json
python3 "$EDITOR" edit --input /app/work/original.svg \
  --plan /app/work/edit_plan.json --out /app/output --dpi 300
```

每次编辑必须指定唯一 `selector.id`、`expected_old`、新值、理由和来源。Agent 必须先打开来源材料并确认 locator 支持语义修改；工具只检查来源文件是否存在，不用字符串匹配替代科学判断。支持文字及受限样式属性，不支持任意路径坐标替换。原件保存为 `original.svg`；检查 `change_manifest.json` 和 `edit_validation.json`，确认非目标具名元素未变。重复 ID、陈旧计划、缺来源或渲染失败必须停止并说明，不能绕过校验。

## 4. 科学与视觉复核

- 用 `element_map.csv` 对照实际源字段：柱高、点坐标、误差量、图面端点、色阶、系列、图例、面板和单位必须一致。自动几何检查不等同于领域判断。
- 实际打开最终 PNG/PDF，核查裁切、遮挡、乱码、字体替换、图例遮数据、坐标量级误导、多面板错位及小尺寸可读性。发现问题后修改规格或编辑计划并重新导出，不将技术通过当作视觉验收。
- 缺字形会使构建验证失败；画布越界文字列入验证报告，需调整并复核。重复运行须保持同一规格、映射和 SVG 一致。

## 5. 正式结果与动态合同

依据当前 `output_contract` 生成 `/app/output/result.json`，主产物、来源映射、修改记录、不确定性和状态必须指向同一最终版本。明确区分完成、部分完成和失败，以及已实测与未验证内容。

```bash
python3 "$SKILL_ROOT/scripts/result_contract.py" \
  --case /input/case.json --result /app/output/result.json \
  --report /app/output/result_contract_validation.json
```

校验失败时保留诊断并修复；未知合同结构不得自行推定通过。所有 `examples/` 都是合成接口示例，不是平台固定案例、科研结论或正式成绩证据。
