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
from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, FancyBboxPatch, PathPatch, Polygon, Rectangle
from matplotlib.path import Path as MplPath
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
APPARATUS_ROLES = {
    "generic", "stage", "vessel", "reactor", "pump", "valve", "instrument",
    "heat_exchanger", "column", "filter", "input", "output", "waste",
}
ROLE_ALIASES = {
    "tank": "vessel", "reservoir": "vessel", "store": "vessel",
    "mixer": "reactor", "bioreactor": "reactor",
    "sensor": "instrument", "detector": "instrument", "controller": "instrument",
    "separator": "filter", "membrane": "filter", "heat-exchanger": "heat_exchanger",
    "source": "input", "sink": "output", "product": "output",
}
PORT_SIDES = {"left", "right", "top", "bottom"}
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
        },
        "font": str(spec.get("font", "auto")),
        "notes": str(spec.get("notes", "")).strip(),
    }


def normalize_port(port: Any, index: int, node_path: str) -> dict[str, Any]:
    path = f"{node_path}.ports[{index}]"
    require(isinstance(port, dict), f"{path}: expected object")
    port_id = str(port.get("id", "")).strip()
    require(re.fullmatch(r"[A-Za-z0-9_.:-]+", port_id) is not None, f"{path}.id: invalid or empty")
    side = str(port.get("side", "")).strip().lower()
    require(side in PORT_SIDES, f"{path}.side: expected left, right, top or bottom")
    offset = finite_number(port.get("offset", 0.5), f"{path}.offset")
    require(0 <= offset <= 1, f"{path}.offset: expected 0..1 along the selected side")
    return {
        "id": port_id,
        "side": side,
        "offset": offset,
        "label": str(port.get("label", "")).strip(),
    }


