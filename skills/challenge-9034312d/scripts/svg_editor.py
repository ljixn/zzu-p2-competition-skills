#!/usr/bin/env python3
"""Inspect and perform source-preserving SVG text/style edits, then render real previews.

This is not a scientific validator. The Agent must ground every requested edit in the
case source and inspect the resulting PDF/PNG rather than treating export as proof.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import xml.etree.ElementTree as ET


class EditError(Exception):
    """The requested edit cannot be performed safely and explicitly."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EditError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_svg(path: Path) -> ET.Element:
    require(path.is_file(), f"SVG not found: {path}")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise EditError(f"Invalid SVG XML: {exc}") from exc
    require(local_name(root.tag) == "svg", "input is not an SVG document")
    return root


def element_text(element: ET.Element) -> str:
    return "".join(element.itertext()).strip()


def find_by_id(root: ET.Element, element_id: str) -> ET.Element:
    require(re.fullmatch(r"[A-Za-z0-9_.:-]+", element_id) is not None, "element_id must be a simple SVG ID")
    matches = [element for element in root.iter() if element.get("id") == element_id]
    require(len(matches) == 1, f"element_id {element_id!r} must identify exactly one SVG element; found {len(matches)}")
    return matches[0]


def edit_source(value: Any, index: int) -> dict[str, str]:
    require(isinstance(value, dict), f"edits[{index}].source must be an object")
    file_value = str(value.get("file", "")).strip()
    locator = str(value.get("locator", "")).strip()
    require(bool(file_value), f"edits[{index}].source.file is required")
    require(bool(locator), f"edits[{index}].source.locator is required")
    return {"file": file_value, "locator": locator, "quote": str(value.get("quote", "")).strip()}


def inspect_svg(svg: Path) -> dict[str, Any]:
    root = read_svg(svg)
    elements = []
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        record: dict[str, Any] = {"id": element_id, "type": local_name(element.tag)}
        if local_name(element.tag) == "text":
            record["text"] = element_text(element)
        for key in ["fill", "stroke", "font-family", "font-size", "class"]:
            if element.get(key):
                record[key] = element.get(key)
        if element.get("style"):
            record["style"] = element.get("style")
        elements.append(record)
    return {"status": "ok", "source_svg": svg.name, "source_sha256": sha256(svg), "element_count": len(elements), "elements": elements}


def set_text(element: ET.Element, value: str, expected: str, element_id: str) -> str:
    require(local_name(element.tag) == "text", f"{element_id}: set_text requires an SVG text element, not a group or path")
    before = element_text(element)
    require(isinstance(expected, str) and expected.strip(), f"{element_id}: expected_text is required to avoid changing the wrong layer")
    require(before == expected.strip(), f"{element_id}: expected_text does not match source text {before!r}")
    require(isinstance(value, str) and value.strip(), f"{element_id}: replacement text must be non-empty")
    require(len(value) <= 2000, f"{element_id}: replacement text exceeds 2000 characters")
    lines = value.splitlines()
    tspans = [child for child in list(element) if local_name(child.tag) == "tspan"]
    if not tspans and len(lines) == 1:
        element.text = value
        return before
    if tspans and len(lines) == len(tspans):
    # Preserve each tspan and all presentation attributes when line counts agree.
        for tspan, line in zip(tspans, lines):
            tspan.text = line
        return before
    first = tspans[0] if tspans else None
    for child in list(element):
        if local_name(child.tag) == "tspan":
            element.remove(child)
    element.text = None
    template = dict(first.attrib) if first is not None else {}
    for index, line in enumerate(lines):
        attributes = dict(template)
        attributes.pop("dy", None)
        if index:
            attributes.pop("y", None)
            attributes["dy"] = "1.25em"
        elif not tspans:
            attributes["dy"] = "0"
        span = ET.Element("{http://www.w3.org/2000/svg}tspan", attributes)
        span.text = line
        element.append(span)
    return before


ALLOWED_STYLE_KEYS = {
    "fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "fill-opacity", "stroke-opacity",
    "font-family", "font-size", "font-weight",
}


