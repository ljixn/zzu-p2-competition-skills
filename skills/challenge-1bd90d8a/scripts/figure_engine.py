#!/usr/bin/env python3
"""Build source-bound editable scientific diagrams and charts from JSON specs.

This tool validates structure and exports files. It does not certify scientific
correctness or replace visual review of the rendered figure.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
import textwrap
import warnings as warnings_module
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

os.environ.setdefault("SOURCE_DATE_EPOCH", "0")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Rectangle
import numpy as np

SCHEMA_VERSION = "scientific-figure-spec/v1"
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#F0E442", "#000000"]
EDGE_STYLES = {
    "activation": ("-", "-|>", "solid"),
    "inhibition": ("-", None, "solid"),
    "binding": ("-", None, "solid"),
    "modification": ("--", "-|>", "solid"),
    "transport": ("--", "-|>", "solid"),
    "flow": ("-", "-|>", "solid"),
    "dependency": (":", "-|>", "solid"),
}
SHAPES = {"rounded", "rect", "ellipse", "diamond"}
FONT_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK KR", "Noto Sans CJK HK",
    "Source Han Sans SC", "Microsoft YaHei", "SimHei",
    "WenQuanYi Zen Hei", "Arial", "DejaVu Sans", "Droid Sans Fallback",
]


class SpecError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SpecError(message)


def finite_number(value: Any, path: str) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool), f"{path}: expected number")
    result = float(value)
    require(math.isfinite(result), f"{path}: expected finite number")
    return result


def optional_number(value: Any, path: str) -> float:
    if value is None:
        return math.nan
    return finite_number(value, path)


def anchor(value: Any, path: str, required: bool = True) -> dict[str, str] | None:
    if value is None and not required:
        return None
    require(isinstance(value, dict), f"{path}: source anchor must be an object")
    file_value = str(value.get("file", "")).strip()
    locator = str(value.get("locator", "")).strip()
    quote = str(value.get("quote", "")).strip()
    require(bool(file_value), f"{path}.file: required")
    require(bool(locator), f"{path}.locator: required (page/section/figure/table/cell range)")
    result = {"file": file_value, "locator": locator}
    if quote:
        result["quote"] = quote
    for key in ("cell", "column", "sheet", "header_row", "raw_value", "normalized_value"):
        if key in value:
            result[key] = value[key]
    return result


def anchor_text(value: dict[str, str] | None) -> tuple[str, str, str]:
    if not value:
        return "", "", ""
    return value.get("file", ""), value.get("locator", ""), value.get("quote", "")


def choose_font(requested: str | None = None) -> tuple[str, list[str]]:
    installed = {f.name for f in font_manager.fontManager.ttflist}
    warnings: list[str] = []
    candidates = ([requested] if requested and requested != "auto" else []) + FONT_CANDIDATES
    for name in candidates:
        if name in installed:
            if "CJK" not in name and name not in ("Source Han Sans SC", "Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei", "Droid Sans Fallback"):
                warnings.append("Selected font may not cover all CJK glyphs; inspect rendered labels.")
            return name, warnings
    warnings.append("No preferred CJK font found; Matplotlib fallback may produce missing glyphs.")
    return "DejaVu Sans", warnings


def wrap_label(label: str, width: int | None) -> str:
    if not width or "\n" in label:
        return label
    return "\n".join(textwrap.wrap(label, width=width, break_long_words=False, break_on_hyphens=False))


def normalize_style(value: Any) -> dict[str, Any]:
    require(isinstance(value, dict), "style must be an object")
    defaults: dict[str, Any] = {
        "font_size": 10.0, "label_size": 11.0, "title_size": 14.0,
        "tick_size": 9.0, "legend_size": 9.0, "panel_label_size": 12.0,
        "line_width": 1.6, "marker_size": 4.5, "cap_size": 3.0,
        "grid": True, "legend_location": "best",
    }
    result = {key: value.get(key, default) for key, default in defaults.items()}
    for key in ("font_size", "label_size", "title_size", "tick_size", "legend_size", "panel_label_size"):
        result[key] = finite_number(result[key], f"style.{key}")
        require(5 <= result[key] <= 40, f"style.{key}: expected 5..40 points")
    for key in ("line_width", "marker_size", "cap_size"):
        result[key] = finite_number(result[key], f"style.{key}")
        require(0 < result[key] <= 100, f"style.{key}: expected a positive usable value")
    result["grid"] = result["grid"] is True
    result["legend_location"] = str(result["legend_location"])
    return result


def normalize_common(spec: dict[str, Any]) -> dict[str, Any]:
    require(isinstance(spec, dict), "spec must be a JSON object")
    require(spec.get("schema_version") == SCHEMA_VERSION, f"schema_version must be {SCHEMA_VERSION}")
    kind = spec.get("kind")
    require(kind in {"diagram", "chart"}, "kind must be diagram or chart")
    canvas = spec.get("canvas", {})
    require(isinstance(canvas, dict), "canvas must be an object")
    width = finite_number(canvas.get("width_in", 12), "canvas.width_in")
    height = finite_number(canvas.get("height_in", 7), "canvas.height_in")
    dpi = finite_number(canvas.get("dpi", 300), "canvas.dpi")
    require(2 <= width <= 30 and 2 <= height <= 30, "canvas dimensions must be between 2 and 30 inches")
    require(72 <= dpi <= 1200, "canvas.dpi must be between 72 and 1200")
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": kind,
        "title": str(spec.get("title", "")).strip(),
        "case_id": str(spec.get("case_id", "")).strip(),
        "canvas": {
            "width_in": width,
            "height_in": height,
            "dpi": int(dpi),
            "background": str(canvas.get("background", "#FFFFFF")),
            "transparent": canvas.get("transparent", False) is True,
        },
        "font": str(spec.get("font", "auto")),
        "style": normalize_style(spec.get("style", {})),
        "notes": str(spec.get("notes", "")).strip(),
        "source_manifest": spec.get("source_manifest", []),
        "binding_status": str(spec.get("binding_status", "literal_spec_not_table_bound")),
    }


def normalize_node(node: Any, index: int, kind: str = "node") -> dict[str, Any]:
    path = f"{kind}[{index}]"
    require(isinstance(node, dict), f"{path}: expected object")
    node_id = str(node.get("id", "")).strip()
    require(re.fullmatch(r"[A-Za-z0-9_.:-]+", node_id) is not None, f"{path}.id: invalid or empty")
    label = str(node.get("label", "")).strip()
    require(bool(label), f"{path}.label: required")
    decorative = node.get("decorative", False) is True
    result = {
        "id": node_id,
        "label": label,
        "x": finite_number(node.get("x"), f"{path}.x"),
        "y": finite_number(node.get("y"), f"{path}.y"),
        "w": finite_number(node.get("w", 0.16), f"{path}.w"),
        "h": finite_number(node.get("h", 0.09), f"{path}.h"),
        "shape": str(node.get("shape", "rounded" if kind == "nodes" else "rect")),
        "fill": str(node.get("fill", "#EAF2F8" if kind == "nodes" else "#F7F9FA")),
        "stroke": str(node.get("stroke", "#1F2933")),
        "font_size": finite_number(node.get("font_size", 10), f"{path}.font_size"),
        "wrap": int(node.get("wrap", 18)),
        "decorative": decorative,
        "source": anchor(node.get("source"), f"{path}.source", required=not decorative),
    }
    require(0 <= result["x"] <= 1 and 0 <= result["y"] <= 1, f"{path}: x/y must be normalized to [0,1]")
    require(0.01 <= result["w"] <= 1 and 0.01 <= result["h"] <= 1, f"{path}: invalid w/h")
    require(result["x"] - result["w"] / 2 >= 0 and result["x"] + result["w"] / 2 <= 1, f"{path}: node exceeds horizontal canvas")
    require(result["y"] - result["h"] / 2 >= 0 and result["y"] + result["h"] / 2 <= 1, f"{path}: node exceeds vertical canvas")
    require(result["shape"] in SHAPES, f"{path}.shape: unsupported {result['shape']}")
    require(5 <= result["font_size"] <= 40, f"{path}.font_size: expected 5..40")
    return result


def normalize_diagram(spec: dict[str, Any]) -> dict[str, Any]:
    result = normalize_common(spec)
    nodes = [normalize_node(n, i, "nodes") for i, n in enumerate(spec.get("nodes", []))]
    groups = [normalize_node(g, i, "groups") for i, g in enumerate(spec.get("groups", []))]
    require(nodes or groups, "diagram requires at least one node or group")
    ids = [n["id"] for n in nodes + groups]
    require(len(ids) == len(set(ids)), "node/group ids must be unique")
    node_ids = {n["id"] for n in nodes}
    edges: list[dict[str, Any]] = []
    for i, edge in enumerate(spec.get("edges", [])):
        path = f"edges[{i}]"
        require(isinstance(edge, dict), f"{path}: expected object")
        edge_id = str(edge.get("id", f"e{i+1}")).strip()
        require(re.fullmatch(r"[A-Za-z0-9_.:-]+", edge_id) is not None, f"{path}.id: invalid")
        src = str(edge.get("from", "")).strip()
        dst = str(edge.get("to", "")).strip()
        require(src in node_ids, f"{path}.from: unknown node {src}")
        require(dst in node_ids, f"{path}.to: unknown node {dst}")
        kind = str(edge.get("kind", "flow"))
        require(kind in EDGE_STYLES, f"{path}.kind: unsupported {kind}")
        edges.append({
            "id": edge_id,
            "from": src,
            "to": dst,
            "kind": kind,
            "label": str(edge.get("label", "")).strip(),
            "color": str(edge.get("color", "#1F2933")),
            "linewidth": finite_number(edge.get("linewidth", 1.6), f"{path}.linewidth"),
            "rad": finite_number(edge.get("rad", 0), f"{path}.rad"),
            "label_dx": finite_number(edge.get("label_dx", 0), f"{path}.label_dx"),
            "label_dy": finite_number(edge.get("label_dy", 0.018), f"{path}.label_dy"),
            "source": anchor(edge.get("source"), f"{path}.source", required=edge.get("decorative", False) is not True),
            "decorative": edge.get("decorative", False) is True,
        })
    edge_ids = [e["id"] for e in edges]
    require(len(edge_ids) == len(set(edge_ids)), "edge ids must be unique")
    legend = []
    for i, item in enumerate(spec.get("legend", [])):
        require(isinstance(item, dict), f"legend[{i}]: expected object")
        label = str(item.get("label", "")).strip()
        kind = str(item.get("kind", "")).strip()
        require(bool(label), f"legend[{i}].label: required")
        require(kind in EDGE_STYLES or kind == "node", f"legend[{i}].kind: unsupported")
        legend.append({"label": label, "kind": kind, "color": str(item.get("color", "#1F2933"))})
    result.update({"nodes": nodes, "groups": groups, "edges": edges, "legend": legend})
    return result


def _optional_anchors(values: Any, length: int, path: str) -> list[dict[str, Any]] | None:
    if values is None:
        return None
    require(isinstance(values, list) and len(values) == length, f"{path}: must match data length")
    return [anchor(value, f"{path}[{index}]") for index, value in enumerate(values)]


def _error_values(values: Any, length: int, path: str) -> dict[str, list[float]]:
    if isinstance(values, list):
        values = {"low": values, "high": values}
    require(isinstance(values, dict) and set(values) == {"low", "high"}, f"{path}: array or low/high object required")
    result = {}
    for part in ("low", "high"):
        require(isinstance(values[part], list) and len(values[part]) == length, f"{path}.{part}: must match y length")
        result[part] = [optional_number(value, f"{path}.{part}[{index}]") for index, value in enumerate(values[part])]
        require(all(math.isnan(value) or value >= 0 for value in result[part]), f"{path}.{part}: values must be nonnegative")
    return result


def normalize_series(series: Any, index: int, chart_type: str, x_count: int | None, series_count: int) -> dict[str, Any]:
    path = f"chart.series[{index}]"
    require(isinstance(series, dict), f"{path}: expected object")
    name = str(series.get("name", "")).strip()
    require(bool(name), f"{path}.name: required")
    base = {
        "name": name,
        "color": str(series.get("color", PALETTE[index % len(PALETTE)])),
        "marker": str(series.get("marker", "o")),
        "source": anchor(series.get("source"), f"{path}.source"),
        "error_meaning": str(series.get("error_meaning", "")).strip(),
        "linewidth": series.get("linewidth"),
        "marker_size": series.get("marker_size"),
    }
    if base["linewidth"] is not None:
        base["linewidth"] = finite_number(base["linewidth"], f"{path}.linewidth")
        require(base["linewidth"] > 0, f"{path}.linewidth: expected positive")
    if base["marker_size"] is not None:
        base["marker_size"] = finite_number(base["marker_size"], f"{path}.marker_size")
        require(base["marker_size"] > 0, f"{path}.marker_size: expected positive")
    if chart_type == "boxplot" and series.get("summary") is not None:
        require(x_count is None or x_count == series_count, f"{path}: boxplot chart.x must label each series")
        summary = series["summary"]
        required = {"min", "q1", "median", "q3", "max"}
        require(isinstance(summary, dict) and set(summary) == required, f"{path}.summary: exactly min/q1/median/q3/max required")
        normalized = {key: finite_number(summary[key], f"{path}.summary.{key}") for key in sorted(required)}
        require(normalized["min"] <= normalized["q1"] <= normalized["median"] <= normalized["q3"] <= normalized["max"], f"{path}.summary: inconsistent order")
        base.update({
            "summary": normalized,
            "summary_sources": {key: anchor(value, f"{path}.summary_sources.{key}") for key, value in series.get("summary_sources", {}).items()},
            "outliers": [finite_number(value, f"{path}.outliers") for value in series.get("outliers", [])],
            "outlier_sources": _optional_anchors(series.get("outlier_sources"), len(series.get("outliers", [])), f"{path}.outlier_sources"),
        })
        return base
    y_values = series.get("y")
    require(isinstance(y_values, list) and y_values, f"{path}.y: non-empty array required")
    y = [optional_number(value, f"{path}.y[{j}]") for j, value in enumerate(y_values)]
    x_values = series.get("x")
    if x_values is None:
        x = list(range(len(y)))
    else:
        require(isinstance(x_values, list) and len(x_values) == len(y), f"{path}.x: must match y length")
        x = [v if isinstance(v, str) else optional_number(v, f"{path}.x[{j}]") for j, v in enumerate(x_values)]
        require(all(value is not None and not (isinstance(value, float) and math.isnan(value)) for value in x), f"{path}.x: missing x values are not plottable")
    if chart_type == "boxplot":
        require(x_count is None or x_count == series_count, f"{path}: boxplot chart.x must label each series")
    elif x_count is not None:
        require(len(y) == x_count, f"{path}.y: length must match chart.x")
    yerr = None if series.get("yerr") is None else _error_values(series["yerr"], len(y), f"{path}.yerr")
    base.update({
        "x": x, "y": y, "yerr": yerr,
        "point_sources": _optional_anchors(series.get("point_sources"), len(y), f"{path}.point_sources"),
        "x_point_sources": _optional_anchors(series.get("x_point_sources"), len(y), f"{path}.x_point_sources"),
        "yerr_point_sources": _optional_anchors(series.get("yerr_point_sources"), len(y), f"{path}.yerr_point_sources"),
        "yerr_low_sources": _optional_anchors(series.get("yerr_low_sources"), len(y), f"{path}.yerr_low_sources"),
        "yerr_high_sources": _optional_anchors(series.get("yerr_high_sources"), len(y), f"{path}.yerr_high_sources"),
    })
    return base


def normalize_annotations(values: Any) -> list[dict[str, Any]]:
    if values is None:
        return []
    require(isinstance(values, list), "chart.annotations: array required")
    result = []
    identifiers = []
    for index, item in enumerate(values):
        require(isinstance(item, dict), f"chart.annotations[{index}]: object required")
        identifier = str(item.get("id", f"annotation-{index + 1}"))
        require(re.fullmatch(r"[A-Za-z0-9_.:-]+", identifier) is not None, f"chart.annotations[{index}].id: invalid")
        identifiers.append(identifier)
        coordinates = str(item.get("coordinates", "axes"))
        require(coordinates in {"axes", "data"}, f"chart.annotations[{index}].coordinates: axes or data required")
        x, y = finite_number(item.get("x"), "annotation.x"), finite_number(item.get("y"), "annotation.y")
        if coordinates == "axes":
            require(0 <= x <= 1 and 0 <= y <= 1, "Axes-fraction annotations must lie within [0,1]")
        text = str(item.get("text", "")).strip()
        require(bool(text), f"chart.annotations[{index}].text: required")
        font_size = finite_number(item.get("font_size", 9), "annotation.font_size")
        require(5 <= font_size <= 40, "annotation.font_size: expected 5..40")
        result.append({"id": identifier, "text": text, "coordinates": coordinates, "x": x, "y": y,
                       "font_size": font_size, "source": anchor(item.get("source"), f"chart.annotations[{index}].source")})
    require(len(identifiers) == len(set(identifiers)), "chart.annotations: IDs must be unique within each panel")
    return result


def normalize_chart_data(chart: Any) -> dict[str, Any]:
    require(isinstance(chart, dict), "chart object required")
    chart_type = str(chart.get("type", ""))
    require(chart_type in {"bar", "line", "scatter", "heatmap", "boxplot"}, "chart.type must be bar, line, scatter, heatmap or boxplot")
    normalized: dict[str, Any] = {
        "type": chart_type,
        "x_label": str(chart.get("x_label", "")).strip(),
        "y_label": str(chart.get("y_label", "")).strip(),
        "title": str(chart.get("title", "")).strip(),
        "show_legend": chart.get("show_legend", True) is True,
        "y_limits": chart.get("y_limits"),
        "source": anchor(chart.get("source"), "chart.source", required=chart_type == "heatmap"),
        "annotations": normalize_annotations(chart.get("annotations")),
    }
    if chart_type == "heatmap":
        matrix = chart.get("matrix")
        require(isinstance(matrix, list) and matrix and all(isinstance(row, list) for row in matrix), "chart.matrix: 2D array required")
        width = len(matrix[0])
        require(width > 0 and all(len(row) == width for row in matrix), "chart.matrix: rows must have equal nonzero length")
        normalized["matrix"] = [[optional_number(value, f"chart.matrix[{i}][{j}]") for j, value in enumerate(row)] for i, row in enumerate(matrix)]
        normalized["x"] = [str(value) for value in chart.get("x", [])]
        normalized["y"] = [str(value) for value in chart.get("y", [])]
        require(len(normalized["x"]) == width, "chart.x length must match matrix columns")
        require(len(normalized["y"]) == len(matrix), "chart.y length must match matrix rows")
        require(any(math.isfinite(value) for row in normalized["matrix"] for value in row), "chart.matrix: at least one finite cell required")
        normalized["cbar_label"] = str(chart.get("cbar_label", "")).strip()
        normalized["cmap"] = str(chart.get("cmap", "viridis"))
        require(normalized["cmap"] in matplotlib.colormaps, f"chart.cmap: unknown colormap {normalized['cmap']}")
        normalized["cell_sources"] = chart.get("cell_sources")
        if normalized["cell_sources"] is not None:
            require(isinstance(normalized["cell_sources"], list) and len(normalized["cell_sources"]) == len(matrix), "chart.cell_sources must match matrix rows")
            normalized["cell_sources"] = [[anchor(value, f"chart.cell_sources[{i}][{j}]") for j, value in enumerate(row)] for i, row in enumerate(normalized["cell_sources"])]
            require(all(len(row) == width for row in normalized["cell_sources"]), "chart.cell_sources columns must match matrix")
        return normalized
    x_labels = chart.get("x")
    if x_labels is not None:
        require(isinstance(x_labels, list) and x_labels, "chart.x: non-empty array required")
        normalized["x"] = [str(value) for value in x_labels]
        normalized["x_sources"] = _optional_anchors(chart.get("x_sources"), len(x_labels), "chart.x_sources")
    raw_series = chart.get("series", [])
    require(isinstance(raw_series, list), "chart.series: array required")
    series = [normalize_series(value, i, chart_type, len(x_labels) if x_labels is not None else None, len(raw_series)) for i, value in enumerate(raw_series)]
    require(series, "chart.series: at least one series required")
    if chart_type == "bar":
        require(x_labels is not None, "bar chart requires chart.x category labels")
    if normalized["y_limits"] is not None:
        require(isinstance(normalized["y_limits"], list) and len(normalized["y_limits"]) == 2, "chart.y_limits must contain two numbers")
        normalized["y_limits"] = [finite_number(value, "chart.y_limits") for value in normalized["y_limits"]]
        require(normalized["y_limits"][0] < normalized["y_limits"][1], "chart.y_limits: lower must be smaller than upper")
    normalized["series"] = series
    return normalized


def normalize_chart(spec: dict[str, Any]) -> dict[str, Any]:
    result = normalize_common(spec)
    if spec.get("panels") is not None:
        panels = spec["panels"]
        require(isinstance(panels, list) and panels, "panels: non-empty array required")
        layout = spec.get("layout", {})
        require(isinstance(layout, dict), "layout: object required")
        ncols = int(layout.get("ncols", math.ceil(math.sqrt(len(panels)))))
        nrows = int(layout.get("nrows", math.ceil(len(panels) / ncols)))
        require(1 <= ncols <= 8 and 1 <= nrows <= 8 and nrows * ncols >= len(panels), "layout: invalid nrows/ncols")
        normalized_panels = []
        locations = []
        for index, panel in enumerate(panels):
            require(isinstance(panel, dict), f"panels[{index}]: object required")
            row, col = int(panel.get("row", index // ncols)), int(panel.get("col", index % ncols))
            require(0 <= row < nrows and 0 <= col < ncols, f"panels[{index}]: row/col outside layout")
            panel_id = str(panel.get("id", f"p{index + 1}"))
            require(re.fullmatch(r"[A-Za-z0-9_.:-]+", panel_id) is not None, f"panels[{index}].id: invalid")
            locations.append((row, col))
            normalized_panels.append({"id": panel_id, "label": str(panel.get("label", "")), "row": row, "col": col, **normalize_chart_data(panel)})
        require(len(locations) == len(set(locations)), "layout: duplicate panel positions")
        result.update({"layout": {"nrows": nrows, "ncols": ncols, "sharex": layout.get("sharex", False) is True, "sharey": layout.get("sharey", False) is True}, "panels": normalized_panels})
    else:
        require(spec.get("chart") is not None, "chart object or panels array required")
        result["chart"] = normalize_chart_data(spec.get("chart"))
    return result


def normalize_spec(spec: dict[str, Any]) -> dict[str, Any]:
    return normalize_diagram(spec) if spec.get("kind") == "diagram" else normalize_chart(spec)


def json_safe(value: Any) -> Any:
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def setup_figure(spec: dict[str, Any]) -> tuple[Any, Any, str, list[str]]:
    family, warnings = choose_font(spec["font"])
    style = spec.get("style", normalize_style({}))
    plt.rcParams.update({
        "font.family": family,
        "font.size": style["font_size"],
        "axes.labelsize": style["label_size"],
        "axes.titlesize": style["title_size"],
        "xtick.labelsize": style["tick_size"],
        "ytick.labelsize": style["tick_size"],
        "legend.fontsize": style["legend_size"],
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.hashsalt": "scientific-figure-engine-v1",
    })
    canvas = spec["canvas"]
    fig, ax = plt.subplots(figsize=(canvas["width_in"], canvas["height_in"]), facecolor=canvas["background"])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_facecolor(canvas["background"])
    return fig, ax, family, warnings


def rectangle_boundary(node: dict[str, Any], toward: tuple[float, float], ellipse: bool = False, diamond: bool = False) -> tuple[float, float]:
    dx = toward[0] - node["x"]
    dy = toward[1] - node["y"]
    if dx == 0 and dy == 0:
        return node["x"], node["y"]
    hw, hh = node["w"] / 2, node["h"] / 2
    if diamond:
        scale = 1 / (abs(dx) / hw + abs(dy) / hh)
        return node["x"] + dx * scale, node["y"] + dy * scale
    if ellipse:
        scale = 1 / math.sqrt((dx / hw) ** 2 + (dy / hh) ** 2)
    else:
        candidates = []
        if dx:
            candidates.append(hw / abs(dx))
        if dy:
            candidates.append(hh / abs(dy))
        scale = min(candidates)
    return node["x"] + dx * scale, node["y"] + dy * scale


def draw_node(ax: Any, node: dict[str, Any], group: bool = False) -> None:
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    common = {"facecolor": node["fill"], "edgecolor": node["stroke"], "linewidth": 1.2 if not group else 1.0, "zorder": 1 if group else 4}
    if node["shape"] == "ellipse":
        patch = Ellipse((x, y), w, h, **common)
    elif node["shape"] == "diamond":
        from matplotlib.patches import Polygon
        patch = Polygon([(x, y+h/2), (x+w/2, y), (x, y-h/2), (x-w/2, y)], closed=True, **common)
    elif node["shape"] == "rounded":
        patch = FancyBboxPatch((x-w/2, y-h/2), w, h, boxstyle="round,pad=0.008,rounding_size=0.015", **common)
    else:
        patch = Rectangle((x-w/2, y-h/2), w, h, **common)
    patch.set_gid(("group-" if group else "node-") + node["id"])
    ax.add_patch(patch)
    if group:
        text = ax.text(x - w/2 + 0.015, y - h/2 + 0.015, wrap_label(node["label"], node["wrap"]), ha="left", va="bottom", fontsize=min(node["font_size"], 9), color="#4B5563", zorder=5)
    else:
        text = ax.text(x, y, wrap_label(node["label"], node["wrap"]), ha="center", va="center", fontsize=node["font_size"], color="#17202A", zorder=5)
    text.set_gid(("group-label-" if group else "node-label-") + node["id"])


def draw_diagram(spec: dict[str, Any]) -> tuple[Any, list[dict[str, Any]], str, list[str]]:
    fig, ax, family, warnings = setup_figure(spec)
    ax.axis("off")
    for group in spec["groups"]:
        draw_node(ax, group, group=True)
    node_by_id = {n["id"]: n for n in spec["nodes"]}
    for edge in spec["edges"]:
        source = node_by_id[edge["from"]]
        target = node_by_id[edge["to"]]
        start = rectangle_boundary(source, (target["x"], target["y"]), source["shape"] == "ellipse", source["shape"] == "diamond")
        end = rectangle_boundary(target, (source["x"], source["y"]), target["shape"] == "ellipse", target["shape"] == "diamond")
        linestyle, arrowstyle, _ = EDGE_STYLES[edge["kind"]]
        if source["id"] == target["id"]:
            start = (source["x"] + source["w"] * 0.3, source["y"] + source["h"] * 0.5)
            end = (source["x"] - source["w"] * 0.3, source["y"] + source["h"] * 0.5)
        if edge["kind"] in {"inhibition", "binding"}:
            arrow = FancyArrowPatch(start, end, arrowstyle="-", linestyle=linestyle, linewidth=edge["linewidth"], color=edge["color"], connectionstyle=f"arc3,rad={edge['rad']}", zorder=2)
        else:
            arrow = FancyArrowPatch(start, end, arrowstyle=arrowstyle, mutation_scale=14, linestyle=linestyle, linewidth=edge["linewidth"], color=edge["color"], connectionstyle=f"arc3,rad={edge['rad']}", zorder=2)
        arrow.set_gid("edge-" + edge["id"])
        ax.add_patch(arrow)
        if edge["kind"] == "inhibition":
            dx, dy = end[0] - start[0], end[1] - start[1]
            length = math.hypot(dx, dy) or 1
            px, py = -dy / length * 0.009, dx / length * 0.009
            bar = Line2D([end[0]-px, end[0]+px], [end[1]-py, end[1]+py], color=edge["color"], linewidth=edge["linewidth"] + 0.4, zorder=3)
            bar.set_gid("edge-inhibition-bar-" + edge["id"])
            ax.add_line(bar)
        if edge["label"]:
            label = ax.text((start[0]+end[0])/2 + edge["label_dx"], (start[1]+end[1])/2 + edge["label_dy"], edge["label"], ha="center", va="bottom", fontsize=8.5, color=edge["color"], zorder=6, bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 0.5})
            label.set_gid("edge-label-" + edge["id"])
    for node in spec["nodes"]:
        draw_node(ax, node)
    if spec["title"]:
        title = ax.text(0.5, 0.99, spec["title"], ha="center", va="top", fontsize=16, fontweight="bold", color="#111827")
        title.set_gid("figure-title")
    if spec["legend"]:
        handles = []
        for item in spec["legend"]:
            if item["kind"] == "node":
                handle = Rectangle((0, 0), 1, 1, facecolor=item["color"], edgecolor="#1F2933", label=item["label"])
            else:
                linestyle, _, _ = EDGE_STYLES[item["kind"]]
                handle = Line2D([0], [0], color=item["color"], linestyle=linestyle, linewidth=1.8, label=item["label"])
            handles.append(handle)
        legend = ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.015), ncol=min(4, len(handles)), frameon=False, fontsize=8.5)
        legend.set_gid("figure-legend")
    if spec["notes"]:
        note = ax.text(0.01, 0.01, spec["notes"], ha="left", va="bottom", fontsize=7.5, color="#4B5563")
        note.set_gid("figure-notes")
    rows = []
    for group in spec["groups"]:
        file_value, locator, quote = anchor_text(group["source"])
        rows.append({"element_id": group["id"], "element_type": "group", "label": group["label"], "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    for node in spec["nodes"]:
        file_value, locator, quote = anchor_text(node["source"])
        rows.append({"element_id": node["id"], "element_type": "node", "label": node["label"], "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    for edge in spec["edges"]:
        file_value, locator, quote = anchor_text(edge["source"])
        rows.append({"element_id": edge["id"], "element_type": edge["kind"], "label": edge["label"] or f"{edge['from']}→{edge['to']}", "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    return fig, rows, family, warnings


def _map_row(element_id: str, element_type: str, label: str, source: dict[str, Any] | None,
             series: str, data_index: Any, x_value: Any, plotted: Any, *, panel_id: str = "main",
             svg_id: str | None = None, raw_value: Any = ..., role: str = "value",
             error_meaning: str = "", svg_geometry_status: str = "pending") -> dict[str, Any]:
    file_value, locator, quote = anchor_text(source)
    source = source or {}
    return {
        "element_id": element_id, "element_type": element_type, "label": label,
        "source_file": file_value, "source_locator": locator, "source_quote": quote,
        "source_sheet": source.get("sheet", ""), "source_cell": source.get("cell", ""),
        "source_column": source.get("column", ""), "series": series, "data_index": data_index,
        "panel_id": panel_id, "svg_element_id": element_id if svg_id is None else svg_id,
        "x": x_value, "y": "" if plotted is None or (isinstance(plotted, float) and math.isnan(plotted)) else plotted,
        "raw_value": source.get("raw_value", plotted) if raw_value is ... else raw_value,
        "plotted_value": "" if plotted is None or (isinstance(plotted, float) and math.isnan(plotted)) else plotted,
        "role": role, "error_meaning": error_meaning, "svg_geometry_status": svg_geometry_status,
    }


def _draw_errorbars(ax: Any, x_value: float, y_value: float, low: float, high: float,
                    color: str, cap_size: float, linewidth: float, gid: str) -> Any | None:
    if not all(math.isfinite(value) for value in (x_value, y_value, low, high)):
        return None
    line = Line2D([x_value, x_value], [y_value - low, y_value + high], color=color, linewidth=linewidth, zorder=3)
    line.set_gid(gid)
    ax.add_line(line)
    container = ax.errorbar([x_value], [y_value], yerr=np.asarray([[low], [high]]), fmt="none", ecolor=color, elinewidth=linewidth, capsize=cap_size, capthick=linewidth, zorder=3)
    for collection in container.lines[2]:
        collection.remove()
    for suffix, cap in zip(("lower-cap", "upper-cap"), container.lines[1]):
        cap.set_gid(f"{gid}-{suffix}")
    return line


def _draw_chart_panel(fig: Any, ax: Any, chart: dict[str, Any], panel_id: str,
                      style: dict[str, Any], title: str, warnings: list[str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    chart_type, prefix = chart["type"], f"panel-{panel_id}"
    rows: list[dict[str, Any]] = []
    geometry: dict[str, Any] = {}
    if chart_type == "heatmap":
        matrix = np.asarray(chart["matrix"], dtype=float)
        finite = matrix[np.isfinite(matrix)]
        if np.isnan(matrix).any():
            warnings.append(f"Panel {panel_id}: {int(np.isnan(matrix).sum())} missing heatmap cell(s) retained as blank cells.")
        minimum, maximum = float(finite.min()), float(finite.max())
        norm = matplotlib.colors.Normalize(vmin=minimum - 0.5 if minimum == maximum else minimum, vmax=maximum + 0.5 if minimum == maximum else maximum)
        cmap = matplotlib.colormaps[chart["cmap"]]
        for i, row in enumerate(matrix):
            for j, value in enumerate(row):
                element_id = f"{prefix}-series-0-point-{i}-{j}"
                source = chart["cell_sources"][i][j] if chart.get("cell_sources") else chart["source"]
                if math.isnan(value):
                    rows.append(_map_row(element_id, "heatmap_cell", f"{chart['y'][i]} / {chart['x'][j]}", source, "matrix", f"{i},{j}", chart["x"][j], None, panel_id=panel_id, svg_id="", svg_geometry_status="not_rendered_missing"))
                    continue
                patch = Rectangle((j - 0.5, i - 0.5), 1, 1, facecolor=cmap(norm(value)), edgecolor="none")
                patch.set_gid(element_id)
                ax.add_patch(patch)
                geometry[element_id] = {"type": "rect", "artist": patch}
                rows.append(_map_row(element_id, "heatmap_cell", f"{chart['y'][i]} / {chart['x'][j]}", source, "matrix", f"{i},{j}", chart["x"][j], value, panel_id=panel_id))
        ax.set_xlim(-0.5, len(chart["x"]) - 0.5)
        ax.set_ylim(len(chart["y"]) - 0.5, -0.5)
        ax.set_aspect("auto")
        scalar = matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap)
        cbar = fig.colorbar(scalar, ax=ax, fraction=0.035, pad=0.03)
        cbar.set_label(chart["cbar_label"])
        ax.set_xticks(range(len(chart["x"])), chart["x"])
        ax.set_yticks(range(len(chart["y"])), chart["y"])
    else:
        series_list = chart["series"]
        categories = chart.get("x", [])
        x_positions = np.arange(len(categories))
        if chart_type == "boxplot":
            positions = np.arange(len(series_list))
            tick_labels = categories if categories else [series["name"] for series in series_list]
            ax.set_xticks(positions, tick_labels)
            width = 0.65
        else:
            width = 0.8 / max(1, len(series_list))
        for i, series in enumerate(series_list):
            color = series["color"]
            linewidth = series["linewidth"] or style["line_width"]
            marker_size = series["marker_size"] or style["marker_size"]
            if chart_type == "boxplot":
                position = float(positions[i])
                box_id = f"{prefix}-series-{i}-box"
                if series.get("summary") is not None:
                    summary = series["summary"]
                    artists = ax.bxp([{
                        "label": series["name"], "med": summary["median"], "q1": summary["q1"], "q3": summary["q3"],
                        "whislo": summary["min"], "whishi": summary["max"], "fliers": series.get("outliers", []),
                    }], positions=[position], widths=[width], patch_artist=True, showfliers=True,
                        boxprops={"facecolor": color, "alpha": 0.35, "edgecolor": color},
                        medianprops={"color": color, "linewidth": linewidth}, whiskerprops={"color": color}, capprops={"color": color})
                    for statistic, value in summary.items():
                        source = series.get("summary_sources", {}).get(statistic, series["source"])
                        suffix = {"min": "whisker-low", "max": "whisker-high", "median": "median", "q1": "box", "q3": "box"}[statistic]
                        rows.append(_map_row(f"{prefix}-series-{i}-{suffix}", "boxplot_summary", series["name"], source, series["name"], statistic, position, value, raw_value=value, panel_id=panel_id, role=statistic, svg_geometry_status="aggregate_summary"))
                    for j, value in enumerate(series.get("outliers", [])):
                        outlier_sources = series.get("outlier_sources")
                        source = outlier_sources[j] if outlier_sources else series["source"]
                        rows.append(_map_row(f"{prefix}-series-{i}-outlier-{j}", "boxplot_outlier", series["name"], source, series["name"], j, position, value, panel_id=panel_id, svg_id=f"{prefix}-series-{i}-fliers", role="outlier", svg_geometry_status="aggregate_outlier"))
                else:
                    values = np.asarray(series["y"], dtype=float)
                    if np.isnan(values).any():
                        warnings.append(f"Series '{series['name']}': {int(np.isnan(values).sum())} missing observation(s) omitted from boxplot quartiles; retained in mapping.")
                    finite_values = values[np.isfinite(values)]
                    require(finite_values.size > 0, f"boxplot series '{series['name']}': no finite observations")
                    artists = ax.boxplot([finite_values], positions=[position], widths=[width], patch_artist=True,
                        boxprops={"facecolor": color, "alpha": 0.35, "edgecolor": color},
                        medianprops={"color": color, "linewidth": linewidth}, whiskerprops={"color": color}, capprops={"color": color})
                    warnings.append(f"Series '{series['name']}': boxplot statistics computed by Matplotlib from the explicitly supplied raw observations.")
                    for j, value in enumerate(series["y"]):
                        source = series["point_sources"][j] if series.get("point_sources") else series["source"]
                        rows.append(_map_row(f"{prefix}-series-{i}-point-{j}", "boxplot_observation", series["name"], source, series["name"], j, position, value, panel_id=panel_id, svg_id=box_id, role="raw_observation", svg_geometry_status="not_rendered_missing" if math.isnan(value) else "aggregate_box"))
                for suffix, artist in (("box", artists["boxes"][0]), ("median", artists["medians"][0]), ("whisker-low", artists["whiskers"][0]), ("whisker-high", artists["whiskers"][1]), ("fliers", artists["fliers"][0])):
                    artist.set_gid(box_id if suffix == "box" else f"{prefix}-series-{i}-{suffix}")
                geometry[box_id] = {"type": "rect", "artist": artists["boxes"][0]}
                rows.append(_map_row(box_id, "boxplot_box", series["name"], series["source"], series["name"], "q1-q3", position, None, raw_value="", panel_id=panel_id, role="q1_q3_geometry"))
                continue
            y = np.asarray(series["y"], dtype=float)
            if np.isnan(y).any():
                warnings.append(f"Series '{series['name']}': {int(np.isnan(y).sum())} missing y value(s) retained as gaps or blanks.")
            if chart_type == "bar":
                positions = x_positions - 0.4 + width / 2 + i * width
                artists = ax.bar(positions, y, width=width * 0.92, label=series["name"], color=color, alpha=0.9)
                xs: list[Any] = list(positions)
                x_display: list[Any] = categories
            else:
                raw_x = series["x"]
                numeric_x = all(isinstance(value, (int, float)) for value in raw_x)
                xs = raw_x if numeric_x else list(range(len(y)))
                x_display = series["x"]
                scatter_label_added = False
                if chart_type == "line":
                    line = Line2D(xs, y, color=color, linewidth=linewidth, linestyle="-", label=series["name"])
                    line.set_gid(f"{prefix}-series-{i}-line")
                    ax.add_line(line)
            for j, value in enumerate(series["y"]):
                element_id = f"{prefix}-series-{i}-point-{j}"
                source = series["point_sources"][j] if series.get("point_sources") else series["source"]
                if math.isnan(value):
                    rows.append(_map_row(element_id, chart_type, series["name"], source, series["name"], j, x_display[j] if j < len(x_display) else "", None, panel_id=panel_id, svg_id="", svg_geometry_status="not_rendered_missing"))
                    continue
                if chart_type == "bar":
                    artist = artists[j]
                else:
                    artist = ax.scatter([xs[j]], [value], s=marker_size ** 2, marker=series["marker"], color=color, edgecolors="none", zorder=4, label=series["name"] if chart_type == "scatter" and not scatter_label_added else "_nolegend_")
                    scatter_label_added = True
                artist.set_gid(element_id)
                geometry[element_id] = {"type": "rect" if chart_type == "bar" else "point", "artist": artist}
                rows.append(_map_row(element_id, chart_type, series["name"], source, series["name"], j, x_display[j] if j < len(x_display) else "", value, panel_id=panel_id))
                if series.get("x_point_sources"):
                    x_source = series["x_point_sources"][j]
                    rows.append(_map_row(f"{element_id}-x", "x_coordinate", series["name"], x_source, series["name"], j, x_display[j], xs[j], raw_value=x_source.get("raw_value"), panel_id=panel_id, svg_id=element_id, role="x_coordinate"))
                if series["yerr"] is not None:
                    low = float(series["yerr"]["low"][j])
                    high = float(series["yerr"]["high"][j])
                    error_id = f"{element_id}-error"
                    error_artist = _draw_errorbars(ax, float(xs[j]), value, low, high, color, style["cap_size"], linewidth, error_id)
                    if error_artist is not None:
                        geometry[error_id] = {"type": "line", "artist": error_artist}
                    for part, magnitude, endpoint in (("low", low, value - low), ("high", high, value + high)):
                        key = "yerr_point_sources" if series.get("yerr_point_sources") is not None else f"yerr_{part}_sources"
                        error_source = series.get(key)[j] if series.get(key) is not None else series["source"]
                        rows.append(_map_row(f"{error_id}-{part}", "y_error_magnitude", series["name"], error_source, series["name"], j, x_display[j] if j < len(x_display) else "", endpoint, raw_value=error_source.get("raw_value", magnitude), panel_id=panel_id, svg_id=error_id, role=f"error_{part}_endpoint", error_meaning=series["error_meaning"], svg_geometry_status="pending" if error_artist is not None else "not_rendered_missing"))
        if categories and chart_type == "bar":
            ax.set_xticks(x_positions, categories)
        elif chart_type in {"line", "scatter"} and series_list and not all(isinstance(value, (int, float)) for value in series_list[0]["x"]):
            if any(series["x"] != series_list[0]["x"] for series in series_list[1:]):
                warnings.append("Categorical line/scatter series have unequal x labels; tick labels follow the first series and require review.")
            ax.set_xticks(range(len(series_list[0]["x"])), [str(value) for value in series_list[0]["x"]])
        if chart["show_legend"] and chart_type != "boxplot":
            handles, labels = ax.get_legend_handles_labels()
            if handles:
                ax.legend(handles=handles, labels=labels, frameon=False, fontsize=style["legend_size"], loc=style["legend_location"])
        if chart["y_limits"]:
            ax.set_ylim(chart["y_limits"])
        if style["grid"]:
            ax.grid(axis="y", color="#D1D5DB", linewidth=0.6, alpha=0.65)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    for annotation in chart.get("annotations", []):
        transform = ax.transAxes if annotation["coordinates"] == "axes" else ax.transData
        text = ax.text(annotation["x"], annotation["y"], annotation["text"], transform=transform, fontsize=annotation["font_size"], ha="left", va="bottom", zorder=6)
        text.set_gid(f"{prefix}-annotation-{annotation['id']}")
        rows.append(_map_row(f"{prefix}-annotation-{annotation['id']}", "source_bound_annotation", annotation["text"], annotation["source"], "annotation", annotation["id"], annotation["x"], None, raw_value=annotation["text"], panel_id=panel_id, role="annotation", svg_geometry_status="text_review_required"))
    tick_values = chart["x"] if chart_type == "heatmap" else chart.get("x", [])
    if tick_values and max(map(len, map(str, tick_values)), default=0) > 8:
        for label in ax.get_xticklabels():
            label.set_rotation(35)
            label.set_ha("right")
    ax.set_xlabel(chart["x_label"])
    ax.set_ylabel(chart["y_label"])
    ax.set_title(chart["title"] or title, fontweight="bold", pad=12)
    return rows, geometry


def _expected_svg_geometry(fig: Any, geometry: dict[str, Any]) -> dict[str, Any]:
    """Measure rendered artists after final layout in SVG point coordinates."""
    renderer = fig.canvas.get_renderer()
    scale = 72.0 / fig.dpi
    height = fig.get_size_inches()[1] * 72.0
    expected = {}
    for element_id, record in geometry.items():
        artist = record["artist"]
        if record["type"] == "rect":
            bounds = artist.get_window_extent(renderer=renderer)
            expected[element_id] = {"type": "rect", "min_x": bounds.x0 * scale, "max_x": bounds.x1 * scale,
                                    "min_y": height - bounds.y1 * scale, "max_y": height - bounds.y0 * scale}
        elif record["type"] == "point":
            display = artist.get_offset_transform().transform(artist.get_offsets()[0])
            expected[element_id] = {"type": "point", "x": display[0] * scale, "y": height - display[1] * scale}
        else:
            display = artist.get_transform().transform(artist.get_xydata())
            expected[element_id] = {"type": "line", "min_x": float(display[:, 0].min()) * scale, "max_x": float(display[:, 0].max()) * scale,
                                    "min_y": float(height - display[:, 1].max() * scale), "max_y": float(height - display[:, 1].min() * scale)}
    return expected


def _bezier_segment_geometry(control: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Return endpoints and exact derivative extrema for quadratic/cubic curves."""
    require(len(control) in {3, 4}, "Only quadratic and cubic Bezier segments are supported")
    parameters = {0.0, 1.0}
    for dimension in (0, 1):
        values = [point[dimension] for point in control]
        if len(values) == 3:
            p0, p1, p2 = values
            derivative_a, derivative_b = 2 * (p0 - 2 * p1 + p2), 2 * (p1 - p0)
            if abs(derivative_a) > 1e-15:
                parameters.add(-derivative_b / derivative_a)
        else:
            p0, p1, p2, p3 = values
            a, b, c = -p0 + 3 * p1 - 3 * p2 + p3, 3 * p0 - 6 * p1 + 3 * p2, -3 * p0 + 3 * p1
            if abs(a) > 1e-15:
                discriminant = 4 * b * b - 12 * a * c
                if discriminant >= 0:
                    root = math.sqrt(discriminant)
                    parameters.update({(-2 * b + root) / (6 * a), (-2 * b - root) / (6 * a)})
            elif abs(b) > 1e-15:
                parameters.add(-c / (2 * b))
    result = []
    for t in sorted(t for t in parameters if 0 <= t <= 1):
        if len(control) == 3:
            u = 1 - t
            result.append((u * u * control[0][0] + 2 * u * t * control[1][0] + t * t * control[2][0],
                           u * u * control[0][1] + 2 * u * t * control[1][1] + t * t * control[2][1]))
        else:
            u = 1 - t
            result.append((u ** 3 * control[0][0] + 3 * u * u * t * control[1][0] + 3 * u * t * t * control[2][0] + t ** 3 * control[3][0],
                           u ** 3 * control[0][1] + 3 * u * u * t * control[1][1] + 3 * u * t * t * control[2][1] + t ** 3 * control[3][1]))
    return result


