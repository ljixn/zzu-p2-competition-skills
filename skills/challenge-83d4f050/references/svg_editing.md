# Source-preserving SVG editing

Use this workflow when the case supplies an editable SVG and asks for a change. Do not rebuild the whole figure merely to change a label, position or supported attribute. If only a PDF/PNG is available, do not call a recreated figure a source-preserving SVG edit; state the limitation and follow the actual case contract.

## 1. Inspect the actual source

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/svg_editor.py" inspect \
  --svg /app/work/original.svg \
  --out /app/work/svg_inventory.json
```

The inventory lists stable element IDs, enclosed text, direct text/tspan segments and transforms. Read the original material and the case workorder before choosing an edit. IDs such as `node-label-A` and map IDs such as `A` are examples only; use the inventory and `text_segments` from the current file.

## 2. Write a source-bound edit file

```json
{
  "schema_version": "source-preserving-svg-edit/v1",
  "case_id": "read-from-case.json",
  "edits": [
    {
      "op": "set_text",
      "element_id": "node-label-A",
      "map_element_id": "A",
      "expected_old": "Entity A",
      "new_text": "Corrected entity label",
      "source": {
        "file": "actual_source.pdf",
        "locator": "page 3, Fig. 3, entity label",
        "quote": "Optional short verbatim evidence"
      }
    }
  ]
}
```

Every operation requires `source.file` and `source.locator`; the source may be the case workorder for a requested layout-only change. `map_element_id` is optional, but when `--element-map` is used it must identify exactly one row. A text edit then updates that row's label and all operations update its source columns.

Operations:

- `set_text`: target an ID containing exactly one `<text>` element. `expected_old` must equal the complete current text. For ordinary single-slot text, `new_text` is a non-empty string. Existing `<tspan>` elements and their IDs, coordinates and styles are never deleted. For a multi-slot label, a single string puts the complete replacement in the first slot and clears later text while retaining those spans; matching newlines may distribute lines across all slots. To preserve intentional multi-segment content, supply `new_text` as an array with exactly one string per inventoried text/tspan slot (empty strings are allowed, but not an entirely empty label). Inspect `text_segments` before choosing the array.
- `set_attr`: provide `attribute`, `expected_old` and string `new_value`. Use `expected_old: null` only when the attribute must be absent. Allowed attributes cover geometry (`x`, `y`, `d`, `points`, etc.), `transform`, paint/style and font properties. IDs and external-resource references cannot be changed.
- `translate`: provide numeric `dx`, `dy` and the current `transform` as `expected_old` (`null` if absent). The translation is prepended without discarding an existing transform. Move a node shape and its label consistently when they have separate IDs.

The stale-value checks are intentional: if another edit has already changed the target, stop and inspect the current SVG instead of silently applying an outdated workorder.

## 3. Edit a copy and render previews

```bash
python3 "$SKILL_ROOT/scripts/svg_editor.py" edit \
  --svg /app/work/original.svg \
  --edits /app/work/svg_edits.json \
  --element-map /app/work/original_element_map.csv \
  --out /app/output \
  --dpi 300
```

The output directory must be new or empty, and must differ from the source directory. This prevents old success artifacts from being mistaken for the current edit. For another revision, use another empty directory and carry forward only the intended source version.

Outputs:

- `source_original.svg`: byte-for-byte copy of the input;
- `figure.svg`: edited SVG with the same element IDs and element count;
- `figure.pdf` and `figure.png`: real CairoSVG exports;
- `change_log.csv`: one row per operation, including old/new values and source anchors;
- `element_map.csv`: updated copy when `--element-map` is supplied;
- `edit_report.json`: source/edited hashes, operation count, ID-preservation check, PNG dimensions and artifact hashes.

`edited_and_exported` is only a technical state. Open the final PNG/PDF and inspect unchanged content as well as the edited targets. Confirm that labels, arrow directions, compartments and legends still agree with the biological sources. If export fails, the report is `partial`; retain the SVG and ledger, diagnose the renderer, and do not report full completion.
