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
    file_raw = value.get("file", "")
    locator_raw = value.get("locator", "")
    quote_raw = value.get("quote", "")
    file_value = "" if file_raw is None else str(file_raw).strip()
    locator = "" if locator_raw is None else str(locator_raw).strip()
    quote = "" if quote_raw is None else str(quote_raw).strip()
    require(bool(file_value), f"{path}.file: required")
    require(bool(locator), f"{path}.locator: required (page/section/figure/table/cell range)")
    result = {"file": file_value, "locator": locator}
    if quote:
        result["quote"] = quote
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


def normalize_common(spec: dict[str, Any]) -> dict[str, Any]:
    require(isinstance(spec, dict), "spec must be a JSON object")
    require(spec.get("schema_version") == SCHEMA_VERSION, f"schema_version must be {SCHEMA_VERSION}")
    kind = spec.get("kind")
    require(kind in {"diagram", "chart", "graphical_abstract"}, "kind must be diagram, chart or graphical_abstract")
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
        },
        "font": str(spec.get("font", "auto")),
        "notes": str(spec.get("notes", "")).strip(),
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


def normalize_series(series: Any, index: int, chart_type: str, x_count: int | None) -> dict[str, Any]:
    path = f"chart.series[{index}]"
    require(isinstance(series, dict), f"{path}: expected object")
    name = str(series.get("name", "")).strip()
    require(bool(name), f"{path}.name: required")
    y_values = series.get("y")
    require(isinstance(y_values, list) and y_values, f"{path}.y: non-empty array required")
    y = [optional_number(v, f"{path}.y[{j}]") for j, v in enumerate(y_values)]
    x_values = series.get("x")
    if x_values is None:
        x = list(range(len(y)))
    else:
        require(isinstance(x_values, list) and len(x_values) == len(y), f"{path}.x: must match y length")
        x = [v if isinstance(v, str) else optional_number(v, f"{path}.x[{j}]") for j, v in enumerate(x_values)]
    if x_count is not None:
        require(len(y) == x_count, f"{path}.y: length must match chart.x")
    yerr = None
    if series.get("yerr") is not None:
        require(isinstance(series["yerr"], list) and len(series["yerr"]) == len(y), f"{path}.yerr: must match y length")
        yerr = [optional_number(v, f"{path}.yerr[{j}]") for j, v in enumerate(series["yerr"])]
        require(all(math.isnan(v) or v >= 0 for v in yerr), f"{path}.yerr: values must be nonnegative")
    point_sources = series.get("point_sources")
    if point_sources is not None:
        require(isinstance(point_sources, list) and len(point_sources) == len(y), f"{path}.point_sources: must match y length")
        point_sources = [anchor(v, f"{path}.point_sources[{j}]") for j, v in enumerate(point_sources)]
    return {
        "name": name,
        "x": x,
        "y": y,
        "yerr": yerr,
        "color": str(series.get("color", PALETTE[index % len(PALETTE)])),
        "marker": str(series.get("marker", "o")),
        "source": anchor(series.get("source"), f"{path}.source"),
        "point_sources": point_sources,
    }