def _svg_path_coordinates(d_value: str) -> list[tuple[float, float]]:
    """Read absolute M/L/C/Q/H/V paths with analytic Bezier extrema."""
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d_value)
    lengths = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4, "Z": 0}
    coordinates: list[tuple[float, float]] = []
    index, command, current_x, current_y = 0, None, 0.0, 0.0
    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
            if command in {"Z", "z"}:
                continue
        if command is None or command.upper() not in lengths:
            raise ValueError(f"Unsupported SVG path command: {command}")
        if command.islower():
            raise ValueError("Relative SVG path commands require explicit resolution")
        arity = lengths[command.upper()]
        while index < len(tokens) and not tokens[index].isalpha():
            if index + arity > len(tokens):
                raise ValueError("Incomplete SVG path command")
            values = [float(value) for value in tokens[index:index + arity]]
            index += arity
            operation = "L" if command == "M" and coordinates else command
            if operation in {"M", "L"}:
                pairs = [(values[0], values[1])]
            elif operation in {"C", "Q"}:
                control = [(current_x, current_y)] + list(zip(values[::2], values[1::2]))
                pairs = _bezier_segment_geometry(control)
            elif operation == "H":
                pairs = [(values[0], current_y)]
            else:
                pairs = [(current_x, values[0])]
            coordinates.extend(pairs)
            current_x, current_y = pairs[-1]
            if operation == "M":
                command = "L"
    return coordinates


