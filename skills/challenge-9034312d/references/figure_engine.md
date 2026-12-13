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

## Optional source-table binding for real data charts

When the case provides actual tabular data, `chart.table` can populate the existing bar/line/scatter specification directly from source records. This prevents manual transcription from silently changing values and gives every plotted point an exact data-record and column reference. The loader uses only Python's standard CSV and JSON libraries; it does not perform statistics, fitting, interpolation or data-type guessing.

```json
{
  "kind": "chart",
  "chart": {
    "type": "line",
    "x_label": "Time (h)",
    "y_label": "Response (RLU)",
    "table": {
      "path": "measurements.csv",
      "format": "csv",
      "x_column": "time_h",
      "x_kind": "numeric",
      "missing_values": ["", "NA"],
      "source": {"file": "paper.pdf", "locator": "page 6, Table 2"}
    },
    "series": [
      {
        "name": "Condition A",
        "y_column": "response_rlu",
        "yerr_column": "se_rlu",
        "filters": [{"column": "condition", "equals": "A"}],
        "source": {"file": "case.json", "locator": "requested Condition A mapping"}
      }
    ]
  }
}
```

### Source file and provenance

- `table.path` is required. Relative paths are resolved against the **directory of the specification file**, not the shell's unrelated working directory. Absolute input paths under `/input` or work copies under `/app/work` are also valid.
- `format` can be `csv`, `tsv` or `json`; it is inferred from `.csv`, `.tsv`, `.tab` or `.json` when omitted. CSV defaults to comma and accepts a one-character `delimiter`; TSV uses tab. JSON input is an array of flat record objects.
- Column names are matched exactly against actual source columns. Duplicate/empty headers, malformed records, unknown columns and filters selecting no records are errors rather than silently empty plots.
- `table.source` is the required original scientific-material anchor. When the data came directly from a supplied CSV/JSON file, it can reference that file and its table or version. When the Agent extracts a table from a PDF or workbook into a work CSV, `table.source` must instead retain the original file and exact page/table/sheet/range. The loader reads the actual tabular file; it does not claim to have verified the PDF or workbook automatically.

### Column mapping and filters

- `table.x_column` is required. Each series supplies `y_column` and optionally `yerr_column`. The series `name` defaults to its actual `y_column` if omitted; the series `source` defaults to `table.source` if omitted.
- `filters` is an optional array of exact column/value conditions. `equals` must be a string. All conditions must match the same source record. Use the actual source category value, for example `A`, rather than guessing from the display label `Condition A`.
- Source record order is preserved. The loader does not sort, interpolate, average, pivot or add missing categories. For grouped bars or categorical line/scatter series, all series must have the same source-derived $x$ values; mismatches are rejected instead of being silently aligned by index.
- In table mode do not also supply manual `chart.x` or series `x/y/yerr` arrays. The actual source columns are the sole value source. Per-series explicit `x` remains supported in the legacy non-table mode.

### Numeric versus categorical $x$

- `x_kind: numeric` parses finite numeric coordinates and requires a value for every selected point.
- `x_kind: category` preserves source category strings and requires a non-empty category. Use this for categorical codes even if they look numeric; leading zeros and source order are retained.
- The default is `category` for bar charts and `numeric` for line/scatter.
- In the legacy interface, a numeric `chart.x` on a line/scatter now supplies actual default $x$ coordinates to series without their own `x`. It no longer plots index positions $0,1,2,\ldots$ while relabelling those indices with nonuniform source numbers. Explicit `series.x` takes precedence. Category strings retain categorical positions. Bars and heatmaps are unchanged by this correction.

### Missing data and error values

By default, empty cells and JSON `null` are missing. Additional exact markers must be listed in `table.missing_values`, for example `["", "NA", "ND"]`. Missing $y$ or $yerr$ values remain gaps or blank bars; they are never converted to zero. Numeric $x$ is required, and error values must be finite and nonnegative or declared missing. Non-finite values, booleans used as measurements and undeclared nonnumeric $y$ cells are rejected with their column and data-record reference.

### Provenance and rebuilding outputs

The generated `figure_spec.normalized.json` contains the selected $x$, $y$, $yerr$ values, the source-table descriptor and per-point `point_sources`. Each point source identifies the actual tabular file and a source-derived `data_record` plus its exact $x$/$y$/error columns. Data records are one-based after parsing; a CSV header is not counted as a data record.

`technical_report.json.source_table` records the source file's actual SHA-256 at first materialization, format, total record count, each series' filters and selected record numbers, and any missing-cell markers. `element_map.csv` continues to carry the plotted values and exact point locators. These are traceability checks, not proof that the chosen columns or statistics are scientifically appropriate; the Agent must still verify the mapping and actual figure against the case.

`materialized: true` is generator-managed. A normalized specification embeds the selected values and can be built again without access to the original table path, preserving that data version. To use updated source data, rebuild from the original table-backed specification, not from the frozen normalized output. Source-table binding currently supports `bar`, `line` and `scatter`; the existing matrix representation remains available for heatmaps.

### Runnable synthetic table example

```bash
python3 scripts/figure_engine.py validate --spec examples/synthetic_table_spec.json
python3 scripts/figure_engine.py build --spec examples/synthetic_table_spec.json --out /app/work/table_example
python3 scripts/figure_engine.py build --spec /app/work/table_example/figure_spec.normalized.json --out /app/work/table_example_rebuilt
```

The second build uses the embedded selected values and does not require the example CSV to remain at its original path. The example file and its records are explicitly synthetic, not scientific data or a prepared formal-case answer.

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

For `line` and `scatter`, each series may carry numeric or categorical `x`. A numeric global `chart.x` supplies the actual default coordinates for series without their own `x`; categorical strings use index positions. Without either global or series-specific `x`, positions are indices. For `heatmap`, provide `matrix`, matching `x` columns and `y` rows, `cmap`, `cbar_label`, and a chart-level source or matching `cell_sources`. Do not calculate new statistics merely to fill the spec: values and error bars must be supplied by the case or computed by a separately documented, requested analysis.

## Outputs and interpretation

The builder writes:

- `figure.svg`: editable text (`svg.fonttype=none`) and named element IDs;
- `figure.pdf` and `figure.png` at the requested DPI;
- `figure_spec.normalized.json`: normalized, JSON-safe input used for rendering;
- `element_map.csv`: element/series/point to source mapping;
- `technical_report.json`: actual hashes, pixel dimensions, font selection and missing-value warnings.

`status: exported` means only that structural validation and exports completed. The Agent must still open the PNG/PDF, inspect labels, arrows, overlaps, units, legend and data mapping, and state semantic/visual review separately in `result.json`. If source-preserving editing is requested, copy the original first, edit the copy, retain the original, and record exact changes.
