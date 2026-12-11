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

## Delivery audit

After building and rendering, run the deterministic audit against the actual paper PDF:

```bash
python3 scripts/deck_engine.py audit \
  --deck /app/output/presentation.pptx \
  --paper /input/paper.pdf \
  --rendered /app/output/rendered \
  --out /app/output/deck_audit.json
```

The audit reopens the saved PPTX, extracts paper text with `pdftotext -layout`, and checks:

- every content slide has speaker notes and a `来源：` evidence footer (title-only slides are exempt);
- embedded pictures still have their source aspect ratio within 2%;
- rendered `presentation.pdf` page count and `slide-*.png` count equal the slide count, with no empty PNG;
- each number and `Figure/Fig./Table` label visible on a slide occurs in the extracted paper text (the provenance footer itself is excluded);
- text boxes intersecting picture boxes by at least 0.5% of slide area, and notes that repeat the visible slide text;
- a deck supplied with a paper PDF but containing no figure/table image.

Exit codes: `0` for `passed` or `needs_review`, `3` for hard contract/artifact errors, `2` for an unusable audit invocation. Hard errors require rebuilding. Findings are review leads, not proof of error: confirm each against the paper and rendered PNG, correct the spec and rebuild where needed, and record genuinely unavoidable items honestly. Omitting `--paper` disables numeric/label comparison; it never fabricates a source check. The audit does not modify slides and does not certify scientific or visual quality.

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

Edit mode always saves to a new `/app/output/presentation.pptx`; it does not overwrite `source_deck`. `slide_number` is 1-based. Replacements operate within individual text runs; if a target spans runs, use a case-specific `python-pptx` edit script and record the change rather than claiming success. Direct `title`, `claim` and `bullets` replace the corresponding title/body content. New images are fitted inside their boxes without changing aspect ratio.

## Evidence, notes and output

Every content slide requires evidence and speaker notes unless an explicit `evidence_optional`/`notes_optional` exception is justified. Evidence `supports` must identify the exact supported claim, value or image; a generic paper citation is not enough. Keep page text concise and put transitions, qualifications and anticipated follow-up detail in notes. For Q&A preparation, add source-backed backup slides within the case slide limit, or provide a separate allowed companion file if the contract permits.

The builder writes:

- `presentation.pptx` (reopened after saving);
- `deck_spec.normalized.json`, `deck_outline.md`;
- `evidence_map.csv` and `change_log.csv`;
- `technical_report.json` with actual hashes, layouts, notes status and warnings.

The renderer writes `rendered/presentation.pdf`, `rendered/slide-1.png` … and `render_report.json`. `saved` and `rendered` are technical states only. Open every slide PNG and inspect it for text overflow, clipping, distorted images, template violations, missing glyphs and inconsistent alignment. Compare each claim, number, unit, figure number and note with the actual source, then record that review separately in `result.json`.
