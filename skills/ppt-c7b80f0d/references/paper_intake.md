# Paper intake and source-bound figure assets

`paper_intake.py` is the upstream source-fidelity stage for `deck_engine.py`. It extracts page-addressable text, identifies possible figure/table captions, renders selected original PDF pages, and creates visually reviewed crops with persistent provenance. It does not summarize a paper, decide which result matters, certify a caption automatically, or turn a raster crop into editable data.

## Dependencies and budget

- Poppler: `pdfinfo`, `pdftotext`, and `pdftoppm`;
- Pillow for the `crop` command;
- Python 3; no network service or PyMuPDF dependency.

Install Pillow with `python3 -m pip install Pillow` if it is absent. The other presentation dependencies are listed in `references/deck_engine.md`. Default intake renders at most 12 pages containing caption candidates at 180 DPI. Render selected additional pages rather than an entire long paper when the case budget is limited.

## 1. Build the source index

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/paper_intake.py" intake \
  --pdf /input/actual-paper.pdf \
  --out /app/work/paper \
  --render captions --max-render-pages 12 --dpi 180
```

Use the actual case PDF path. The command writes:

- `source_manifest.json`: source hash, page count, encryption flag, per-page text counts, render inventory and warnings;
- `paper_layout.txt` and `pages/page-NNNN.txt`: layout-preserving text with explicit PDF page mapping;
- `caption_candidates.json` and `.csv`: candidate ID, label, page, text-line range, caption text and role;
- `rendered/page-NNNN.png`: original pages selected for visual confirmation.

`caption_candidate` and `in_text_reference_candidate` are heuristic roles. Both require review. A line such as “Table 2 summarizes …” is normally body text, not a caption; its `in_text_reference_candidate` role prevents direct cropping. Missing candidates, multi-line captions and unusual numbering must be resolved by reading the page, not by assuming the index is complete.

## 2. Render and inspect selected pages

If a needed page was outside the intake render budget:

```bash
python3 "$SKILL_ROOT/scripts/paper_intake.py" render \
  --manifest /app/work/paper/source_manifest.json \
  --pages 3,8-9 --dpi 180
```

Open the actual page PNG. Confirm that the label, caption and graphical/table content belong together, and distinguish experimental results from architecture diagrams and other authors' work. The page image is evidence for selection; it is not automatically a suitable slide figure.

## 3. Crop a confirmed figure or table

```bash
python3 "$SKILL_ROOT/scripts/paper_intake.py" crop \
  --manifest /app/work/paper/source_manifest.json \
  --caption-id p0003-figure-01 \
  --box 0.29 0.07 0.43 0.46 \
  --out /app/work/paper/assets/figure-1.png
```

`--box X Y W H` uses normalized page coordinates with the origin at the upper-left. Choose bounds from the inspected page, include the complete intended content and its original caption/label, and open the resulting crop before use. Do not crop a whole PDF page when only one figure is relevant. The command rejects out-of-range boxes, missing renders, unknown caption IDs and suspected in-text references.

Each crop records its source PDF hash, PDF page, caption ID and text, normalized and pixel boxes, image hash and review status in a sidecar JSON. `asset_manifest.json` binds all crops to the same source PDF. Repeating an identical crop replaces the same asset record rather than accumulating duplicates. These records preserve provenance; they do not certify that the selected bounds or scientific interpretation are correct.

## 4. Connect the asset to a slide

Reference the crop from `deck_spec.json` and write slide-level `supports` for the exact claim or number shown. Copy the source file and locator from the asset record, then inspect the actual figure and source sentence again.

```json
{
  "path": "paper/assets/figure-1.png",
  "box": {"x": 0.56, "y": 0.20, "w": 0.36, "h": 0.65},
  "alt_text": "Paper Figure 1: original architecture diagram, PDF page 3",
  "evidence": {
    "file": "actual-paper.pdf",
    "locator": "PDF p. 3, Figure 1, p0003-figure-01",
    "supports": "The encoder–decoder architecture described by this slide"
  }
}
```

The image path is resolved relative to the deck specification. Keep the slide evidence and image evidence consistent, but do not substitute a generic caption for the slide's scientific claim. A source crop must not be relabeled as a reconstructed result or editable chart.

## Failure and boundary handling

- **Encrypted or unreadable PDF:** report the actual command failure; request an accessible source or use the provided PDF/OCR tool when authorized. Do not claim extracted evidence.
- **Scanned PDF without a text layer:** intake returns partial status and an OCR warning. Run OCR, then verify page mapping and captions visually.
- **No candidate or duplicate labels:** use page text and rendered pages to locate the item manually; preserve the resulting uncertainty. A candidate list is not a gold-standard caption index.
- **Equations, plots and tables:** crops remain raster images. Editability applies to PPT text and layout; do not claim that source data or formulas became editable unless separately reconstructed from verified data.
- **Incomplete crop or wrong panel:** adjust the normalized box, recrop, and inspect both the asset and final rendered slide. Record unresolved omissions in `result.json`.
