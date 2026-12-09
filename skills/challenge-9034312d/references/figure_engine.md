# Scientific figure engine contract

`figure_engine.py` turns an Agent-authored, source-bound JSON specification into editable SVG, PDF and PNG files. It supports scientific diagrams and common data charts. The Agent remains responsible for reading the actual case, extracting facts, choosing a faithful layout, and inspecting the rendered image.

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
    {"id": "A", "label": "Feed tank A", "role": "vessel", "step": "1",
     "x": 0.25, "y": 0.5, "w": 0.18, "h": 0.16,
     "shape": "rounded", "fill": "#EAF2F8", "font_size": 10, "wrap": 18,
     "ports": [{"id": "out", "side": "right", "offset": 0.5, "label": "feed"}],
     "source": {"file": "paper.pdf", "locator": "p. 3, apparatus description"}},
    {"id": "B", "label": "Reactor B", "role": "reactor", "x": 0.75, "y": 0.7, "w": 0.18, "h": 0.16,
     "ports": [{"id": "in", "side": "left", "offset": 0.5}],
     "source": {"file": "paper.pdf", "locator": "p. 3, apparatus description"}}
  ],
  "edges": [
    {"id": "A-B", "from": "A", "from_port": "out", "to": "B", "to_port": "in",
     "kind": "flow", "label": "feed", "via": [[0.4, 0.5], [0.4, 0.7]],
     "source": {"file": "paper.pdf", "locator": "p. 3, connection sentence"}}
  ],
  "legend": [{"label": "Activation", "kind": "activation"}]
}
```

Coordinates are normalized to `[0,1]`, with `(0,0)` at the lower left. Shapes: `rounded`, `rect`, `ellipse`, `diamond`. Edge kinds: `activation`, `inhibition`, `binding`, `modification`, `transport`, `flow`, `dependency`. Activation/flow use arrows; inhibition uses a terminal T bar; binding has no arrowhead. Use `rad` for a curved branch or feedback edge, and optional `label_dx`/`label_dy` to move an edge label away from nodes or crossings. Group labels are placed at the group's lower-left interior. Set useful unique IDs because they become SVG group/element IDs.

Apparatus and route semantics remain optional so legacy generic diagrams still build:

- `role`: source-supported `generic` (default), `stage`, `vessel`, `reactor`, `pump`, `valve`, `instrument`, `heat_exchanger`, `column`, `filter`, `input`, `output` or `waste`. Common aliases such as `tank`, `bioreactor`, `sensor`, `detector`, `controller`, `separator`, `source`, `sink` and `product` normalize to these roles. Use `generic` when the equipment type is unclear; the role must not add an unsupported scientific claim.
- `step`: exact source operation/stage identifier, for example `1`, `2a` or `S3`. It is rendered as an editable badge. Leave it empty when the source has no identifier; do not infer a new sequence.
- `ports`: an optional array of `{id, side, offset, label?}`. `side` is `left`, `right`, `top` or `bottom`; `offset` runs from 0 to 1 along that side. Give each port a node-local unique ID. Edges reference ports through `from_port` and `to_port`; unknown IDs fail validation. Ports inherit the owning node's source anchor and appear in `element_map.csv`.
- `via`: an optional array of normalized `[x,y]` waypoints for the *visual route of an existing edge*. Use it to separate recycle, split and bypass lines from the forward train or other units. Waypoints are layout information, not evidence for additional scientific relations. With `via`, the edge label is placed on the longest segment and can then be adjusted with `label_dx`/`label_dy`.

Port IDs, role labels and step badges have independent SVG IDs. Port markers identify actual endpoints; dense port labels may be omitted while retaining the machine-readable port mapping. Do not place ports or waypoints solely from a domain prior when the supplied material leaves the interface unstated.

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
- `element_map.csv`: element/series/point to source mapping;
- `technical_report.json`: actual hashes, pixel dimensions, font selection and missing-value warnings. Diagram reports also count role-bearing nodes, source-numbered steps, explicit ports and waypoint edges so the requested semantics can be checked against the normalized specification and actual preview.

`status: exported` means only that structural validation and exports completed. The Agent must still open the PNG/PDF, inspect labels, arrows, overlaps, units, legend and data mapping, and state semantic/visual review separately in `result.json`. If source-preserving editing is requested, copy the original first, edit the copy, retain the original, and record exact changes.