def _svg_measurements(svg_path: Path, expected: dict[str, Any], tolerance_pt: float = 0.01) -> dict[str, Any]:
    """Re-open exported SVG and compare path/use geometry with rendered data geometry."""
    import xml.etree.ElementTree as ET
    root = ET.parse(svg_path).getroot()
    parent_map = {child: parent for parent in root.iter() for child in parent}
    nodes: dict[str, list[Any]] = {}
    for element in root.iter():
        if element.get("id") in expected:
            nodes.setdefault(element.get("id"), []).append(element)
    checks = {}
    for element_id, target in expected.items():
        matched = nodes.get(element_id, [])
        if len(matched) != 1:
            checks[element_id] = {"status": "failed", "error": f"expected one SVG ID, found {len(matched)}"}
            continue
        group = matched[0]
        uses = [element for element in group.iter() if element.tag.endswith("use")]
        paths = [element for element in group.iter() if element.tag.endswith("path") and element.get("d")]
        actual: dict[str, Any] = {}
        geometry_elements = uses if target["type"] == "point" and len(uses) == 1 else paths
        has_unresolved_transform = False
        for element in geometry_elements:
            current = element
            while current is not None:
                if current.get("transform"):
                    has_unresolved_transform = True
                current = parent_map.get(current)
        if has_unresolved_transform:
            checks[element_id] = {"status": "failed", "error": "Coordinate transforms require explicit evaluation; not assumed to be identity"}
            continue
        if target["type"] == "point" and len(uses) == 1:
            actual = {"x": float(uses[0].get("x", "0")), "y": float(uses[0].get("y", "0"))}
        else:
            coordinates = []
            try:
                for path in paths:
                    coordinates.extend(_svg_path_coordinates(path.get("d", "").replace(",", " ")))
            except ValueError as exc:
                checks[element_id] = {"status": "failed", "error": str(exc)}
                continue
            if not coordinates:
                checks[element_id] = {"status": "failed", "error": "no direct SVG path coordinates found"}
                continue
            xs, ys = zip(*coordinates)
            actual = {"min_x": min(xs), "max_x": max(xs), "min_y": min(ys), "max_y": max(ys)}
            if target["type"] == "point" and xs and ys:
                actual = {"x": (min(xs) + max(xs)) / 2, "y": (min(ys) + max(ys)) / 2}
        differences = {key: abs(actual[key] - target[key]) for key in actual}
        checks[element_id] = {"status": "passed" if differences and max(differences.values()) <= tolerance_pt else "failed",
                              "actual_svg_pt": actual, "expected_svg_pt": {key: target[key] for key in actual},
                              "absolute_error_pt": differences, "tolerance_pt": tolerance_pt}
    failed = [element_id for element_id, check in checks.items() if check["status"] != "passed"]
    return {"status": "passed" if checks and not failed else "failed", "checked_elements": len(checks), "failed_elements": failed, "checks": checks}


