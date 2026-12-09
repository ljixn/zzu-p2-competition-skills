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

Every non-decorative biological node requires `entity_type` (for example `gene`, `transcript`, `protein`, `complex`, `family`, `cell_type`, `metabolite` or another source-faithful category). `source_label` preserves the material's wording when `label` is normalized for display. Optional `species`, `identifier`, `state` and `aliases` must be copied from evidence, not guessed from capitalization or a familiar pathway. Aliases are recorded, not automatically merged.

The entity type also controls the actual figure. Defaults are italic rectangles for genes/transcripts, rounded boxes for proteins, hexagons for complexes, dashed diamonds for families, ellipses for small molecules/metabolites/ions, and rectangles for cell types. Explicit node-level `shape`, `font_style` (`normal`, `italic`, `oblique`) and `border_style` (`solid`, `dashed`, `dotted`) take precedence. Supported shapes are `rounded`, `rect`, `ellipse`, `diamond` and `hexagon`.

By default, the builder appends one `kind: entity` legend entry per recognized entity type, using the first corresponding node's actual shape, fill, stroke and border. To control wording, order or appearance, provide explicit entries such as `{"label": "Protein", "kind": "entity", "entity_type": "protein"}`. Set top-level `auto_entity_legend: false` when using a fully custom legend or when entity shapes are self-explanatory. Inspect crowded legends in the rendered PNG rather than hiding missing entity classes.

For a localized node, set `compartment` to a group ID and `placement` to `inside` or `boundary`. `inside` requires the full node bounds to lie within a rect/rounded group. `boundary` requires the node to intersect the group boundary and is suitable for a membrane-spanning receptor drawn across a thin membrane group. Leave `compartment` empty when localization is unresolved and report that uncertainty instead of inventing a region. These checks detect geometric contradictions only; the Agent must still decide whether the biological assignment itself is supported.

Coordinates are normalized to `[0,1]`, with `(0,0)` at the lower left. Shapes: `rounded`, `rect`, `ellipse`, `diamond`, `hexagon`. Edge kinds: `activation`, `inhibition`, `binding`, `modification`, `transport`, `recruitment`, `flow`, `dependency`. Activation/flow use solid arrows; inhibition uses a solid terminal T bar; binding has no arrowhead; modification uses a dashed arrow; transport uses a dash-dot arrow; recruitment uses a long-dash/dotted open arrow; dependency uses a dotted filled arrow. The legend repeats these endpoint and linestyle distinctions rather than showing every relation as a plain line. Every non-decorative relation kind used in the diagram must have a corresponding legend entry. Modification, transport and recruitment edges require a nonempty label. Use edge labels for the exact modification (for example phosphorylation site or ubiquitination), transport direction and biological context supported by the source. Use `rad` for a curved branch or feedback edge, and optional `label_dx`/`label_dy` to move an edge label away from nodes or crossings. Group labels are placed at the group's lower-left interior. Set useful unique IDs because they become SVG group/element IDs.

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
- `element_map.csv`: element/series/point to source mapping; biological diagrams also include entity type, source label, species, identifier, state, aliases, compartment and placement;
- `technical_report.json`: actual hashes, pixel dimensions, font selection and missing-value warnings.

`status: exported` means only that structural validation and exports completed. The Agent must still open the PNG/PDF, inspect labels, arrows, overlaps, units, legend and data mapping, and state semantic/visual review separately in `result.json`. If source-preserving editing is requested, copy the original first, edit the copy, retain the original, and record exact changes.