def checked_style_value(key: str, value: Any) -> str:
    text = str(value).strip()
    require(bool(text) and len(text) <= 200 and not any(token in text.lower() for token in ["url(", "expression", "<", ";"]), f"unsafe or empty value for {key}")
    if key in {"opacity", "fill-opacity", "stroke-opacity"}:
        number = float(text)
        require(math.isfinite(number) and 0 <= number <= 1, f"{key} must be between 0 and 1")
    if key == "stroke-width":
        require(re.fullmatch(r"(?:\d+(?:\.\d+)?|\.\d+)(?:px|pt)?", text) is not None and float(re.match(r"\d+(?:\.\d+)?|\.\d+", text).group()) > 0, "stroke-width must be a positive finite number")
    if key == "font-size":
        require(re.fullmatch(r"(?:\d+(?:\.\d+)?|\.\d+)(?:px|pt)", text) is not None and float(re.match(r"\d+(?:\.\d+)?|\.\d+", text).group()) >= 4, "font-size must include a unit such as 12px or 10pt and be at least 4")
    return text


def set_style(element: ET.Element, attributes: Any, expected_attributes: Any) -> dict[str, dict[str, str | None]]:
    require(isinstance(attributes, dict) and attributes, "set_style requires a non-empty attributes object")
    require(set(attributes).issubset(ALLOWED_STYLE_KEYS), f"style attributes must be subset of: {', '.join(sorted(ALLOWED_STYLE_KEYS))}")
    require(expected_attributes is None or isinstance(expected_attributes, dict), "expected_attributes must be an object when supplied")
    changes: dict[str, dict[str, str | None]] = {}
    style: dict[str, str] = {}
    for declaration in element.get("style", "").split(";"):
        if ":" in declaration:
            key, value = declaration.split(":", 1)
            if key.strip():
                style[key.strip()] = value.strip()
    for key, raw_value in attributes.items():
        if isinstance(expected_attributes, dict) and key in expected_attributes:
            existing = style.get(key, element.get(key))
            require(existing == expected_attributes[key], f"{element.get('id')}: expected current {key}={expected_attributes[key]!r}, found {existing!r}")
        before = style.get(key, element.get(key))
        value = checked_style_value(key, raw_value)
        # Inline style takes precedence over presentation attributes and normal CSS
        # class rules, avoiding a reported colour change that renders unchanged.
        style[key] = value
        changes[key] = {"before": before, "after": value}
    if style:
        element.set("style", ";".join(f"{key}:{value}" for key, value in style.items()))
    require(local_name(element.tag) not in {"svg", "defs", "metadata", "script", "style"}, f"{element.get('id')}: style edits are not allowed on this document-level element")
    return changes


def paths_and_signatures(root: ET.Element) -> tuple[dict[tuple[int, ...], ET.Element], dict[tuple[int, ...], tuple[Any, ...]]]:
    paths: dict[tuple[int, ...], ET.Element] = {}

    def visit(element: ET.Element, path: tuple[int, ...]) -> None:
        paths[path] = element
        for index, child in enumerate(list(element)):
            visit(child, path + (index,))

    visit(root, ())
    signatures = {path: (element.tag, tuple(sorted(element.attrib.items())), element.text) for path, element in paths.items()}
    return paths, signatures


def is_under(path: tuple[int, ...], ancestors: list[tuple[int, ...]]) -> bool:
    return any(path[:len(prefix)] == prefix for prefix in ancestors)