def _layout_overflow_text(fig: Any) -> list[dict[str, Any]]:
    """Report text whose actual post-layout bounding box escapes the canvas."""
    frame = fig.bbox
    issues = []
    for text in fig.findobj(match=matplotlib.text.Text):
        if not text.get_visible() or not text.get_text().strip():
            continue
        bounds = text.get_window_extent(fig.canvas.get_renderer())
        overflow = {"left": max(0.0, frame.x0 - bounds.x0), "right": max(0.0, bounds.x1 - frame.x1),
                    "bottom": max(0.0, frame.y0 - bounds.y0), "top": max(0.0, bounds.y1 - frame.y1)}
        if max(overflow.values()) > 0.5:
            issues.append({"text": text.get_text(), "svg_id": text.get_gid(), "overflow_pixels": overflow})
    return issues


def draw_chart(spec: dict[str, Any]) -> tuple[Any, list[dict[str, Any]], str, list[str], dict[str, Any], list[dict[str, Any]]]:
    style = spec["style"]
    if spec.get("panels"):
        layout = spec["layout"]
        fig, axes = plt.subplots(layout["nrows"], layout["ncols"], figsize=(spec["canvas"]["width_in"], spec["canvas"]["height_in"]),
                                 facecolor=spec["canvas"]["background"], sharex=layout["sharex"], sharey=layout["sharey"], squeeze=False)
        family, warnings = choose_font(spec["font"])
        plt.rcParams.update({"font.family": family, "axes.unicode_minus": False, "svg.fonttype": "none", "pdf.fonttype": 42, "ps.fonttype": 42, "svg.hashsalt": "scientific-figure-engine-v1", "font.size": style["font_size"], "axes.labelsize": style["label_size"], "axes.titlesize": style["title_size"], "xtick.labelsize": style["tick_size"], "ytick.labelsize": style["tick_size"], "legend.fontsize": style["legend_size"]})
        rows, geometry = [], {}
        for panel in spec["panels"]:
            ax = axes[panel["row"]][panel["col"]]
            panel_rows, panel_geometry = _draw_chart_panel(fig, ax, panel, panel["id"], style, "", warnings)
            rows.extend(panel_rows)
            geometry.update(panel_geometry)
            if panel["label"]:
                label = ax.text(0.0, 1.02, panel["label"], transform=ax.transAxes, ha="left", va="bottom", fontsize=style["panel_label_size"], fontweight="bold")
                label.set_gid(f"panel-label-{panel['id']}")
        occupied = {(panel["row"], panel["col"]) for panel in spec["panels"]}
        for row in range(layout["nrows"]):
            for col in range(layout["ncols"]):
                if (row, col) not in occupied:
                    axes[row][col].axis("off")
        if spec["title"]:
            fig.suptitle(spec["title"], fontsize=style["title_size"], fontweight="bold")
    else:
        fig, ax, family, warnings = setup_figure(spec)
        ax.set_xlim(auto=True)
        ax.set_ylim(auto=True)
        rows, geometry = _draw_chart_panel(fig, ax, spec["chart"], "main", style, spec["title"], warnings)
    fig.tight_layout()
    fig.canvas.draw()
    layout_issues = _layout_overflow_text(fig)
    expected = _expected_svg_geometry(fig, geometry)
    return fig, rows, family, warnings, expected, layout_issues


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "element_id", "element_type", "label", "source_file", "source_locator", "source_quote",
        "source_sheet", "source_cell", "source_column", "series", "data_index", "panel_id",
        "svg_element_id", "x", "y", "raw_value", "plotted_value", "role", "error_meaning", "svg_geometry_status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _verify_cell_sources(value: Any, base_dir: Path, counter: list[int], content_cache: dict[tuple[str, str | None, int], str] | None = None) -> None:
    if content_cache is None:
        content_cache = {}
    if isinstance(value, dict):
        if value.get("cell"):
            try:
                from table_source import verify_anchor
                verify_anchor(value, base_dir, content_cache)
            except (ValueError, OSError) as exc:
                raise SpecError(f"Cell source verification failed: {exc}") from exc
            counter[0] += 1
        for child in value.values():
            _verify_cell_sources(child, base_dir, counter, content_cache)
    elif isinstance(value, list):
        for child in value:
            _verify_cell_sources(child, base_dir, counter, content_cache)


