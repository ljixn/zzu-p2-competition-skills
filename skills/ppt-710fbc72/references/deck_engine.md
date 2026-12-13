# Academic deck engine contract

`deck_engine.py` creates or edits an editable PPTX from a current-case JSON specification. `render_deck.py` performs a fresh LibreOffice → PDF → PNG render. The Agent must first read the actual paper, task instructions, audience, time, slide limit, template and starting deck; the specification is an intermediate representation, not a substitute for scientific or narrative judgement.

## Dependencies

- Python 3 and `python-pptx` for PPTX construction/editing and inspection;
- Pillow for source image dimensions and aspect-preserving placement;
- LibreOffice/soffice, Poppler `pdftoppm` and `pdfinfo` for rendering;
- `pdffonts` is optional for a PDF font inventory.

No network access is used. If a required runtime dependency is missing, report it honestly; do not claim that a PPTX/PDF/PNG was generated.

## Build from an actual template

```bash
python3 scripts/deck_engine.py build --spec /app/work/deck_spec.json --out /app/output
python3 scripts/render_deck.py --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
python3 scripts/deck_engine.py inspect --deck /app/output/presentation.pptx --out /app/output/deck_inspection.json
```

Minimal synthetic schema example:

```json
{
  "schema_version": "academic-deck-spec/v1",
  "case_id": "read-from-case.json",
  "mode": "build",
  "template": "actual-template.pptx",
  "clear_template_slides": true,
  "title": "Source-faithful presentation title",
  "audience": "Read from case",
  "duration_minutes": 10,
  "max_slides": 8,
  "slides": [
    {
      "layout": "Title Slide",
      "title": "Paper title, not an invented result",
      "claim": "",
      "evidence_optional": true,
      "notes_optional": true
    },
    {
      "layout": "Title and Content",
      "title": "One-page claim supported by the paper",
      "claim": "A concise conclusion at the strength of the evidence",
      "bullets": ["Necessary condition or result, with exact value/unit"],
      "notes": "Explain transition and emphasis; do not repeat the slide verbatim.",
      "evidence": [
        {"file": "paper.pdf", "locator": "p. 5, Fig. 3A", "supports": "The claim and numerical value shown on this slide"}
      ],
      "images": [
        {"path": "actual-figure.png", "box": {"x": 0.52, "y": 0.25, "w": 0.38, "h": 0.55},
         "alt_text": "Paper Fig. 3A",
         "evidence": {"file": "paper.pdf", "locator": "p. 5, Fig. 3A", "supports": "Original figure, not a reconstructed result"}}
      ]
    }
  ]
}
```

Layout is a zero-based index across all masters or an exact unique layout name. Use `inspect` on the template first. `clear_template_slides: true` removes example slides while preserving masters, layouts and theme; set it to false only when those slides must remain. For an existing presentation that must be adapted, use `edit` mode instead of clearing it.

## Native source-bound tables

Use `tables[]` on a slide for a compact result matrix that should remain editable. Transcribe cells from the actual source; use strings for numerical values so trailing zeros, inequalities and significant figures are not changed by JSON numeric conversion.

```json
{
  "box": {"x": 0.12, "y": 0.42, "w": 0.76, "h": 0.38},
  "caption": "Table 1. Source-faithful table title and units.",
  "columns": ["Method", "Accuracy (%)", "F1 (%)"],
  "column_widths": [0.34, 0.33, 0.33],
  "rows": [["Baseline", "91.20", "88.70"], ["Proposed", "93.40", "91.10"]],
  "font_size": 11,
  "evidence": {"file": "paper.pdf", "locator": "p. 6, Table 1", "supports": "The exact headers, values and units shown in this native table"}
}
```

The builder creates an actual PowerPoint table with theme table styling, bold header, banded rows and 9–14 pt cell text. `column_widths` are positive relative weights normalized to the table width. The caption stays above the table inside the original `box`; caption and table regions do not overlap. Tables are limited to 1–6 columns and 1–12 data rows. Ragged rows, empty cells, non-finite values, captions over 180 characters or boxes too small for readable rows fail with exit code 2. Split a larger source table across allowed slides rather than shrinking below 9 pt or silently dropping rows. Table cells are included in saved-deck inspection, `deck_outline.md` and `evidence_map.csv`; scientific transcription still requires source review. Slides without `tables[]` retain the original behavior.

## Source-preserving edit mode

```json
{
  "schema_version": "academic-deck-spec/v1",
  "case_id": "current-case",
  "mode": "edit",
  "source_deck": "starting-deck.pptx",
  "slides": [
    {
      "slide_number": 2,
      "title": "Corrected slide title",
      "replacements": [{"find": "old numeric value", "replace": "source-checked value"}],
      "notes": "New notes for the edited page",
      "evidence": [{"file": "paper.pdf", "locator": "p. 4, Table 1", "supports": "The corrected title and replacement value"}]
    }
  ]
}
```

Edit mode always saves to a new `/app/output/presentation.pptx`; it does not overwrite `source_deck`. `slide_number` is 1-based. Replacements operate within individual text runs; if a target spans runs, use a case-specific `python-pptx` edit script and record the change rather than claiming success. Direct `title`, `claim` and `bullets` replace the corresponding title/body content. New images are fitted inside their boxes without changing aspect ratio, and new `tables[]` create native editable tables without clearing existing slide objects.

## Evidence, notes and output

Every content slide requires evidence and speaker notes unless an explicit `evidence_optional`/`notes_optional` exception is justified. Evidence `supports` must identify the exact supported claim, value or image; a generic paper citation is not enough. Keep page text concise and put transitions, qualifications and anticipated follow-up detail in notes. For Q&A preparation, add source-backed backup slides within the case slide limit, or provide a separate allowed companion file if the contract permits.

The builder writes:

- `presentation.pptx` (reopened after saving);
- `deck_spec.normalized.json`, `deck_outline.md`;
- `evidence_map.csv` and `change_log.csv`;
- `technical_report.json` with actual hashes, layouts, notes status and warnings.

The renderer writes `rendered/presentation.pdf`, `rendered/slide-1.png` … and `render_report.json`. `saved` and `rendered` are technical states only. Open every slide PNG and inspect it for text overflow, clipping, distorted images, template violations, missing glyphs and inconsistent alignment. Compare each claim, number, unit, figure number and note with the actual source, then record that review separately in `result.json`.