def normalize_chart(spec: dict[str, Any]) -> dict[str, Any]:
    result = normalize_common(spec)
    chart = spec.get("chart")
    require(isinstance(chart, dict), "chart object required")
    chart_type = str(chart.get("type", ""))
    require(chart_type in {"bar", "line", "scatter", "heatmap"}, "chart.type must be bar, line, scatter or heatmap")
    normalized: dict[str, Any] = {
        "type": chart_type,
        "x_label": str(chart.get("x_label", "")).strip(),
        "y_label": str(chart.get("y_label", "")).strip(),
        "title": str(chart.get("title", "")).strip(),
        "show_legend": chart.get("show_legend", True) is True,
        "y_limits": chart.get("y_limits"),
        "source": anchor(chart.get("source"), "chart.source", required=False),
    }
    if chart_type == "heatmap":
        matrix = chart.get("matrix")
        require(isinstance(matrix, list) and matrix and all(isinstance(r, list) for r in matrix), "chart.matrix: 2D array required")
        width = len(matrix[0])
        require(width > 0 and all(len(r) == width for r in matrix), "chart.matrix: rows must have equal nonzero length")
        normalized["matrix"] = [[optional_number(v, f"chart.matrix[{i}][{j}]") for j, v in enumerate(row)] for i, row in enumerate(matrix)]
        normalized["x"] = [str(v) for v in chart.get("x", [])]
        normalized["y"] = [str(v) for v in chart.get("y", [])]
        require(len(normalized["x"]) == width, "chart.x length must match matrix columns")
        require(len(normalized["y"]) == len(matrix), "chart.y length must match matrix rows")
        normalized["cbar_label"] = str(chart.get("cbar_label", "")).strip()
        normalized["cmap"] = str(chart.get("cmap", "viridis"))
        normalized["source"] = anchor(chart.get("source"), "chart.source")
        normalized["cell_sources"] = chart.get("cell_sources")
        if normalized["cell_sources"] is not None:
            require(isinstance(normalized["cell_sources"], list) and len(normalized["cell_sources"]) == len(matrix), "chart.cell_sources must match matrix rows")
            normalized["cell_sources"] = [[anchor(v, f"chart.cell_sources[{i}][{j}]") for j, v in enumerate(row)] for i, row in enumerate(normalized["cell_sources"])]
            require(all(len(row) == width for row in normalized["cell_sources"]), "chart.cell_sources columns must match matrix")
        result["chart"] = normalized
        return result
    x_labels = chart.get("x")
    if x_labels is not None:
        require(isinstance(x_labels, list) and x_labels, "chart.x: non-empty array required")
        normalized["x"] = [str(v) for v in x_labels]
    series = [normalize_series(s, i, chart_type, len(x_labels) if x_labels is not None else None) for i, s in enumerate(chart.get("series", []))]
    require(series, "chart.series: at least one series required")
    if chart_type == "bar":
        require(x_labels is not None, "bar chart requires chart.x category labels")
    if normalized["y_limits"] is not None:
        require(isinstance(normalized["y_limits"], list) and len(normalized["y_limits"]) == 2, "chart.y_limits must contain two numbers")
        normalized["y_limits"] = [finite_number(v, "chart.y_limits") for v in normalized["y_limits"]]
    normalized["series"] = series
    result["chart"] = normalized
    return result


