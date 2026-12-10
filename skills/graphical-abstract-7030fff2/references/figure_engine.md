# Scientific figure engine contract

`figure_engine.py` turns an Agent-authored, source-bound JSON specification into editable SVG, PDF and PNG files. It supports single-page graphical abstracts composed of scientific diagrams, actual data charts and source-bound scoped text, as well as standalone diagrams and charts. The Agent remains responsible for reading the actual case, extracting facts, choosing a faithful layout, and inspecting the rendered image.

## Commands

```bash
python3 scripts/figure_engine.py validate --spec /app/work/figure_spec.json
python3 scripts/figure_engine.py build --spec /app/work/figure_spec.json --out /app/output
python3 scripts/figure_engine.py render-svg --svg /app/work/edited.svg --out /app/output --dpi 300
```

Dependencies: Python 3, Matplotlib, NumPy and Pillow. `render-svg` additionally uses CairoSVG. No network access is used. If CairoSVG is unavailable, use the native builder or an actually available SVG renderer and record the limitation.

## Shared fields

```json
{
  "schema_version": "scientific-figure-spec/v1",
  "kind": "graphical_abstract",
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

## Single-page graphical abstract

Use `kind: graphical_abstract` to keep the research question, method route, core result and scoped conclusion in one editable figure. `panels` is an ordered array; `reading_order` lists every panel ID exactly once in the intended reading sequence. Each panel has:

```json
{
  "id": "result",
  "role": "result",
  "label": "C",
  "title": "Core result",
  "kind": "chart",
  "rect": [0.05, 0.12, 0.55, 0.34],
  "chart": {"type": "bar", "x": ["Control", "Treatment"], "series": []}
}
```

- `role`: `question`, `method`, `result`, `conclusion` or `other`. Multiple panels may share a role when the source requires it.
- `rect`: `[left, bottom, width, height]` in figure-normalized coordinates. Panel rectangles must not overlap. Reserve space for the overall title, panel headings, axis labels, legends and notes; inspect the actual export for collisions outside those rectangles.
- `kind: diagram`: provide `diagram` with the standalone `nodes`, `groups`, `edges` and optional `legend` fields below. Node coordinates remain local to that panel.
- `kind: chart`: provide `chart` with actual source values and the standalone chart fields below. The chart is rendered inside the single-page figure, not exported as a disconnected result.
- `kind: text`: provide source-faithful `text`, `font_size`, `wrap` and a required panel-level `source`. This is intended for a concise question or scope-preserving conclusion, not a paragraph copied indiscriminately from the paper.

Every panel diagram/chart retains its element-level source requirements. Composite SVG elements and source-row `element_id` values carry a unique panel scope; rows also include `panel_id`, `panel_role` and `reading_index`. Keep panel letters and titles navigational; scientific assertions belong in sourced nodes, data or scoped text rather than unsourced headings. The technical report records panel kinds, reading order and four-role coverage; these records describe the composition and do not replace semantic review. The complete `examples/synthetic_figure_spec.json` demonstrates all three panel kinds with explicitly synthetic values.

## Diagram fields

```json
{
  "groups": [
    {"id": "cell", "label": "Cytosol", "x": 0.5, "y": 0.45, "w": 0.7, "h": 0.55,
     "shape": "rect", "fill": "#F7F9FA", "source": {"file": "paper.pdf", "locator": "p. 3"}}
  ],
  "nodes": [
    {"id": "A", "label": "Entity A", "x": 0.25, "y": 0.5, "w": 0.18, "h": 0.1,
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

Coordinates are normalized to `[0,1]`, with `(0,0)` at the lower left. Shapes: `rounded`, `rect`, `ellipse`, `diamond`. Edge kinds: `activation`, `inhibition`, `binding`, `modification`, `transport`, `flow`, `dependency`. Activation/flow use arrows; inhibition uses a terminal T bar; binding has no arrowhead. Use `rad` for a curved branch or feedback edge, and optional `label_dx`/`label_dy` to move an edge label away from nodes or crossings. Group labels are placed at the group's lower-left interior. Set useful unique IDs because they become SVG group/element IDs.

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
- `element_map.csv`: element/series/point to source mapping, with panel identity and reading index for composite figures;
- `technical_report.json`: actual hashes, pixel dimensions, font selection and missing-value warnings; composite figures also record panel roles and reading order.

`status: exported` means only that structural validation and exports completed. The Agent must still open the PNG/PDF, inspect labels, arrows, overlaps, units, legend and data mapping, and state semantic/visual review separately in `result.json`. If source-preserving editing is requested, copy the original first, edit the copy, retain the original, and record exact changes.