def _plotted_pair_matches(actual: Any, cell_anchor: dict[str, Any] | None, path: str, *, numeric: bool, counter: list[int]) -> None:
    if not cell_anchor or not cell_anchor.get("cell"):
        return
    from table_source import numeric as source_number
    expected = cell_anchor.get("normalized_value", cell_anchor.get("raw_value"))
    path_value = cell_anchor["file"] + ":" + cell_anchor["cell"]
    if numeric:
        expected = source_number(expected, path_value)
        is_missing = actual is None or (isinstance(actual, float) and math.isnan(actual))
        if is_missing:
            require(expected is None, f"{path}: source cell {path_value} has a value but the plotted value is missing")
        else:
            require(expected is not None and actual == float(expected), f"{path}: plotted value {actual!r} differs from source cell {path_value} value {expected!r}")
    else:
        is_missing = actual is None or (isinstance(actual, float) and math.isnan(actual))
        require((expected is None and is_missing) or (expected is not None and str(actual).strip() == str(expected).strip()),
                f"{path}: categorical plotted value {actual!r} differs from source cell {path_value} value {expected!r}")
    counter[0] += 1


def _verify_plotted_value_links(spec: dict[str, Any], counter: list[int]) -> None:
    charts = spec.get("panels", []) if spec.get("panels") else [spec["chart"]] if spec.get("chart") else []
    for panel_index, chart in enumerate(charts):
        prefix = f"panels[{panel_index}]" if spec.get("panels") else "chart"
        if chart["type"] == "heatmap":
            for i, row in enumerate(chart["matrix"]):
                for j, actual in enumerate(row):
                    cell_anchor = chart["cell_sources"][i][j] if chart.get("cell_sources") else None
                    _plotted_pair_matches(actual, cell_anchor, f"{prefix}.matrix[{i}][{j}]", numeric=True, counter=counter)
        if chart.get("x_sources"):
            for index, actual in enumerate(chart.get("x", [])):
                _plotted_pair_matches(actual, chart["x_sources"][index], f"{prefix}.x[{index}]", numeric=False, counter=counter)
        for i, series in enumerate(chart.get("series", [])):
            if series.get("summary") is not None:
                for statistic, actual in series["summary"].items():
                    _plotted_pair_matches(actual, series.get("summary_sources", {}).get(statistic), f"{prefix}.series[{i}].summary.{statistic}", numeric=True, counter=counter)
            for j, actual in enumerate(series.get("outliers", [])):
                outlier_sources = series.get("outlier_sources")
                _plotted_pair_matches(actual, outlier_sources[j] if outlier_sources else None, f"{prefix}.series[{i}].outliers[{j}]", numeric=True, counter=counter)
            for j, actual in enumerate(series.get("y", [])):
                sources = series.get("point_sources")
                _plotted_pair_matches(actual, sources[j] if sources else None, f"{prefix}.series[{i}].y[{j}]", numeric=True, counter=counter)
                x_sources = series.get("x_point_sources")
                if x_sources:
                    numeric_x = not isinstance(series["x"][j], str)
                    _plotted_pair_matches(series["x"][j], x_sources[j], f"{prefix}.series[{i}].x[{j}]", numeric=numeric_x, counter=counter)
                if series.get("yerr") is not None:
                    for part in ("low", "high"):
                        key = "yerr_point_sources" if series.get("yerr_point_sources") is not None else f"yerr_{part}_sources"
                        error_sources = series.get(key)
                        _plotted_pair_matches(series["yerr"][part][j], error_sources[j] if error_sources else None,
                                              f"{prefix}.series[{i}].yerr.{part}[{j}]", numeric=True, counter=counter)


