---
name: source-linked-scientific-charts
description: 当需要从真实表格、实验记录或既有图表生成/编辑柱状图、折线图、散点图、热图及多面板科研图表，并要求数据映射、可编辑 SVG 和投稿导出时使用；不用于选择统计方法、虚构显著性或科研示意图插画。
---

# 数据到图元可回溯的科研图表

核心是把源数据、图元、标注和导出件绑定起来。当前案例规定的图型、字段、单位、尺寸和导出格式优先。

## 1. 读取案例与数据

1. 读取 `/input/case.json`、实际任务说明和 `/input` 材料，取得当前 `case_id`、`output_contract`、新建/编辑要求、目标图型与格式。
2. 直接读取 CSV/TSV/XLSX 的真实工作表、列名和单元格；PDF 同时保留页码、图表编号和必要的页面渲染。记录缺失值、重复列、单位与既有误差线含义。
3. 编辑既有图表时先复制原件到 `/app/work`，记录需保留和需修改的系列、标签与样式。尽早在 `/app/output` 保存草图和部分 `result.json`。

## 2. 建立可复核的数据规格

在 `/app/work/figure_spec.json` 中编写 `kind: chart` 的 `scientific-figure-spec/v1` 规格，详见 `references/figure_engine.md`。

- 数值直接来自指定字段；每个系列填写 `source.file` 与精确行列范围，有点级来源时填写 `point_sources`。缺值用 `null`，不得当作 0。
- 保持数值精度、量级和单位；除非任务明确要求且方法已记录，不重新计算均值、误差、显著性或归一化结果。
- 轴标题、刻度、图例、样本量、误差线和显著性标注必须与来源逐项一致。图例顺序、颜色和标记不得与系列错配。
- 多面板图按来源图号设置面板标签与共享/独立坐标，避免错用统一量程。

## 3. 生成与导出

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/figure_engine.py" validate --spec /app/work/figure_spec.json
python3 "$SKILL_ROOT/scripts/figure_engine.py" build --spec /app/work/figure_spec.json --out /app/output
```

交付 `figure.svg`（可编辑文本和数据图元）、`figure.pdf`、`figure.png`、`element_map.csv`、规范化规格和技术报告。若需直接编辑 SVG，保留原稿并在副本上修改，再用 `render-svg` 生成真实预览。

## 4. 保存后复核

- 逐点或按可验证抽样核对 `element_map.csv` 与源单元格，确认柱高、点位置、误差线、色阶、图例和坐标量级没有改变数据含义。修改单个柱时，定位映射中同名的 `series-i-point-j` SVG ID；不要把同组柱或分组 ID 当作单点 ID。
- 实际打开 PNG/PDF，检查标签截断、乱码、遮挡、面板错位、图例遮挡数据、刻度误导及小尺寸可读性。发现缺陷后仅修改相关映射或布局，并重新导出。
- 检查重复运行是否由同一规范化数据生成同一结构；技术导出状态不等于科学正确性或视觉验收。

## 5. 正式结果

依据当前 `output_contract` 写 `/app/output/result.json`，保留全部必需字段、类型与 `case_id`。主结果、来源映射、运行状态、不确定性和修改记录必须指向同一最终版本；缺列、缺值、字体或导出失败分别说明，不伪造成功。辅助诊断放伴随文件。

`examples/synthetic_figure_spec.json` 仅为合成接口示例，不是正式案例结果。