def apply_edits(svg: Path, edits_path: Path, out_dir: Path, name: str, dpi: int) -> dict[str, Any]:
    require(re.fullmatch(r"[A-Za-z0-9_.-]+", name) is not None, "name must be a simple output basename")
    require(72 <= dpi <= 1200, "dpi must be between 72 and 1200")
    with edits_path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    require(isinstance(payload, dict), "edits JSON must be an object")
    edits = payload.get("edits")
    require(isinstance(edits, list) and edits, "edits must be a non-empty array")
    require(len(edits) <= 1000, "at most 1000 edits may be applied in one call")
    source_sha_before = sha256(svg)
    output_svg = out_dir / f"{name}.svg"
    require(svg.resolve() != output_svg.resolve(), "refusing to overwrite the input SVG; choose a different output name/directory")
    root = read_svg(svg)
    original_paths, original_signatures = paths_and_signatures(root)
    edited_paths: list[tuple[int, ...]] = []
    path_lookup = {element.get("id"): path for path, element in original_paths.items()}
    map_rows: list[dict[str, Any]] = []
    for index, edit in enumerate(edits):
        require(isinstance(edit, dict), f"edits[{index}] must be an object")
        element_id = str(edit.get("element_id", "")).strip()
        operation = str(edit.get("operation", "")).strip()
        require(operation in {"set_text", "set_style"}, f"edits[{index}].operation must be set_text or set_style")
        source = edit_source(edit.get("source"), index)
        target = find_by_id(root, element_id)
        before_text = element_text(target)
        changed_attributes: dict[str, dict[str, str | None]] = {}
        if operation == "set_text":
            before_text = set_text(target, edit.get("value"), edit.get("expected_text"), element_id)
        else:
            changed_attributes = set_style(target, edit.get("attributes"), edit.get("expected_attributes"))
        edited_paths.append(path_lookup[element_id])
        map_rows.append({
            "element_id": element_id, "operation": operation, "before_text": before_text,
            "after_text": element_text(target), "attributes_changed": json.dumps(changed_attributes, ensure_ascii=False, sort_keys=True),
            **{f"source_{key}": value for key, value in source.items()},
        })
    _, final_signatures = paths_and_signatures(root)
    changed = 0
    for path, signature in original_signatures.items():
        if is_under(path, edited_paths):
            continue
        require(path in final_signatures and signature == final_signatures[path], f"unchanged SVG element outside requested targets changed at {path}")
        changed += 1
    require(sha256(svg) == source_sha_before, "input SVG hash changed; refusing unverified output")
    out_dir.mkdir(parents=True, exist_ok=True)
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    ET.ElementTree(root).write(output_svg, encoding="utf-8", xml_declaration=True)
    map_path = out_dir / "edit_map.csv"
    with map_path.open("w", encoding="utf-8", newline="") as handle:
        fieldnames = ["element_id", "operation", "before_text", "after_text", "attributes_changed", "source_file", "source_locator", "source_quote"]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(map_rows)
    report_path = out_dir / "edit_report.json"
    report: dict[str, Any] = {
        "schema_version": "source-preserving-svg-edit/v1",
        "status": "edited_source_saved",
        "case_id": str(payload.get("case_id", "")).strip(),
        "source_svg": svg.name,
        "source_svg_sha256_before_and_after": source_sha_before,
        "edited_svg": output_svg.name,
        "edited_svg_sha256": sha256(output_svg),
        "edited_count": len(map_rows),
        "unchanged_elements_verified": changed,
        "requested_dpi": dpi,
        "warnings": [],
        "scope": "DOM-level preservation outside requested element subtrees and export checks only; source correctness and visual layout require separate Agent review.",
    }
    try:
        import cairosvg
        png_path = out_dir / f"{name}.png"
        cairosvg.svg2pdf(url=str(output_svg), write_to=str(out_dir / f"{name}.pdf"))
        # Scale the SVG's physical CSS-pixel raster to the requested DPI, including
        # intrinsic px-sized biological figures; dpi alone does not enlarge those.
        cairosvg.svg2png(url=str(output_svg), write_to=str(png_path), dpi=96, scale=dpi / 96)
    except ImportError as exc:
        report["status"] = "edited_source_only"
        report["warnings"] = ["PDF/PNG not rendered: install declared dependency cairosvg, then preview the preserved edited SVG."]
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise EditError("edited SVG and edit_map.csv were saved; PDF/PNG export requires cairosvg") from exc
    from PIL import Image
    png_path = out_dir / f"{name}.png"
    with Image.open(png_path) as image:
        image.save(png_path, format="PNG", dpi=(dpi, dpi))
    with Image.open(png_path) as image:
        report["png_pixels"] = list(image.size)
        report["png_dpi_metadata"] = list(image.info.get("dpi", ()))
    report["status"] = "edited_and_exported"
    report["exports"] = {filename: {"bytes": (out_dir / filename).stat().st_size, "sha256": sha256(out_dir / filename)} for filename in [output_svg.name, f"{name}.pdf", f"{name}.png", map_path.name]}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect-svg")
    inspect_parser.add_argument("--svg", type=Path, required=True)
    edit_parser = subparsers.add_parser("edit-svg")
    edit_parser.add_argument("--svg", type=Path, required=True)
    edit_parser.add_argument("--edits", type=Path, required=True)
    edit_parser.add_argument("--out", type=Path, required=True)
    edit_parser.add_argument("--name", default="figure_edited")
    edit_parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    try:
        report = inspect_svg(args.svg) if args.command == "inspect-svg" else apply_edits(args.svg, args.edits, args.out, args.name, args.dpi)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (EditError, json.JSONDecodeError, OSError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