def normalize_graphical_abstract(spec: dict[str, Any]) -> dict[str, Any]:
    """Normalize a single-page composition without weakening element provenance."""
    result = normalize_common(spec)
    panels = spec.get("panels")
    require(isinstance(panels, list) and panels, "graphical_abstract requires a non-empty panels array")
    normalized_panels: list[dict[str, Any]] = []
    panel_ids: list[str] = []
    for i, panel in enumerate(panels):
        path = f"panels[{i}]"
        require(isinstance(panel, dict), f"{path}: expected object")
        panel_id = str(panel.get("id", "")).strip()
        require(re.fullmatch(r"[A-Za-z0-9_.:-]+", panel_id) is not None, f"{path}.id: invalid or empty")
        role = str(panel.get("role", "other")).strip().lower()
        require(role in {"question", "method", "result", "conclusion", "other"}, f"{path}.role: unsupported {role}")
        title = str(panel.get("title", "")).strip()
        require(bool(title), f"{path}.title: required")
        rect_value = panel.get("rect")
        require(isinstance(rect_value, list) and len(rect_value) == 4, f"{path}.rect: [left, bottom, width, height] required")
        rect = [finite_number(v, f"{path}.rect") for v in rect_value]
        left, bottom, width, height = rect
        require(left >= 0 and bottom >= 0 and width > 0 and height > 0, f"{path}.rect: invalid geometry")
        require(left + width <= 1 and bottom + height <= 1, f"{path}.rect: panel exceeds figure canvas")
        panel_kind = str(panel.get("kind", ""))
        require(panel_kind in {"diagram", "chart", "text"}, f"{path}.kind: must be diagram, chart or text")
        item: dict[str, Any] = {
            "id": panel_id,
            "role": role,
            "label": str(panel.get("label", chr(65 + i))).strip(),
            "title": title,
            "rect": rect,
            "kind": panel_kind,
        }
        require(bool(item["label"]), f"{path}.label: cannot be empty")
        common = {
            "schema_version": SCHEMA_VERSION,
            "case_id": result["case_id"],
            "title": title,
            "canvas": result["canvas"],
            "font": result["font"],
            "notes": "",
        }
        if panel_kind == "diagram":
            diagram = panel.get("diagram")
            require(isinstance(diagram, dict), f"{path}.diagram: object required")
            normalized = normalize_diagram({**common, "kind": "diagram", **diagram})
            item["diagram"] = {key: normalized[key] for key in ("nodes", "groups", "edges", "legend")}
        elif panel_kind == "chart":
            chart = panel.get("chart")
            require(isinstance(chart, dict), f"{path}.chart: object required")
            normalized = normalize_chart({**common, "kind": "chart", "chart": chart})
            item["chart"] = normalized["chart"]
            # Composite round-trips use one stable JSON numeric representation;
            # standalone chart normalization remains byte-compatible with the baseline.
            for series in item["chart"].get("series", []):
                series["x"] = [float(v) if isinstance(v, int) and not isinstance(v, bool) else v for v in series["x"]]
        else:
            text = str(panel.get("text", "")).strip()
            require(bool(text), f"{path}.text: required for a text panel")
            font_size = finite_number(panel.get("font_size", 11), f"{path}.font_size")
            require(5 <= font_size <= 40, f"{path}.font_size: expected 5..40")
            try:
                wrap = int(panel.get("wrap", 42))
            except (TypeError, ValueError, OverflowError) as exc:
                raise SpecError(f"{path}.wrap: expected an integer") from exc
            require(wrap >= 8, f"{path}.wrap: expected at least 8")
            item.update({
                "text": text,
                "font_size": font_size,
                "wrap": wrap,
                "source": anchor(panel.get("source"), f"{path}.source"),
            })
        normalized_panels.append(item)
        panel_ids.append(panel_id)
    require(len(panel_ids) == len(set(panel_ids)), "panel ids must be unique")
    for i, first in enumerate(normalized_panels):
        a_left, a_bottom, a_width, a_height = first["rect"]
        for j in range(i + 1, len(normalized_panels)):
            second = normalized_panels[j]
            b_left, b_bottom, b_width, b_height = second["rect"]
            overlap_x = min(a_left + a_width, b_left + b_width) - max(a_left, b_left)
            overlap_y = min(a_bottom + a_height, b_bottom + b_height) - max(a_bottom, b_bottom)
            require(overlap_x <= 0 or overlap_y <= 0, f"panels[{i}] and panels[{j}] have overlapping rect areas")
    reading_order = spec.get("reading_order", panel_ids)
    require(isinstance(reading_order, list) and all(isinstance(v, str) for v in reading_order), "reading_order must be an array of panel IDs")
    require(len(reading_order) == len(panel_ids) and set(reading_order) == set(panel_ids), "reading_order must contain every panel ID exactly once")
    result.update({"panels": normalized_panels, "reading_order": reading_order})
    return result


