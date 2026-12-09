# ZZU Phase 2 Competition Skills

本仓库公开第二期玻尔校赛九道题的参赛 Skill 及必要文本资源。各目录可独立安装为 `/skills/weekly-skill`，正式运行时读取平台提供的 `/input/case.json` 和实际材料，不包含平台固定案例、预生成正式答案或访问凭证。

## 任务目录

| Task ID | 方向 | 主产物 |
|---|---|---|
| [challenge-98e5a474](skills/challenge-98e5a474/) | 科研示意图生成与编辑 | 可编辑 SVG、PDF、PNG、元素来源映射 |
| [challenge-1bd90d8a](skills/challenge-1bd90d8a/) | 科研数据图表生成与编辑 | 数据图元映射、可编辑 SVG、PDF、PNG |
| [challenge-83d4f050](skills/challenge-83d4f050/) | 生物机制与通路图 | 实体/区室/关系统一建模、SVG/PDF/PNG |
| [challenge-9034312d](skills/challenge-9034312d/) | 实验装置与技术路线 | 部件、连接、步骤和流向的结构化图稿 |
| [graphical-abstract-7030fff2](skills/graphical-abstract-7030fff2/) | 图形摘要 | 问题—方法—结果—结论的单页可编辑图稿 |
| [ppt-c7b80f0d](skills/ppt-c7b80f0d/) | 论文转学术 PPT | 模板继承的 PPTX、页级证据、备注和逐页渲染 |
| [ppt-6ad93034](skills/ppt-6ad93034/) | 学术 PPT 生成与编辑 | 来源保持编辑、修改记录、PPTX/PDF/PNG |
| [challenge-20870c35](skills/challenge-20870c35/) | 学术汇报内容组织 | 听众与时长适配的页序、主张、证据和备注 |
| [ppt-710fbc72](skills/ppt-710fbc72/) | 学术 PPT 模板适配 | 真实母版/布局继承、整册一致性与渲染检查 |

## 使用与依赖

每题根目录的 `SKILL.md` 给出触发范围、运行流程和正式输出要求，`references/` 说明结构化规格、命令、依赖及限制，`scripts/` 提供实际执行工具，`examples/` 仅包含标明为合成的接口示例。

图稿工具需要 Python、Matplotlib 与 CairoSVG；演示工具需要 Python、`python-pptx`、Pillow、LibreOffice 和 Poppler。正式案例的 `output_contract`、数据和科学内容以平台实际输入为准。

## 验证范围

本地合成研发测试覆盖正常例、边界例、失败路径、重复运行、干净安装路径及真实 PDF/PNG 渲染。公开示例不构成平台正式成绩、隐藏案例正确性或相对基础 Agent 的增分证明。
