# 复跑环境与版式核对

本文件对应提交包内的 Skill 版本，供他人在自己的机器上复跑同一版式、核对导出结果。它不是正式案例答案，也不替代 `SKILL.md` 的执行流程。

## 已验证环境

以下版本来自作者在公开论文与合成模板上的实测记录，不是对平台评测环境的声明：

| 组件 | 实测版本 | 用途 |
|---|---|---|
| Python | 3.12.4 | 运行脚本 |
| python-pptx | 1.0.2 | 读取/生成可编辑 PPTX、占位符与备注 |
| Pillow | 12.1.1 | 读取图片尺寸、保持宽高比 |
| LibreOffice / soffice | 24.2.7.2 (420 Build:2) | PPTX → PDF |
| Poppler `pdftoppm` / `pdfinfo` | 24.02.0 | PDF → 逐页 PNG、页数核对 |
| Poppler `pdftotext` | 24.02.0 | 论文文本提取与数值/图号核对 |
| `pdffonts` | 可选 | 导出 PDF 的字体清单 |

不同 LibreOffice 或字体环境可能改变换行与占位符度量；更换版本后必须重新渲染并逐页复核，不能沿用旧的版式结论。

## 安装与来源

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --prefer-binary 'python-pptx==1.0.2' 'Pillow==12.1.1'
# LibreOffice 与 Poppler 使用系统包管理器安装，例如 Debian/Ubuntu:
#   apt-get install libreoffice poppler-utils
# 安装后自行核对版本: soffice --version; pdftotext -v
```

- 脚本运行不需要网络，不读取作者个人文件；论文、模板、起始 deck 均来自当前案例的 `/input`。
- Skill 在评测环境安装于 `/skills/weekly-skill`；本地复跑时把 `SKILL_ROOT` 指向本目录即可。
- 字体通过系统 `fc-list` 或案例提供的 font-discovery 工具发现；缺失字体须先安装或在模板中替换，再重新渲染。

## 复跑与核对步骤

```bash
SKILL_ROOT=/path/to/this-skill
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck /path/to/template.pptx --out work/template_inspection.json
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec work/deck_spec.json --out output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck output/presentation.pptx --out output/rendered --dpi 150
python3 "$SKILL_ROOT/scripts/deck_engine.py" inspect --deck output/presentation.pptx --out output/deck_inspection.json
```

核对以下记录，而不是只看 `saved`/`rendered` 状态：

1. `output/technical_report.json` 的 `slide_layouts` 与 `template_inspection.json` 中实际版式一致，`source_deck_untouched` 为 true（edit 模式不改写原稿）。
2. `output/rendered/render_report.json` 的 `source_deck_sha256` 等于当前 PPTX 哈希，`pdf_pages`、`png_count` 等于幻灯片数，`pdf_fonts` 中没有意外的替换字体。
3. 逐页查看 `rendered/slide-*.png`，检查溢出、遮挡、乱码、图片变形和模板破坏。
4. 需要比较两版 PPTX 时，比较解压后的 OOXML 内容；ZIP 字节哈希会因打包时间戳不同而变化，不能据此判定内容差异。
5. `evidence_map.csv` 的每一行应能回到论文具体页码/章节/图表，`assets/evidence_map_template.csv` 提供同一列结构。

## 适用范围与已知限制

- 适用于把真实论文或研究材料组织为带证据的可编辑学术 PPT；不负责论文精读结论生成、科研绘图设计或学术写作润色。
- 加密或纯扫描 PDF 需先解密或 OCR，并在结果中说明；不得凭图号猜测数值。
- 模板占位符不足时在 spec 中显式设置 `body_box`；页数超限须删减或合并页面，而不是缩小到不可读字号。
- 图表无法提取时保留页码/图表定位并说明限制，不使用占位图冒充原图。
- 修改引擎后应重跑同规格父子对照与渲染复核，并更新本文件的实测版本记录。
