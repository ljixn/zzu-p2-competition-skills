# Academic deck engine contract

`deck_engine.py` creates or edits an editable PPTX from a current-case JSON specification. `render_deck.py` performs a fresh LibreOffice → PDF → PNG render. The Agent must first read the actual paper, task instructions, audience, time, slide limit, template and starting deck; the specification is an intermediate representation, not a substitute for scientific or narrative judgement.

## Dependencies

- Python 3 and `python-pptx` for PPTX construction/editing and inspection;
- Pillow for source image dimensions and aspect-preserving placement;
- LibreOffice/soffice, Poppler `pdftoppm` and `pdfinfo` for rendering;
- `pdftotext` from Poppler is required only when a `source_excerpt` cites a PDF; `pdffonts` is optional for a PDF font inventory.

No network access is used during execution. This version was locally checked with `python-pptx==1.0.2` and Poppler 24.02.0; if the declared package is missing in an authoring environment, use `python3 -m pip install python-pptx==1.0.2` or the environment's approved package mechanism. If a required runtime dependency is missing, report it honestly; do not claim that a PPTX/PDF/PNG was generated.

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
        {"file": "paper.pdf", "locator": "p. 5, Fig. 3A", "supports": "The claim and numerical value shown on this slide", "source_excerpt": "Replace with the exact source sentence containing this slide's claim/value"}
      ],
      "images": [
        {"path": "actual-figure.png", "box": {"x": 0.52, "y": 0.25, "w": 0.38, "h": 0.55},
         "alt_text": "Paper Fig. 3A",
         "evidence": {"file": "paper.pdf", "locator": "p. 5, Fig. 3A", "supports": "Original figure, not a reconstructed result", "excerpt_unavailable_reason": "Raster figure; verify its identity and scientific meaning against the actual source and caption."}}
      ]
    }
  ]
}
```

Layout is a zero-based index across all masters or an exact unique layout name. Use `inspect` on the template first. `clear_template_slides: true` removes example slides while preserving masters, layouts and theme; set it to false only when those slides must remain. For an existing presentation that must be adapted, use `edit` mode instead of clearing it.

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

## Evidence, excerpts, notes and output

Every content slide requires evidence and speaker notes unless an explicit `evidence_optional`/`notes_optional` exception is justified. Evidence `supports` must identify the exact supported claim, value or image; a generic paper citation is not enough. `file` must resolve to an existing file relative to the specification directory, or be an absolute path under the actual case inputs. The normalizer stores its resolved path and SHA-256 in the evidence map; the PPTX footer retains the readable label supplied by the Agent rather than replacing it with a long workspace path. Keep page text concise and put transitions, qualifications and anticipated follow-up detail in notes.

For text-backed claims, add a verbatim `source_excerpt` to the relevant text or image evidence. PDF sources use one cached `pdftotext -layout SOURCE.pdf -` extraction per unique PDF per build; UTF-8 text files are read directly. Matching collapses ordinary whitespace and tolerates CJK layout whitespace, without dropping numbers, units or scientific symbols. A missing file, extraction failure, unavailable `pdftotext`, empty source text or unmatched supplied excerpt exits nonzero. The tool fails before claiming a valid deck rather than silently substituting unsupported text.

For raster figures, scans, formulas whose text extraction is unreliable, and non-text evidence, omit the excerpt and provide a specific `excerpt_unavailable_reason`. Inspect the original image/page and its caption manually. The two fields are strings and mutually exclusive. Old specifications without either field remain usable to provide a near-correct partial path, but each claim page without a matched excerpt or explicit reason is listed in `technical_report.json` warnings. This fallback preserves editability and honest limits; it does not mark scientific verification complete.

Excerpt matching checks literal occurrence anywhere in the normalized source file, not semantic support, causal validity or the correctness of the supplied page locator. The Agent must separately check each locator, quote's context and claim strength. For Q&A preparation, add source-backed backup slides within the case slide limit, or provide a separate allowed companion file if the contract permits.

The builder writes:

- `presentation.pptx` (reopened after saving);
- `deck_spec.normalized.json`, `deck_outline.md`;
- `evidence_map.csv` and `change_log.csv`; the map includes the resolved source path/display label, source hash, excerpt, match status and unavailable reason where applicable;
- `technical_report.json` with actual hashes, layouts, notes status, source/excerpt coverage and warnings. `evidence_review.claim_pages` distinguishes `matched_excerpt`, `unavailable_with_reason` and `uncovered`. The scope field states these checks do not certify science or visual quality.

The renderer writes `rendered/presentation.pdf`, `rendered/slide-1.png` … and `render_report.json`. `saved` and `rendered` are technical states only. Open every slide PNG and inspect it for text overflow, clipping, distorted images, template violations, missing glyphs and inconsistent alignment. Compare each claim, number, unit, figure number and note with the actual source, then record that review separately in `result.json`.
