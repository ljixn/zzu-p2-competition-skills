# Scientific figure engine contract

`figure_engine.py` turns an Agent-authored, source-bound JSON specification into editable SVG, PDF and PNG files. It supports scientific diagrams and common data charts. The Agent remains responsible for reading the actual case, extracting facts, choosing a faithful layout, and inspecting the rendered image.

## Commands

```bash
python3 scripts/figure_engine.py validate --spec /app/work/figure_spec.json
python3 scripts/figure_engine.py build --spec /app/work/figure_spec.json --out /app/output
python3 scripts/figure_engine.py render-svg --svg /app/work/edited.svg --out /app/output --dpi 300
```

Dependencies: Python 3, Matplotlib, NumPy and Pillow. `render-svg` and the source-preserving editor additionally use CairoSVG. No network access is used. If CairoSVG is unavailable, use the native builder or an actually available SVG renderer and record the limitation. For editing an input SVG, use `scripts/svg_editor.py` and `references/svg_editing.md`; `render-svg` alone does not apply or verify requested content changes.

## Shared fields

```json
{
  "schema_version": "scientific-figure-spec/v1",
  "kind": "diagram",
  "case_id": "read-from-case.json",
  "title": "Source-faithful title",
  "canvas": {"width_in": 12, "height_in": 7, "dpi": 300, "background": "#FFFFFF"},
  "font": "auto",
  "notes": "Only source-supported conditions or explicit uncertainty"
}
```

Every scientific node, group, edge, series or heatmap requires a source anchor unless explicitly marked `decorative: true` for a non-semantic layout element:

```json
"source": {
  "file": "relative/or/actual/input/file.pdf",
  "locator": "page 4, Fig. 2A, column Treatment, rows 3–6",
  "quote": "Optional short source excerpt; do not invent it"
}
```

Use `point_sources` for point-level table cells when available; otherwise the series-level `locator` must identify the exact row/column range. A missing numeric value is JSON `null`; it is reported and retained as a gap, not silently converted to zero.

## Diagram fields

```json
{
  "groups": [
    {"id": "cell", "label": "Cytosol", "x": 0.5, "y": 0.45, "w": 0.7, "h": 0.55,
     "shape": "rect", "fill": "#F7F9FA", "source": {"file": "paper.pdf", "locator": "p. 3"}}
  ],
  "nodes": [
    {"id": "A", "label": "Entity A", "entity_type": "protein", "source_label": "Entity A",
     "compartment": "cell", "placement": "inside", "x": 0.25, "y": 0.5, "w": 0.18, "h": 0.1,
     "shape": "rounded", "fill": "#EAF2F8", "font_size": 10, "wrap": 18,
     "source": {"file": "paper.pdf", "locator": "p. 3, Results"}}
  ],
  "edges": [
    {"id": "A-B", "from": "A", "to": "B", "kind": "activation", "label": "context",
     "rad": 0, "source": {"file": "paper.pdf", "locator": "p. 3, sentence 2"}}
  ],
  "legend": [{"label": "Activation", "kind": "activation"}]
}
```

Every non-decorative node requires `entity_type`; decorative nodes default to `decorative`. `source_label` preserves the source's original naming and defaults to the display label. Optional `species`, `identifier`, `state` and string-array `aliases` retain only source-supported identity details. When a node belongs to a group, set `compartment` to that group's ID and use `placement: inside` or `boundary`; leave both empty when the source does not establish a location. Rectangular/rounded groups support geometric inside/boundary checks. These checks establish consistency between the specification and layout, not the scientific correctness of the claimed identity or location.

Coordinates are normalized to `[0,1]`, with `(0,0)` at the lower left. Shapes: `rounded`, `rect`, `ellipse`, `diamond`. Edge kinds: `activation`, `inhibition`, `binding`, `modification`, `transport`, `flow`, `dependency`. Activation/flow use arrows; inhibition uses a terminal T bar drawn above node patches so it stays visible where the edge meets the target; binding has no arrowhead. Every non-decorative relation kind actually drawn must have a matching legend entry; validation rejects a spec whose legend omits a used relation kind. Use `rad` for a curved branch or feedback edge, and optional `label_dx`/`label_dy` to move an edge label away from nodes or crossings. Group labels are placed at the group's lower-left interior. Set useful unique IDs because they become SVG group/element IDs.

## Chart fields

Bar example:

```json
{
  "kind": "chart",
  "chart": {
    "type": "bar",
    "x": ["Control", "Treatment"],
    "x_label": "Condition",
    "y_label": "Response (a.u.)",
    "series": [
      {"name": "Replicate mean reported by source", "y": [1.2, 2.4],
       "yerr": [0.1, 0.2],
       "source": {"file": "data.csv", "locator": "columns condition,response,SE; rows 2–3"}}
    ]
  }
}
```

For `line` and `scatter`, each series may carry numeric or categorical `x`; otherwise positions are indices. For `heatmap`, provide `matrix`, matching `x` columns and `y` rows, `cmap`, `cbar_label`, and a chart-level source or matching `cell_sources`. Do not calculate new statistics merely to fill the spec: values and error bars must be supplied by the case or computed by a separately documented, requested analysis.

## Outputs and interpretation

The builder writes:

- `figure.svg`: editable text (`svg.fonttype=none`) and named element IDs;
- `figure.pdf` and `figure.png` at the requested DPI;
- `figure_spec.normalized.json`: normalized, JSON-safe input used for rendering;
- `element_map.csv`: element/series/point to source mapping; diagram rows additionally carry entity identity, aliases, compartment and placement fields, while chart rows retain the original chart schema;
- `technical_report.json`: actual hashes, pixel dimensions, font selection and missing-value warnings.

`status: exported` means only that structural validation and exports completed. The Agent must still open the PNG/PDF, inspect labels, arrows, overlaps, units, legend and data mapping, and state semantic/visual review separately in `result.json`. If source-preserving editing is requested, use the dedicated editor on a copy, retain the original, record exact changes with source anchors, and verify that the requested changes—not merely the exports—are present.