def _has_table_binding(spec: dict[str, Any]) -> bool:
    chart_values = spec.get("panels", []) if isinstance(spec.get("panels"), list) else [spec.get("chart", {})]
    return any(isinstance(chart, dict) and "data_source" in chart for chart in chart_values)


def _apply_style_profile(spec: dict[str, Any], profile_path: Path | None) -> dict[str, Any]:
    if profile_path is None:
        return spec
    with profile_path.open(encoding="utf-8") as handle:
        profile = json.load(handle)
    require(isinstance(profile, dict), "Style profile must be an object")
    result = dict(spec)
    for section in ("canvas", "style"):
        if profile.get(section) is not None:
            require(isinstance(profile[section], dict), f"style profile {section}: object required")
            merged = dict(profile[section])
            merged.update(spec.get(section, {}))
            result[section] = merged
    if profile.get("font") and not spec.get("font"):
        result["font"] = profile["font"]
    return result


def build(spec_path: Path, out_dir: Path, style_path: Path | None = None) -> dict[str, Any]:
    with spec_path.open(encoding="utf-8") as handle:
        raw = _apply_style_profile(json.load(handle), style_path)
    if raw.get("kind", "chart") == "chart" and raw.get("binding_status") != "bound_from_cells" and _has_table_binding(raw):
        from table_source import bind_spec
        raw = bind_spec(raw, spec_path.parent.resolve())
    spec = normalize_spec(raw)
    out_dir.mkdir(parents=True, exist_ok=True)
    cell_counter = [0]
    _verify_cell_sources(spec, spec_path.parent.resolve(), cell_counter)
    value_link_counter = [0]
    if spec["kind"] == "chart":
        _verify_plotted_value_links(spec, value_link_counter)
    for manifest in spec.get("source_manifest", []):
        source_path = Path(manifest["file"])
        require(source_path.is_file(), f"Bound source is absent: {source_path}")
        require(source_path.is_absolute(), f"Bound source path must be resolved: {source_path}")
        require(sha256(source_path) == manifest.get("sha256"), f"Bound source hash changed: {source_path}")
    normalized_path = out_dir / "figure_spec.normalized.json"
    normalized_path.write_text(json.dumps(json_safe(spec), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with warnings_module.catch_warnings(record=True) as caught:
        warnings_module.simplefilter("always", UserWarning)
        if spec["kind"] == "diagram":
            fig, rows, family, warnings = draw_diagram(spec)
            expected_geometry, layout_issues = {}, []
        else:
            fig, rows, family, warnings, expected_geometry, layout_issues = draw_chart(spec)
        svg_path = out_dir / "figure.svg"
        pdf_path = out_dir / "figure.pdf"
        png_path = out_dir / "figure.png"
        transparent = spec["canvas"]["transparent"]
        fig.savefig(svg_path, format="svg", facecolor=spec["canvas"]["background"], transparent=transparent, metadata={"Date": None})
        fig.savefig(pdf_path, format="pdf", facecolor=spec["canvas"]["background"], transparent=transparent, metadata={"Creator": "scientific-figure-engine", "Producer": "Matplotlib", "CreationDate": datetime(2000, 1, 1, tzinfo=timezone.utc)})
        fig.savefig(png_path, format="png", dpi=spec["canvas"]["dpi"], facecolor=spec["canvas"]["background"], transparent=transparent, metadata={"Software": "scientific-figure-engine"})
        plt.close(fig)
    glyph_warnings = sorted({str(item.message) for item in caught if "Glyph" in str(item.message) and "missing from font" in str(item.message)})
    if glyph_warnings:
        warnings.append(f"Renderer reported {len(glyph_warnings)} missing-glyph warning(s); rendered labels may be unreadable: " + " | ".join(glyph_warnings[:3]))
    geometry_report = _svg_measurements(svg_path, expected_geometry) if expected_geometry else {"status": "not_applicable", "checked_elements": 0, "failed_elements": [], "checks": {}}
    for row in rows:
        svg_id = row.get("svg_element_id", "")
        if row.get("svg_geometry_status") == "pending":
            if svg_id in geometry_report["checks"]:
                row["svg_geometry_status"] = geometry_report["checks"][svg_id]["status"]
            elif svg_id:
                row["svg_geometry_status"] = "aggregate_or_shared_glyph"
    required_mapping = [row for row in rows if row.get("role") != "x_coordinate"]
    unmapped = [row["element_id"] for row in required_mapping if not row["source_file"] or not row["source_locator"]]
    unaddressed = [row["element_id"] for row in required_mapping if row["plotted_value"] != "" and not row["svg_element_id"]]
    validation = {
        "schema_version": "source-value-chart-validation/v1",
        "status": "pending",
        "case_id": spec["case_id"],
        "source_cells_rechecked": cell_counter[0],
        "source_plotted_value_pairs_checked": value_link_counter[0],
        "source_manifests_hash_checked": len(spec.get("source_manifest", [])),
        "mapped_semantic_rows": len(required_mapping) - len(unmapped),
        "required_semantic_rows": len(required_mapping),
        "source_mapping_coverage": (len(required_mapping) - len(unmapped)) / len(required_mapping) if required_mapping else 0,
        "unmapped_elements": unmapped,
        "plotted_elements_without_svg_id": unaddressed,
        "geometry_status": geometry_report["status"],
        "geometry_checked_elements": geometry_report["checked_elements"],
        "geometry_failed_elements": geometry_report["failed_elements"],
        "geometry_checks": geometry_report["checks"],
        "missing_glyph_warnings": glyph_warnings,
        "text_layout_overflow": layout_issues,
        "scope": "Source-cell consistency, mapping coverage and direct SVG geometry; scientific judgement and visual review remain separate.",
    }
    if layout_issues:
        warnings.append(f"Detected {len(layout_issues)} text object(s) extending beyond the canvas; inspect and adjust layout before delivery.")
    validation["status"] = "passed" if not unmapped and not unaddressed and not glyph_warnings and geometry_report["status"] in {"passed", "not_applicable"} else "failed"
    map_path = out_dir / "element_map.csv"
    write_rows(map_path, rows)
    validation_path = out_dir / "validation_report.json"
    validation_path.write_text(json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    from PIL import Image
    with Image.open(png_path) as image:
        pixel_size = list(image.size)
        png_mode = image.mode
    outputs = [svg_path, pdf_path, png_path, normalized_path, map_path, validation_path]
    report = {
        "schema_version": "scientific-figure-technical-report/v1",
        "status": "exported" if validation["status"] == "passed" else "validation_failed",
        "kind": spec["kind"],
        "case_id": spec["case_id"],
        "font_family": family,
        "png_pixels": pixel_size,
        "png_color_mode": png_mode,
        "requested_dpi": spec["canvas"]["dpi"],
        "element_count": len(rows),
        "warnings": sorted(set(warnings)),
        "source_cells_rechecked": cell_counter[0],
        "validation_status": validation["status"],
        "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in outputs},
        "technical_scope": "Source-bound structure and direct SVG geometry checks; scientific semantics and rendered visual quality require separate agent review.",
    }
    report_path = out_dir / "technical_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    require(validation["status"] == "passed", f"Source or SVG validation failed; inspect {validation_path}")
    return report


def render_svg(svg_path: Path, out_dir: Path, dpi: int) -> dict[str, Any]:
    import xml.etree.ElementTree as ET
    require(svg_path.is_file(), f"SVG not found: {svg_path}")
    root = ET.parse(svg_path).getroot()
    require(root.tag.endswith("svg"), "input is not an SVG document")
    text_count = sum(1 for el in root.iter() if el.tag.endswith("text"))
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import cairosvg
    except ImportError as exc:
        raise SpecError("render-svg requires cairosvg in the runtime; use the native Matplotlib builder or install the declared dependency") from exc
    pdf_path = out_dir / "figure.pdf"
    png_path = out_dir / "figure.png"
    cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
    cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), dpi=dpi)
    from PIL import Image
    with Image.open(png_path) as image:
        pixels = list(image.size)
    report = {
        "schema_version": "scientific-figure-technical-report/v1",
        "status": "exported",
        "source_svg": svg_path.name,
        "editable_text_elements": text_count,
        "png_pixels": pixels,
        "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in [pdf_path, png_path]},
        "technical_scope": "SVG XML and export checks only; scientific semantics and rendered visual quality require separate agent review.",
    }
    (out_dir / "technical_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--spec", type=Path, required=True)
    build_parser.add_argument("--out", type=Path, required=True)
    build_parser.add_argument("--style", type=Path)
    bind_parser = sub.add_parser("bind", help="Resolve CSV/TSV/XLSX column bindings to exact cells")
    bind_parser.add_argument("--spec", type=Path, required=True)
    bind_parser.add_argument("--style", type=Path)
    bind_parser.add_argument("--out", type=Path, required=True)
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("--spec", type=Path, required=True)
    validate_parser.add_argument("--style", type=Path)
    render_parser = sub.add_parser("render-svg")
    render_parser.add_argument("--svg", type=Path, required=True)
    render_parser.add_argument("--out", type=Path, required=True)
    render_parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    try:
        if args.command == "build":
            report = build(args.spec, args.out, args.style)
        elif args.command == "bind":
            with args.spec.open(encoding="utf-8") as handle:
                raw = _apply_style_profile(json.load(handle), args.style)
            from table_source import bind_spec
            bound = bind_spec(raw, args.spec.parent.resolve())
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(bound, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            report = {"status": "bound_from_cells" if bound["source_manifest"] else "literal_spec_not_table_bound", "source_count": len(bound["source_manifest"]), "path": str(args.out)}
        elif args.command == "validate":
            with args.spec.open(encoding="utf-8") as handle:
                raw = _apply_style_profile(json.load(handle), args.style)
            if raw.get("kind", "chart") == "chart" and raw.get("binding_status") != "bound_from_cells" and _has_table_binding(raw):
                from table_source import bind_spec
                raw = bind_spec(raw, args.spec.parent.resolve())
            spec = normalize_spec(raw)
            cell_counter = [0]
            _verify_cell_sources(spec, args.spec.parent.resolve(), cell_counter)
            value_link_counter = [0]
            if spec["kind"] == "chart":
                _verify_plotted_value_links(spec, value_link_counter)
            report = {"status": "valid", "kind": spec["kind"], "case_id": spec["case_id"], "source_cells_rechecked": cell_counter[0], "source_plotted_value_pairs_checked": value_link_counter[0]}
        else:
            require(72 <= args.dpi <= 1200, "dpi must be between 72 and 1200")
            report = render_svg(args.svg, args.out, args.dpi)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