def normalize_node(node: Any, index: int, kind: str = "node") -> dict[str, Any]:
    path = f"{kind}[{index}]"
    require(isinstance(node, dict), f"{path}: expected object")
    node_id = str(node.get("id", "")).strip()
    require(re.fullmatch(r"[A-Za-z0-9_.:-]+", node_id) is not None, f"{path}.id: invalid or empty")
    label = str(node.get("label", "")).strip()
    require(bool(label), f"{path}.label: required")
    decorative = node.get("decorative", False) is True
    role = str(node.get("role", "generic" if kind == "nodes" else "stage")).strip().lower()
    role = ROLE_ALIASES.get(role, role)
    require(role in APPARATUS_ROLES, f"{path}.role: unsupported {role}")
    step = "" if node.get("step") is None else str(node.get("step")).strip()
    require(len(step) <= 24, f"{path}.step: keep the source identifier to at most 24 characters")
    raw_ports = node.get("ports", [])
    require(isinstance(raw_ports, list), f"{path}.ports: expected array")
    ports = [normalize_port(p, i, path) for i, p in enumerate(raw_ports)]
    port_ids = [p["id"] for p in ports]
    require(len(port_ids) == len(set(port_ids)), f"{path}.ports: ids must be unique")
    result = {
        "id": node_id,
        "label": label,
        "role": role,
        "step": step,
        "ports": ports,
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
        from_port = str(edge.get("from_port", "")).strip()
        to_port = str(edge.get("to_port", "")).strip()
        raw_via = edge.get("via", [])
        require(isinstance(raw_via, list), f"{path}.via: expected array of normalized [x,y] waypoints")
        via: list[list[float]] = []
        for j, point in enumerate(raw_via):
            require(isinstance(point, (list, tuple)) and len(point) == 2, f"{path}.via[{j}]: expected [x,y]")
            px = finite_number(point[0], f"{path}.via[{j}][0]")
            py = finite_number(point[1], f"{path}.via[{j}][1]")
            require(0 <= px <= 1 and 0 <= py <= 1, f"{path}.via[{j}]: coordinates must be normalized to [0,1]")
            via.append([px, py])
        edges.append({
            "id": edge_id,
            "from": src,
            "to": dst,
            "from_port": from_port,
            "to_port": to_port,
            "via": via,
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
    ports_by_node = {n["id"]: {p["id"] for p in n["ports"]} for n in nodes}
    for i, edge in enumerate(edges):
        if edge["from_port"]:
            require(edge["from_port"] in ports_by_node[edge["from"]], f"edges[{i}].from_port: unknown port {edge['from_port']} on {edge['from']}")
        if edge["to_port"]:
            require(edge["to_port"] in ports_by_node[edge["to"]], f"edges[{i}].to_port: unknown port {edge['to_port']} on {edge['to']}")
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


def port_position(node: dict[str, Any], port_id: str) -> tuple[float, float] | None:
    if not port_id:
        return None
    port = next(p for p in node["ports"] if p["id"] == port_id)
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    if port["side"] == "left":
        return x - w / 2, y - h / 2 + port["offset"] * h
    if port["side"] == "right":
        return x + w / 2, y - h / 2 + port["offset"] * h
    if port["side"] == "bottom":
        return x - w / 2 + port["offset"] * w, y - h / 2
    return x - w / 2 + port["offset"] * w, y + h / 2


def add_glyph_patch(ax: Any, patch: Any, gid: str) -> None:
    patch.set_gid(gid)
    ax.add_patch(patch)


def add_glyph_line(ax: Any, xs: list[float], ys: list[float], node: dict[str, Any], gid: str) -> None:
    line = Line2D(xs, ys, color=node["stroke"], linewidth=1.2, zorder=5)
    line.set_gid(gid)
    ax.add_line(line)


def draw_apparatus_node(ax: Any, node: dict[str, Any]) -> None:
    """Draw a source-labelled apparatus glyph; coordinates remain fully editable."""
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    left, right, bottom, top = x - w / 2, x + w / 2, y - h / 2, y + h / 2
    role = node["role"]
    common = {"facecolor": node["fill"], "edgecolor": node["stroke"], "linewidth": 1.3, "zorder": 4}
    label_y, label_va = y, "center"
    if role in {"vessel", "reactor", "column"}:
        ry = min(h * 0.16, w * 0.24)
        verts = [
            (left, bottom + ry), (left, top - ry),
            (left, top), (right, top), (right, top - ry),
            (right, bottom + ry),
            (right, bottom), (left, bottom), (left, bottom + ry),
            (left, bottom + ry),
        ]
        codes = [
            MplPath.MOVETO, MplPath.LINETO,
            MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4,
            MplPath.LINETO,
            MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4,
            MplPath.CLOSEPOLY,
        ]
        add_glyph_patch(ax, PathPatch(MplPath(verts, codes), **common), f"apparatus-{role}-{node['id']}")
        rim = Ellipse((x, top - ry), w, 2 * ry, facecolor="none", edgecolor=node["stroke"], linewidth=0.9, zorder=5)
        add_glyph_patch(ax, rim, f"apparatus-rim-{node['id']}")
        if role == "reactor":
            add_glyph_patch(ax, Rectangle((x - w * 0.12, top - h * 0.15), w * 0.24, h * 0.10, **common), f"reactor-motor-{node['id']}")
            add_glyph_line(ax, [x, x], [top - h * 0.15, bottom + h * 0.24], node, f"reactor-shaft-{node['id']}")
            add_glyph_line(ax, [x - w * 0.18, x + w * 0.18], [bottom + h * 0.24, bottom + h * 0.24], node, f"reactor-impeller-{node['id']}")
            add_glyph_line(ax, [x - w * 0.18, x], [bottom + h * 0.24, bottom + h * 0.31], node, f"reactor-impeller-left-{node['id']}")
            add_glyph_line(ax, [x, x + w * 0.18], [bottom + h * 0.31, bottom + h * 0.24], node, f"reactor-impeller-right-{node['id']}")
        if role == "column":
            for i, fraction in enumerate((0.30, 0.45, 0.60, 0.75)):
                add_glyph_line(ax, [left + w * 0.12, right - w * 0.12], [bottom + h * fraction, bottom + h * fraction], node, f"column-tray-{i}-{node['id']}")
        if role in {"reactor", "column"}:
            label_y, label_va = bottom - 0.018, "top"
    elif role == "pump":
        add_glyph_patch(ax, Ellipse((x, y), w, h, **common), f"apparatus-pump-{node['id']}")
        triangle = Polygon([(x - w * 0.20, y - h * 0.25), (x - w * 0.20, y + h * 0.25), (x + w * 0.27, y)], closed=True, facecolor=node["stroke"], edgecolor="none", zorder=5)
        add_glyph_patch(ax, triangle, f"pump-impeller-{node['id']}")
        label_y, label_va = bottom - 0.018, "top"
    elif role == "valve":
        add_glyph_patch(ax, Polygon([(left, bottom), (left, top), (x, y)], closed=True, **common), f"valve-left-{node['id']}")
        add_glyph_patch(ax, Polygon([(right, bottom), (right, top), (x, y)], closed=True, **common), f"valve-right-{node['id']}")
        label_y, label_va = bottom - 0.018, "top"
    elif role == "instrument":
        add_glyph_patch(ax, Ellipse((x, y), w, h, **common), f"apparatus-instrument-{node['id']}")
        add_glyph_patch(ax, Ellipse((x, y), w * 0.80, h * 0.72, facecolor="none", edgecolor=node["stroke"], linewidth=0.7, zorder=5), f"instrument-ring-{node['id']}")
    elif role == "heat_exchanger":
        add_glyph_patch(ax, Rectangle((left, bottom), w, h, **common), f"apparatus-heat-exchanger-{node['id']}")
        xs = [left + w * f for f in (0.18, 0.32, 0.46, 0.60, 0.74, 0.84)]
        ys = [bottom + h * f for f in (0.25, 0.75, 0.25, 0.75, 0.25, 0.75)]
        add_glyph_line(ax, xs, ys, node, f"heat-exchanger-coil-{node['id']}")
        label_y, label_va = bottom - 0.018, "top"
    elif role == "filter":
        add_glyph_patch(ax, Rectangle((left, bottom), w, h, **common), f"apparatus-filter-{node['id']}")
        add_glyph_line(ax, [left + w * 0.18, right - w * 0.18], [bottom + h * 0.20, top - h * 0.20], node, f"filter-membrane-a-{node['id']}")
        add_glyph_line(ax, [left + w * 0.18, right - w * 0.18], [top - h * 0.20, bottom + h * 0.20], node, f"filter-membrane-b-{node['id']}")
        label_y, label_va = bottom - 0.018, "top"
    elif role in {"input", "output", "waste"}:
        if role == "waste":
            points = [(left + w * 0.10, top), (right - w * 0.10, top), (right, bottom), (left, bottom)]
        elif role == "output":
            points = [(left, bottom), (right - w * 0.15, bottom), (right, y), (right - w * 0.15, top), (left, top)]
        else:
            points = [(left + w * 0.15, bottom), (right, bottom), (right, top), (left + w * 0.15, top), (left, y)]
        add_glyph_patch(ax, Polygon(points, closed=True, **common), f"apparatus-{role}-{node['id']}")
    else:
        raise SpecError(f"draw_apparatus_node does not support role {role}")
    text = ax.text(x, label_y, wrap_label(node["label"], node["wrap"]), ha="center", va=label_va, fontsize=node["font_size"], color="#17202A", zorder=6)
    text.set_gid("node-label-" + node["id"])


def draw_step_badge(ax: Any, node: dict[str, Any]) -> None:
    if not node["step"]:
        return
    if node["role"] == "stage":
        x = node["x"]
    else:
        x = node["x"] - node["w"] / 2 + node["w"] * 0.12
    y = node["y"] + node["h"] / 2 - node["h"] * 0.12
    badge = Ellipse((x, y), max(0.030, node["w"] * 0.30), max(0.040, node["h"] * 0.26), facecolor="#FFFFFF", edgecolor="#0072B2", linewidth=1.2, zorder=7)
    add_glyph_patch(ax, badge, f"step-badge-{node['id']}")
    text = ax.text(x, y, node["step"], ha="center", va="center", fontsize=min(node["font_size"], 8.5), fontweight="bold", color="#005A8D", zorder=8)
    text.set_gid("step-label-" + node["id"])


def draw_ports(ax: Any, node: dict[str, Any]) -> None:
    for port in node["ports"]:
        px, py = port_position(node, port["id"])
        marker = Line2D([px], [py], marker="o", markersize=3.5, markerfacecolor="#FFFFFF", markeredgecolor=node["stroke"], markeredgewidth=0.9, linestyle="none", zorder=8)
        marker.set_gid(f"port-{node['id']}-{port['id']}")
        ax.add_line(marker)
        if port["label"]:
            offsets = {"left": (-0.008, 0, "right"), "right": (0.008, 0, "left"), "bottom": (0, -0.010, "center"), "top": (0, 0.010, "center")}
            dx, dy, ha = offsets[port["side"]]
            va = "top" if port["side"] == "bottom" else "bottom" if port["side"] == "top" else "center"
            label = ax.text(px + dx, py + dy, port["label"], ha=ha, va=va, fontsize=7.5, color="#4B5563", zorder=8)
            label.set_gid(f"port-label-{node['id']}-{port['id']}")


def draw_node(ax: Any, node: dict[str, Any], group: bool = False) -> None:
    if not group and node["role"] not in {"generic", "stage"}:
        draw_apparatus_node(ax, node)
        draw_step_badge(ax, node)
        draw_ports(ax, node)
        return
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
    if not group:
        draw_step_badge(ax, node)
        draw_ports(ax, node)


def draw_diagram(spec: dict[str, Any]) -> tuple[Any, list[dict[str, Any]], str, list[str]]:
    fig, ax, family, warnings = setup_figure(spec)
    ax.axis("off")
    for group in spec["groups"]:
        draw_node(ax, group, group=True)
    node_by_id = {n["id"]: n for n in spec["nodes"]}
    for edge in spec["edges"]:
        source = node_by_id[edge["from"]]
        target = node_by_id[edge["to"]]
        start = port_position(source, edge["from_port"]) or rectangle_boundary(source, (target["x"], target["y"]), source["shape"] == "ellipse")
        end = port_position(target, edge["to_port"]) or rectangle_boundary(target, (source["x"], source["y"]), target["shape"] == "ellipse")
        linestyle, arrowstyle, _ = EDGE_STYLES[edge["kind"]]
        if source["id"] == target["id"]:
            start = (source["x"] + source["w"] * 0.3, source["y"] + source["h"] * 0.5)
            end = (source["x"] - source["w"] * 0.3, source["y"] + source["h"] * 0.5)
        geometry: dict[str, Any]
        if edge["via"]:
            points = [start, *edge["via"], end]
            geometry = {"path": MplPath(points, [MplPath.MOVETO] + [MplPath.LINETO] * (len(points) - 1))}
        else:
            geometry = {"posA": start, "posB": end, "connectionstyle": f"arc3,rad={edge['rad']}"}
        if edge["kind"] in {"inhibition", "binding"}:
            arrow = FancyArrowPatch(**geometry, arrowstyle="-", linestyle=linestyle, linewidth=edge["linewidth"], color=edge["color"], zorder=2)
        else:
            arrow = FancyArrowPatch(**geometry, arrowstyle=arrowstyle, mutation_scale=14, linestyle=linestyle, linewidth=edge["linewidth"], color=edge["color"], zorder=2)
        arrow.set_gid("edge-" + edge["id"])
        ax.add_patch(arrow)
        if edge["kind"] == "inhibition":
            previous = edge["via"][-1] if edge["via"] else start
            dx, dy = end[0] - previous[0], end[1] - previous[1]
            length = math.hypot(dx, dy) or 1
            px, py = -dy / length * 0.009, dx / length * 0.009
            bar = Line2D([end[0]-px, end[0]+px], [end[1]-py, end[1]+py], color=edge["color"], linewidth=edge["linewidth"] + 0.4, zorder=3)
            bar.set_gid("edge-inhibition-bar-" + edge["id"])
            ax.add_line(bar)
        if edge["label"]:
            anchor_start, anchor_end = start, end
            if edge["via"]:
                points = [start, *edge["via"], end]
                lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])]
                longest = max(range(len(lengths)), key=lengths.__getitem__)
                anchor_start, anchor_end = points[longest], points[longest + 1]
            label = ax.text((anchor_start[0]+anchor_end[0])/2 + edge["label_dx"], (anchor_start[1]+anchor_end[1])/2 + edge["label_dy"], edge["label"], ha="center", va="bottom", fontsize=8.5, color=edge["color"], zorder=6, bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 0.5})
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
        for port in node["ports"]:
            port_label = port["label"] or f"{node['label']}:{port['id']}"
            rows.append({"element_id": f"{node['id']}.{port['id']}", "element_type": "port", "label": port_label, "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    for edge in spec["edges"]:
        file_value, locator, quote = anchor_text(edge["source"])
        rows.append({"element_id": edge["id"], "element_type": edge["kind"], "label": edge["label"] or f"{edge['from']}→{edge['to']}", "source_file": file_value, "source_locator": locator, "source_quote": quote, "series": "", "data_index": "", "x": "", "y": ""})
    return fig, rows, family, warnings


def draw_chart(spec: dict[str, Any]) -> tuple[Any, list[dict[str, Any]], str, list[str]]:
    fig, ax, family, warnings = setup_figure(spec)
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
        image.set_gid("heatmap-data")
        ax.set_xticks(range(len(chart["x"])), chart["x"], rotation=35 if max(map(len, chart["x"]), default=0) > 8 else 0, ha="right" if max(map(len, chart["x"]), default=0) > 8 else "center")
        ax.set_yticks(range(len(chart["y"])), chart["y"])
        cbar = fig.colorbar(image, ax=ax, fraction=0.035, pad=0.03)
        cbar.set_label(chart["cbar_label"])
        file_value, locator, _ = anchor_text(chart["source"])
        for i, row in enumerate(matrix):
            for j, value in enumerate(row):
                source = chart["cell_sources"][i][j] if chart.get("cell_sources") else chart["source"]
                sf, sl, sq = anchor_text(source)
                rows.append({"element_id": f"cell-{i}-{j}", "element_type": "heatmap_cell", "label": f"{chart['y'][i]} / {chart['x'][j]}", "source_file": sf, "source_locator": sl, "source_quote": sq, "series": "matrix", "data_index": f"{i},{j}", "x": chart["x"][j], "y": "" if math.isnan(value) else value})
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
                for artist in artists:
                    artist.set_gid(f"series-{i}")
                xs: list[Any] = categories
            else:
                raw_x = series["x"]
                numeric_x = all(isinstance(v, (int, float)) for v in raw_x)
                xs = raw_x if numeric_x else list(range(len(y)))
                if chart_type == "line":
                    line = ax.errorbar(xs, y, yerr=yerr, label=series["name"], color=series["color"], marker=series["marker"], linewidth=1.6, markersize=4.5, capsize=3)
                    for artist in line.get_children():
                        artist.set_gid(f"series-{i}")
                else:
                    scatter = ax.errorbar(xs, y, yerr=yerr, label=series["name"], color=series["color"], fmt=series["marker"], linestyle="none", markersize=5, capsize=3)
                    for artist in scatter.get_children():
                        artist.set_gid(f"series-{i}")
            for j, value in enumerate(series["y"]):
                source = series["point_sources"][j] if series.get("point_sources") else series["source"]
                sf, sl, sq = anchor_text(source)
                x_value = categories[j] if categories and j < len(categories) else series["x"][j]
                rows.append({"element_id": f"series-{i}-point-{j}", "element_type": chart_type, "label": series["name"], "source_file": sf, "source_locator": sl, "source_quote": sq, "series": series["name"], "data_index": j, "x": x_value, "y": "" if math.isnan(value) else value})
        if categories:
            ax.set_xticks(x_positions, categories, rotation=35 if max(map(len, categories), default=0) > 8 else 0, ha="right" if max(map(len, categories), default=0) > 8 else "center")
        elif chart_type in {"line", "scatter"} and series_list and not all(isinstance(v, (int, float)) for v in series_list[0]["x"]):
            ax.set_xticks(range(len(series_list[0]["x"])), [str(v) for v in series_list[0]["x"]])
        if chart["show_legend"]:
            ax.legend(frameon=False, fontsize=9)
        if chart["y_limits"]:
            ax.set_ylim(chart["y_limits"])
        ax.grid(axis="y", color="#D1D5DB", linewidth=0.6, alpha=0.65)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlabel(chart["x_label"])
    ax.set_ylabel(chart["y_label"])
    ax.set_title(chart["title"] or spec["title"], fontsize=14, fontweight="bold", pad=12)
    fig.tight_layout()
    return fig, rows, family, warnings


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = ["element_id", "element_type", "label", "source_file", "source_locator", "source_quote", "series", "data_index", "x", "y"]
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
        else:
            fig, rows, family, warnings = draw_chart(spec)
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
        "apparatus_role_nodes": sum(n["role"] not in {"generic", "stage"} for n in spec["nodes"]) if spec["kind"] == "diagram" else 0,
        "source_numbered_nodes": sum(bool(n["step"]) for n in spec["nodes"]) if spec["kind"] == "diagram" else 0,
        "explicit_ports": sum(len(n["ports"]) for n in spec["nodes"]) if spec["kind"] == "diagram" else 0,
        "waypoint_edges": sum(bool(e["via"]) for e in spec["edges"]) if spec["kind"] == "diagram" else 0,
        "warnings": sorted(set(warnings)),
        "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in outputs},
        "technical_scope": "Structural validation and file export only; scientific semantics and rendered visual quality require separate agent review.",
    }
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