def normalize_spec(spec: dict[str, Any]) -> dict[str, Any]:
    kind = spec.get("kind") if isinstance(spec, dict) else None
    if kind == "diagram":
        return normalize_diagram(spec)
    if kind == "chart":
        return normalize_chart(spec)
    return normalize_graphical_abstract(spec)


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
    plt.rcParams.update({
        "font.family": family,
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


def rectangle_boundary(node: dict[str, Any], toward: tuple[float, float], ellipse: bool = False) -> tuple[float, float]:
    dx = toward[0] - node["x"]
    dy = toward[1] - node["y"]
    if dx == 0 and dy == 0:
        return node["x"], node["y"]
    hw, hh = node["w"] / 2, node["h"] / 2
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


def scoped_id(scope: str, value: str) -> str:
    # Length-prefix the scope so legal hyphenated IDs cannot collide after joining.
    return f"{len(scope)}-{scope}-{value}" if scope else value


def draw_node(ax: Any, node: dict[str, Any], group: bool = False, id_scope: str = "") -> None:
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
    patch.set_gid(("group-" if group else "node-") + scoped_id(id_scope, node["id"]))
    ax.add_patch(patch)
    if group:
        text = ax.text(x - w/2 + 0.015, y - h/2 + 0.015, wrap_label(node["label"], node["wrap"]), ha="left", va="bottom", fontsize=min(node["font_size"], 9), color="#4B5563", zorder=5)
    else:
        text = ax.text(x, y, wrap_label(node["label"], node["wrap"]), ha="center", va="center", fontsize=node["font_size"], color="#17202A", zorder=5)
    text.set_gid(("group-label-" if group else "node-label-") + scoped_id(id_scope, node["id"]))


def draw_diagram(
    spec: dict[str, Any], fig: Any = None, ax: Any = None,
    family: str | None = None, warnings: list[str] | None = None, compact: bool = False,
    id_scope: str = "",
) -> tuple[Any, list[dict[str, Any]], str, list[str]]:
    if fig is None:
        require(ax is None, "draw_diagram: fig and ax must be supplied together")
        fig, ax, family, warnings = setup_figure(spec)
    else:
        require(ax is not None, "draw_diagram: fig and ax must be supplied together")
        if family is None:
            family, warnings = choose_font(spec["font"])
        if warnings is None:
            warnings = []
    ax.axis("off")
    for group in spec["groups"]:
        draw_node(ax, group, group=True, id_scope=id_scope)
    node_by_id = {n["id"]: n for n in spec["nodes"]}
    for edge in spec["edges"]:
        source = node_by_id[edge["from"]]
        target = node_by_id[edge["to"]]
        start = rectangle_boundary(source, (target["x"], target["y"]), source["shape"] == "ellipse")
        end = rectangle_boundary(target, (source["x"], source["y"]), target["shape"] == "ellipse")
        linestyle, arrowstyle, _ = EDGE_STYLES[edge["kind"]]
        if source["id"] == target["id"]:
            start = (source["x"] + source["w"] * 0.3, source["y"] + source["h"] * 0.5)
            end = (source["x"] - source["w"] * 0.3, source["y"] + source["h"] * 0.5)
        if edge["kind"] in {"inhibition", "binding"}:
            arrow = FancyArrowPatch(start, end, arrowstyle="-", linestyle=linestyle, linewidth=edge["linewidth"], color=edge["color"], connectionstyle=f"arc3,rad={edge['rad']}", zorder=2)
        else:
            arrow = FancyArrowPatch(start, end, arrowstyle=arrowstyle, mutation_scale=14, linestyle=linestyle, linewidth=edge["linewidth"], color=edge["color"], connectionstyle=f"arc3,rad={edge['rad']}", zorder=2)
        arrow.set_gid("edge-" + scoped_id(id_scope, edge["id"]))
        ax.add_patch(arrow)
        if edge["kind"] == "inhibition":
            dx, dy = end[0] - start[0], end[1] - start[1]
            length = math.hypot(dx, dy) or 1
            px, py = -dy / length * 0.009, dx / length * 0.009
            bar = Line2D([end[0]-px, end[0]+px], [end[1]-py, end[1]+py], color=edge["color"], linewidth=edge["linewidth"] + 0.4, zorder=3)
            bar.set_gid("edge-inhibition-bar-" + scoped_id(id_scope, edge["id"]))
            ax.add_line(bar)
        if edge["label"]:
            label = ax.text((start[0]+end[0])/2 + edge["label_dx"], (start[1]+end[1])/2 + edge["label_dy"], edge["label"], ha="center", va="bottom", fontsize=8.5, color=edge["color"], zorder=6, bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 0.5})
            label.set_gid("edge-label-" + scoped_id(id_scope, edge["id"]))
    for node in spec["nodes"]:
        draw_node(ax, node, id_scope=id_scope)
    if spec["title"]:
        if compact:
            title = ax.text(0.0, 1.03, spec["title"], ha="left", va="bottom", fontsize=11, fontweight="bold", color="#111827")
        else:
            title = ax.text(0.5, 0.99, spec["title"], ha="center", va="top", fontsize=16, fontweight="bold", color="#111827")
        title.set_gid(f"panel-title-{id_scope}" if compact else "figure-title")
    if spec["legend"]:
        handles = []
        for item in spec["legend"]:
            if item["kind"] == "node":
                handle = Rectangle((0, 0), 1, 1, facecolor=item["color"], edgecolor="#1F2933", label=item["label"])
            else:
                linestyle, _, _ = EDGE_STYLES[item["kind"]]
                handle = Line2D([0], [0], color=item["color"], linestyle=linestyle, linewidth=1.8, label=item["label"])
            handles.append(handle)
        legend = ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.015), ncol=min(4, len(handles)), frameon=False, fontsize=7.5 if compact else 8.5)
        legend.set_gid(f"panel-legend-{id_scope}" if compact else "figure-legend")
    if spec["notes"]:
        note = ax.text(0.01, 0.01, spec["notes"], ha="left", va="bottom", fontsize=7.5, color="#4B5563")
        note.set_gid("figure-notes")
    rows = []
    for group in spec["groups"]:
        file_value, locator, quote = anchor_text(group["source"])
        element_id = "group-" + scoped_id(id_scope, group["id"]) if id_scope else group["id"]
        rows.append({"element_id": element_id, "element_type": "group", "label": group["label"], "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    for node in spec["nodes"]:
        file_value, locator, quote = anchor_text(node["source"])
        element_id = "node-" + scoped_id(id_scope, node["id"]) if id_scope else node["id"]
        rows.append({"element_id": element_id, "element_type": "node", "label": node["label"], "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    for edge in spec["edges"]:
        file_value, locator, quote = anchor_text(edge["source"])
        element_id = "edge-" + scoped_id(id_scope, edge["id"]) if id_scope else edge["id"]
        rows.append({"element_id": element_id, "element_type": edge["kind"], "label": edge["label"] or f"{edge['from']}→{edge['to']}", "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    return fig, rows, family, warnings


def draw_chart(
    spec: dict[str, Any], fig: Any = None, ax: Any = None,
    family: str | None = None, warnings: list[str] | None = None, compact: bool = False,
    id_scope: str = "",
) -> tuple[Any, list[dict[str, Any]], str, list[str]]:
    if fig is None:
        require(ax is None, "draw_chart: fig and ax must be supplied together")
        fig, ax, family, warnings = setup_figure(spec)
    else:
        require(ax is not None, "draw_chart: fig and ax must be supplied together")
        if family is None:
            family, warnings = choose_font(spec["font"])
        if warnings is None:
            warnings = []
    # setup_figure uses normalized coordinates for diagrams; charts must autoscale
    # to their actual data domain before plotting.
    ax.set_xlim(auto=True)
    ax.set_ylim(auto=True)
    chart = spec["chart"]
    chart_type = chart["type"]
    rows: list[dict[str, Any]] = []
    if chart_type == "heatmap":
        matrix = np.asarray(chart["matrix"], dtype=float)
        if np.isnan(matrix).any():
            warnings.append(f"Heatmap contains {int(np.isnan(matrix).sum())} missing cell value(s), retained as blank masked cells.")
        image = ax.imshow(matrix, aspect="auto", cmap=chart["cmap"])
        image.set_gid("heatmap-" + scoped_id(id_scope, "data"))
        ax.set_xticks(range(len(chart["x"])), chart["x"], rotation=35 if max(map(len, chart["x"]), default=0) > 8 else 0, ha="right" if max(map(len, chart["x"]), default=0) > 8 else "center")
        ax.set_yticks(range(len(chart["y"])), chart["y"])
        cbar = fig.colorbar(image, ax=ax, fraction=0.035, pad=0.03)
        cbar.set_label(chart["cbar_label"])
        file_value, locator, _ = anchor_text(chart["source"])
        for i, row in enumerate(matrix):
            for j, value in enumerate(row):
                source = chart["cell_sources"][i][j] if chart.get("cell_sources") else chart["source"]
                sf, sl, sq = anchor_text(source)
                element_id = scoped_id(id_scope, f"cell-{i}-{j}") if id_scope else f"cell-{i}-{j}"
                rows.append({"element_id": element_id, "element_type": "heatmap_cell", "label": f"{chart['y'][i]} / {chart['x'][j]}", "source_file": sf, "source_locator": sl, "source_quote": sq, "series": "matrix", "data_index": f"{i},{j}", "x": chart["x"][j], "y": "" if math.isnan(value) else value})
    else:
        series_list = chart["series"]
        categories = chart.get("x", [])
        x_positions = np.arange(len(categories))
        width = 0.8 / max(1, len(series_list))
        for i, series in enumerate(series_list):
            y = np.asarray(series["y"], dtype=float)
            if np.isnan(y).any():
                warnings.append(f"Series '{series['name']}' contains {int(np.isnan(y).sum())} missing y value(s), retained as gaps/blank bars.")
            yerr = None if series["yerr"] is None else np.asarray(series["yerr"], dtype=float)
            if chart_type == "bar":
                positions = x_positions - 0.4 + width / 2 + i * width
                artists = ax.bar(positions, y, width=width * 0.92, yerr=yerr, label=series["name"], color=series["color"], alpha=0.9, capsize=3)
                for j, artist in enumerate(artists):
                    artist.set_gid(f"series-{scoped_id(id_scope, str(i))}-point-{j}" if id_scope else f"series-{i}")
                xs: list[Any] = categories
            else:
                raw_x = series["x"]
                numeric_x = all(isinstance(v, (int, float)) for v in raw_x)
                xs = raw_x if numeric_x else list(range(len(y)))
                if chart_type == "line":
                    line = ax.errorbar(xs, y, yerr=yerr, label=series["name"], color=series["color"], marker=series["marker"], linewidth=1.6, markersize=4.5, capsize=3)
                    for k, artist in enumerate(line.get_children()):
                        artist.set_gid(f"series-{scoped_id(id_scope, str(i))}-part-{k}" if id_scope else f"series-{i}")
                else:
                    scatter = ax.errorbar(xs, y, yerr=yerr, label=series["name"], color=series["color"], fmt=series["marker"], linestyle="none", markersize=5, capsize=3)
                    for k, artist in enumerate(scatter.get_children()):
                        artist.set_gid(f"series-{scoped_id(id_scope, str(i))}-part-{k}" if id_scope else f"series-{i}")
            for j, value in enumerate(series["y"]):
                source = series["point_sources"][j] if series.get("point_sources") else series["source"]
                sf, sl, sq = anchor_text(source)
                x_value = categories[j] if categories and j < len(categories) else series["x"][j]
                element_id = f"series-{scoped_id(id_scope, str(i))}-point-{j}" if id_scope else f"series-{i}-point-{j}"
                rows.append({"element_id": element_id, "element_type": chart_type, "label": series["name"], "source_file": sf, "source_locator": sl, "source_quote": sq, "series": series["name"], "data_index": j, "x": x_value, "y": "" if math.isnan(value) else value})
        if categories:
            ax.set_xticks(x_positions, categories, rotation=35 if max(map(len, categories), default=0) > 8 else 0, ha="right" if max(map(len, categories), default=0) > 8 else "center")
        elif chart_type in {"line", "scatter"} and series_list and not all(isinstance(v, (int, float)) for v in series_list[0]["x"]):
            ax.set_xticks(range(len(series_list[0]["x"])), [str(v) for v in series_list[0]["x"]])
        if chart["show_legend"]:
            legend = ax.legend(frameon=False, fontsize=8 if compact else 9)
            if id_scope:
                legend.set_gid(f"panel-legend-{id_scope}")
        if chart["y_limits"]:
            ax.set_ylim(chart["y_limits"])
        ax.grid(axis="y", color="#D1D5DB", linewidth=0.6, alpha=0.65)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlabel(chart["x_label"], fontsize=9 if compact else 10)
    ax.set_ylabel(chart["y_label"], fontsize=9 if compact else 10)
    if compact:
        ax.tick_params(labelsize=8)
        panel_title = ax.set_title(chart["title"] or spec["title"], fontsize=11, fontweight="bold", pad=10, loc="left")
        panel_title.set_gid(f"panel-title-{id_scope}")
    else:
        ax.set_title(chart["title"] or spec["title"], fontsize=14, fontweight="bold", pad=12)
        fig.tight_layout()
    return fig, rows, family, warnings


def panel_content_spec(spec: dict[str, Any], panel: dict[str, Any], heading: str) -> dict[str, Any]:
    content: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": panel["kind"],
        "case_id": spec["case_id"],
        "title": heading,
        "canvas": spec["canvas"],
        "font": spec["font"],
        "notes": "",
    }
    if panel["kind"] == "diagram":
        content.update(panel["diagram"])
    elif panel["kind"] == "chart":
        content["chart"] = dict(panel["chart"])
        content["chart"]["title"] = heading
    return content


def draw_graphical_abstract(spec: dict[str, Any]) -> tuple[Any, list[dict[str, Any]], str, list[str]]:
    """Render diagram, data and scoped-text panels into one editable figure."""
    fig, placeholder, family, warnings = setup_figure(spec)
    fig.delaxes(placeholder)
    if spec["title"]:
        title = fig.text(0.5, 0.985, spec["title"], ha="center", va="top", fontsize=16, fontweight="bold", color="#111827")
        title.set_gid("figure-title")
    all_rows: list[dict[str, Any]] = []
    reading_index = {panel_id: i + 1 for i, panel_id in enumerate(spec["reading_order"])}
    for panel in spec["panels"]:
        heading = f"{panel['label']}  {panel['title']}"
        ax = fig.add_axes(panel["rect"])
        if panel["kind"] == "diagram":
            content = panel_content_spec(spec, panel, heading)
            _, rows, _, _ = draw_diagram(content, fig=fig, ax=ax, family=family, warnings=warnings, compact=True, id_scope=panel["id"])
        elif panel["kind"] == "chart":
            content = panel_content_spec(spec, panel, heading)
            _, rows, _, _ = draw_chart(content, fig=fig, ax=ax, family=family, warnings=warnings, compact=True, id_scope=panel["id"])
        else:
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.axis("off")
            title = ax.text(0.0, 1.03, heading, ha="left", va="bottom", fontsize=11, fontweight="bold", color="#111827")
            title.set_gid(f"panel-title-{panel['id']}")
            if "\n" in panel["text"]:
                wrapped = panel["text"]
            else:
                wrapped = "\n".join(textwrap.wrap(panel["text"], width=panel["wrap"], break_long_words=True, break_on_hyphens=False))
            body = ax.text(0.02, 0.93, wrapped, ha="left", va="top", fontsize=panel["font_size"], color="#17202A", linespacing=1.35)
            body.set_gid(f"panel-text-{panel['id']}")
            file_value, locator, quote = anchor_text(panel["source"])
            rows = [{
                "element_id": f"panel-text-{panel['id']}", "element_type": "scoped_text", "label": panel["title"],
                "source_file": file_value, "source_locator": locator, "source_quote": quote,
                "series": "", "data_index": "", "x": "", "y": "",
            }]
        for original_row in rows:
            row = dict(original_row)
            row["panel_id"] = panel["id"]
            row["panel_role"] = panel["role"]
            row["reading_index"] = reading_index[panel["id"]]
            all_rows.append(row)
    if spec["notes"]:
        note = fig.text(0.01, 0.012, spec["notes"], ha="left", va="bottom", fontsize=7.5, color="#4B5563")
        note.set_gid("figure-notes")
    return fig, all_rows, family, warnings


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = ["element_id", "element_type", "label", "source_file", "source_locator", "source_quote", "series", "data_index", "x", "y"]
    fields.extend(key for key in ("panel_id", "panel_role", "reading_index") if any(key in row for row in rows))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def build(spec_path: Path, out_dir: Path) -> dict[str, Any]:
    with spec_path.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    spec = normalize_spec(raw)
    out_dir.mkdir(parents=True, exist_ok=True)
    normalized_path = out_dir / "figure_spec.normalized.json"
    normalized_path.write_text(json.dumps(json_safe(spec), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with warnings_module.catch_warnings(record=True) as caught:
        warnings_module.simplefilter("always", UserWarning)
        if spec["kind"] == "diagram":
            fig, rows, family, warnings = draw_diagram(spec)
        elif spec["kind"] == "chart":
            fig, rows, family, warnings = draw_chart(spec)
        else:
            fig, rows, family, warnings = draw_graphical_abstract(spec)
        svg_path = out_dir / "figure.svg"
        pdf_path = out_dir / "figure.pdf"
        png_path = out_dir / "figure.png"
        fig.savefig(svg_path, format="svg", facecolor=spec["canvas"]["background"], metadata={"Date": None})
        fig.savefig(pdf_path, format="pdf", facecolor=spec["canvas"]["background"], metadata={"Creator": "scientific-figure-engine", "Producer": "Matplotlib", "CreationDate": datetime(2000, 1, 1, tzinfo=timezone.utc)})
        fig.savefig(png_path, format="png", dpi=spec["canvas"]["dpi"], facecolor=spec["canvas"]["background"], metadata={"Software": "scientific-figure-engine"})
        plt.close(fig)
    glyph_warnings = sorted({str(item.message) for item in caught if "Glyph" in str(item.message) and "missing from font" in str(item.message)})
    if glyph_warnings:
        warnings.append(f"Renderer reported {len(glyph_warnings)} missing-glyph warning(s); rendered labels may be unreadable: " + " | ".join(glyph_warnings[:3]))
    map_path = out_dir / "element_map.csv"
    write_rows(map_path, rows)
    from PIL import Image
    with Image.open(png_path) as image:
        pixel_size = list(image.size)
    outputs = [svg_path, pdf_path, png_path, normalized_path, map_path]
    report = {
        "schema_version": "scientific-figure-technical-report/v1",
        "status": "exported",
        "kind": spec["kind"],
        "case_id": spec["case_id"],
        "font_family": family,
        "png_pixels": pixel_size,
        "requested_dpi": spec["canvas"]["dpi"],
        "element_count": len(rows),
        "warnings": sorted(set(warnings)),
        "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in outputs},
        "technical_scope": "Structural validation and file export only; scientific semantics and rendered visual quality require separate agent review.",
    }
    if spec["kind"] == "graphical_abstract":
        report.update({
            "panel_count": len(spec["panels"]),
            "reading_order": spec["reading_order"],
            "panels": [
                {"id": p["id"], "role": p["role"], "kind": p["kind"], "label": p["label"]}
                for p in spec["panels"]
            ],
            "role_coverage": {role: any(p["role"] == role for p in spec["panels"]) for role in ("question", "method", "result", "conclusion")},
        })
    report_path = out_dir / "technical_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("--spec", type=Path, required=True)
    render_parser = sub.add_parser("render-svg")
    render_parser.add_argument("--svg", type=Path, required=True)
    render_parser.add_argument("--out", type=Path, required=True)
    render_parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    try:
        if args.command == "build":
            report = build(args.spec, args.out)
        elif args.command == "validate":
            with args.spec.open(encoding="utf-8") as handle:
                spec = normalize_spec(json.load(handle))
            report = {"status": "valid", "kind": spec["kind"], "case_id": spec["case_id"]}
        else:
            require(72 <= args.dpi <= 1200, "dpi must be between 72 and 1200")
            report = render_svg(args.svg, args.out, args.dpi)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (SpecError, json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
