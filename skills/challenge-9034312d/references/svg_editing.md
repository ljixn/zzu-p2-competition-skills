# Source-preserving SVG editing

Use `scripts/svg_editor.py` when the case provides an existing SVG and asks to change labels, text, colours or other supported presentation attributes while preserving the original drawing. It does **not** regenerate the diagram from guessed entities, and it is separate from `figure_engine.py` creation workflows.

## Commands and dependencies

```bash
python3 scripts/svg_editor.py inspect-svg --svg /app/work/source.svg > /app/work/svg_elements.json
python3 scripts/svg_editor.py edit-svg --svg /app/work/source.svg --edits /app/work/edits.json --out /app/output --name figure --dpi 300
```

All other case-specific tooling, output filenames and `output_contract` fields remain authoritative. Use the case-requested basename instead of `figure` when required. Work only on a copied source under `/app/work`; never overwrite the original in `/input`.

The editor requires Python 3 and the standard XML/JSON/CSV libraries. Real PDF/PNG rendering additionally requires CairoSVG and Pillow. CairoSVG 2.9.1 has been tested; if it is absent, install a compatible declared dependency in the available runtime or honestly return the edited source plus the unexported limitation. Do not invent a completed export.

## Inspect first

`inspect-svg` reports the original SHA-256 and actual IDs, SVG element types, current text and selected font/style attributes. Choose an ID from that result, not a guessed label or an ID transformed from another drawing. Every `element_id` must identify exactly one SVG element.

Editing a shared group changes only the attributes requested on that group; SVG inheritance then applies normally. To avoid unintended recolouring of descendants, select the specific path, shape or text element rather than a broad container when possible.

## Edit request

```json
{
  "schema_version": "source-preserving-svg-edit-request/v1",
  "case_id": "read-from-current-case.json",
  "edits": [
    {
      "element_id": "treatment_label",
      "operation": "set_text",
      "expected_text": "Exact current text",
      "value": "New source-supported text",
      "source": {"file": "actual/source-material.md", "locator": "section 2, sentence 3", "quote": "Optional short actual source excerpt"}
    },
    {
      "element_id": "treatment_box",
      "operation": "set_style",
      "attributes": {"fill": "#009E73", "stroke-width": "1.5"},
      "source": {"file": "case.json", "locator": "requested Condition B styling", "quote": "#009E73"}
    }
  ]
}
```

Every operation requires a real source file and locator. `case_id` and `source.quote` are optional. An empty source locator is not accepted.

### `set_text`

The target must be an SVG `text` element. `expected_text` is required and must match its current text; this avoids silently editing a different or stale layer. Replacement strings preserve the `text` element and its anchored position. Existing `tspan` attributes remain when the number of lines is unchanged; a different line count preserves the first span's presentation attributes and uses normal span spacing. Explicit newlines can be used for multi-line labels.

Longer or wrapped replacement text may require a separate layout decision. The editor does not claim that automatically preserved anchors prevent collision: inspect the PDF/PNG after every change.

### `set_style`

`attributes` is a non-empty object of presentation changes. Supported keys are:

- shape/line: `fill`, `stroke`, `stroke-width`, `stroke-dasharray`, `opacity`, `fill-opacity`, `stroke-opacity`;
- text: `font-family`, `font-size`, `font-weight`, plus the preceding fill and opacity attributes.

Only the requested style properties change. Other inline style declarations and shape geometry are retained. Requested changes are written as inline `style` properties so that they take precedence over presentation attributes and normal CSS class rules; the original attributes are retained rather than falsely treated as the renderer's computed style. The editor does not rewrite document-level CSS selectors. Inspect actual SVG/CSS ids and styles, then verify the PDF/PNG rendering. Opacity values must be in `[0,1]`; `stroke-width` is a positive number with optional `px`/`pt`; `font-size` includes its unit, for example `12px` or `10pt`. URLs, executable or structural geometry mutations are not accepted through this interface.

`expected_attributes` can optionally pin current values before editing. Use this when precise source state matters, for example `"expected_attributes": {"fill": "#D55E00"}`.

## Preservation and outputs

For each requested operation the editor records old/new text or attribute values and the actual source locator in `edit_map.csv`. Before writing, it verifies that every element outside the requested target subtrees retains the same XML type, attributes and text. It also rechecks the original SHA-256, so the provided source remains unchanged.

Successful rendering produces:

- `<name>.svg`: the edited, text-preserving source;
- `<name>.pdf` and `<name>.png`: actual rendered previews; the PNG is raster-scaled from the SVG's intrinsic physical size to the requested DPI and carries corresponding PNG DPI metadata, rather than merely recording a `--dpi` argument;
- `edit_map.csv`: exact operation-level source and change mapping;
- `edit_report.json`: original/edited hashes, export hashes, pixel dimensions, number of edits and the count of untouched elements verified.

The tool refuses to overwrite the input, change an unknown or non-unique ID, replace stale text, or use unsupported structural mutations. If CairoSVG is unavailable, an edited source plus an honest `edited_source_only` report is saved, but it is not represented as a successful PDF/PNG export.

## Visual and scientific review

XML preservation and export are technical checks, not scientific proof. Open the final PNG and PDF: inspect modified text and styles, fonts/glyphs, connector attachment, unchanged adjacent elements, overlaps, clipping and target export constraints. The Agent remains responsible for confirming each edit against the real source and specifying any requested name, number, unit, colour or method faithfully.

If actual fonts are unavailable or a PDF viewer renders incorrectly, identify that limitation rather than treating `edited_and_exported` as visual acceptance. Keep untouched original and preservation records alongside result files where the current output contract allows.

## Limits

This editor intentionally supports only label/text and presentation-style changes to existing SVGs. It does not add/delete/move entities, edit arbitrary path geometry, infer correct labels, OCR an image into genuine editable layers, or convert PDF/raster input into a structurally equivalent editable SVG. For those operations use another actually available source-editing workflow and independently verify both preserved and modified structures. Never substitute a guessed full redraw for a requested source-preserving edit merely to claim that the task is complete.

## Runnable synthetic example

`examples/synthetic_editable.svg` and `examples/synthetic_edits.json` contain explicitly synthetic labels and style requests, not a formal case answer:

```bash
python3 scripts/svg_editor.py inspect-svg --svg examples/synthetic_editable.svg
python3 scripts/svg_editor.py edit-svg --svg examples/synthetic_editable.svg --edits examples/synthetic_edits.json --out /app/work/synthetic_edit_output --name synthetic_edited --dpi 300
```

The example changes the two requested `Test` labels to `Condition B` and the two requested swatches to `#009E73`; the original connector and all other source elements remain in the SVG.
