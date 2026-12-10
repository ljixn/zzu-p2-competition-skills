#!/usr/bin/env python3
"""Inspect and source-preservingly edit SVG copies, then render real previews.

The edit ledger proves which XML operations were requested and which source
anchors were supplied. It does not certify biological correctness or visual
quality; the Agent must review those separately.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

os.environ.setdefault("SOURCE_DATE_EPOCH", "0")

SCHEMA_VERSION = "source-preserving-svg-edit/v1"
ALLOWED_ATTRIBUTES = {
    "transform", "fill", "stroke", "stroke-width", "opacity",
    "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry",
    "width", "height", "d", "points", "style", "class",
    "font-size", "font-family", "text-anchor",
}
LOG_FIELDS = [
    "operation_index", "element_id", "map_element_id", "operation", "field",
    "old_value", "new_value", "source_file", "source_locator", "source_quote",
]


class EditError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EditError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return "comment"
    return tag.rsplit("}", 1)[-1]


def parse_svg(path: Path) -> tuple[ET.ElementTree, ET.Element]:
    require(path.is_file(), f"SVG not found: {path}")
    for _, namespace in ET.iterparse(path, events=("start-ns",)):
        prefix, uri = namespace
        if prefix != "xml":
            ET.register_namespace(prefix, uri)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(path, parser=parser)
    root = tree.getroot()
    require(local_name(root.tag) == "svg", "input is not an SVG document")
    return tree, root


def find_id(root: ET.Element, element_id: str) -> ET.Element:
    matches = [el for el in root.iter() if el.get("id") == element_id]
    require(len(matches) == 1, f"element_id must match exactly one SVG element: {element_id!r}; matches={len(matches)}")
    return matches[0]


def direct_text_slots(text_element: ET.Element) -> list[ET.Element]:
    """Return editable direct-text slots without discarding empty tspans.

    Indentation-only text on the parent is formatting, not a visible segment.
    Empty tspans remain addressable so repeated edits can repopulate them.
    """
    tspans = [el for el in text_element.iter() if el is not text_element and local_name(el.tag) == "tspan"]
    slots: list[ET.Element] = []
    if not tspans or (text_element.text is not None and text_element.text.strip()):
        slots.append(text_element)
    slots.extend(tspans)
    return slots


def source_anchor(value: Any, path: str) -> dict[str, str]:
    require(isinstance(value, dict), f"{path}: source object required")
    file_value = str(value.get("file", "")).strip()
    locator = str(value.get("locator", "")).strip()
    quote = str(value.get("quote", "")).strip()
    require(bool(file_value), f"{path}.file: required")
    require(bool(locator), f"{path}.locator: required")
    result = {"file": file_value, "locator": locator}
    if quote:
        result["quote"] = quote
    return result


def finite_number(value: Any, path: str) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool), f"{path}: number required")
    result = float(value)
    require(math.isfinite(result), f"{path}: finite number required")
    return result


def log_row(index: int, operation: dict[str, Any], field: str, old: Any, new: Any) -> dict[str, Any]:
    source = operation["source"]
    return {
        "operation_index": index,
        "element_id": operation["element_id"],
        "map_element_id": operation.get("map_element_id", ""),
        "operation": operation["op"],
        "field": field,
        "old_value": "" if old is None else str(old),
        "new_value": "" if new is None else str(new),
        "source_file": source["file"],
        "source_locator": source["locator"],
        "source_quote": source.get("quote", ""),
    }


def normalize_edits(raw: Any) -> tuple[str, list[dict[str, Any]]]:
    require(isinstance(raw, dict), "edit file must be a JSON object")
    require(raw.get("schema_version") == SCHEMA_VERSION, f"schema_version must be {SCHEMA_VERSION}")
    case_id = str(raw.get("case_id", "")).strip()
    require(bool(case_id), "case_id: required")
    edits = raw.get("edits")
    require(isinstance(edits, list) and edits, "edits: non-empty array required")
    normalized: list[dict[str, Any]] = []
    for index, value in enumerate(edits, start=1):
        path = f"edits[{index}]"
        require(isinstance(value, dict), f"{path}: object required")
        op = str(value.get("op", "")).strip()
        require(op in {"set_text", "set_attr", "translate"}, f"{path}.op: expected set_text, set_attr or translate")
        element_id = str(value.get("element_id", "")).strip()
        require(bool(element_id), f"{path}.element_id: required")
        item = dict(value)
        item["op"] = op
        item["element_id"] = element_id
        item["source"] = source_anchor(value.get("source"), f"{path}.source")
        normalized.append(item)
    return case_id, normalized


def apply_edits(root: ET.Element, edits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, operation in enumerate(edits, start=1):
        path = f"edits[{index}]"
        target = find_id(root, operation["element_id"])
        op = operation["op"]
        if op == "set_text":
            text_elements = [el for el in target.iter() if local_name(el.tag) == "text"]
            require(len(text_elements) == 1, f"{path}: target must contain exactly one text element; found {len(text_elements)}")
            text_element = text_elements[0]
            old = "".join(text_element.itertext())
            require(isinstance(operation.get("expected_old"), str), f"{path}.expected_old: exact current text required")
            require(old == operation["expected_old"], f"{path}: stale target text; expected {operation['expected_old']!r}, found {old!r}")
            new = operation.get("new_text")
            require(isinstance(new, (str, list)), f"{path}.new_text: non-empty string or per-segment string array required")
            slots = direct_text_slots(text_element)
            require(bool(slots), f"{path}: no editable text slots found")
            if isinstance(new, list):
                require(all(isinstance(value, str) for value in new), f"{path}.new_text: every segment must be a string")
                require(len(new) == len(slots), f"{path}.new_text: expected {len(slots)} segments from the current text/tspan slots, found {len(new)}")
                values = new
            elif len(slots) == 1:
                values = [new]
            elif "\n" in new:
                values = new.splitlines()
                require(len(values) == len(slots), f"{path}.new_text: expected {len(slots)} lines for the current text/tspan slots, found {len(values)}; use a per-segment array for explicit mapping")
            else:
                # A legacy single-string edit replaces the complete visible label.
                # Keep every tspan and its geometry/style, but clear later slots so
                # their old text does not remain unintentionally.
                values = [new] + [""] * (len(slots) - 1)
            require(any(value.strip() for value in values), f"{path}.new_text: at least one non-empty segment required")
            for slot, value in zip(slots, values, strict=True):
                slot.text = value
            log_new = new if isinstance(new, str) else json.dumps(new, ensure_ascii=False)
            rows.append(log_row(index, operation, "text", old, log_new))
        elif op == "set_attr":
            attribute = str(operation.get("attribute", "")).strip()
            require(attribute in ALLOWED_ATTRIBUTES, f"{path}.attribute: unsupported or unsafe attribute {attribute!r}")
            require("expected_old" in operation, f"{path}.expected_old: required; use null only when the attribute must be absent")
            expected = operation["expected_old"]
            require(expected is None or isinstance(expected, str), f"{path}.expected_old: string or null required")
            old = target.get(attribute)
            require(old == expected, f"{path}: stale {attribute}; expected {expected!r}, found {old!r}")
            new = operation.get("new_value")
            require(isinstance(new, str), f"{path}.new_value: string required")
            target.set(attribute, new)
            rows.append(log_row(index, operation, attribute, old, new))
        else:
            dx = finite_number(operation.get("dx"), f"{path}.dx")
            dy = finite_number(operation.get("dy"), f"{path}.dy")
            require("expected_old" in operation, f"{path}.expected_old: required; use null when transform must be absent")
            expected = operation["expected_old"]
            require(expected is None or isinstance(expected, str), f"{path}.expected_old: string or null required")
            old = target.get("transform")
            require(old == expected, f"{path}: stale transform; expected {expected!r}, found {old!r}")
            translation = f"translate({dx:.12g} {dy:.12g})"
            new = f"{translation} {old}" if old else translation
            target.set("transform", new)
            rows.append(log_row(index, operation, "transform", old, new))
    return rows


def update_element_map(source_path: Path, edits: list[dict[str, Any]], output_path: Path) -> None:
    with source_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    require("element_id" in fieldnames, "element map requires an element_id column")
    for index, operation in enumerate(edits, start=1):
        map_id = str(operation.get("map_element_id", "")).strip()
        if not map_id:
            continue
        matches = [row for row in rows if row.get("element_id") == map_id]
        require(len(matches) == 1, f"edits[{index}].map_element_id must match one map row: {map_id!r}")
        row = matches[0]
        source = operation["source"]
        for field, value in [("source_file", source["file"]), ("source_locator", source["locator"]), ("source_quote", source.get("quote", ""))]:
            require(field in fieldnames, f"element map lacks required column {field}")
            row[field] = value
        if operation["op"] == "set_text":
            require("label" in fieldnames, "element map lacks label column")
            new_text = operation["new_text"]
            row["label"] = new_text if isinstance(new_text, str) else "".join(new_text)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def inspect_svg(svg_path: Path) -> dict[str, Any]:
    _, root = parse_svg(svg_path)
    elements = []
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        text_elements = [el for el in element.iter() if local_name(el.tag) == "text"]
        text_values = ["".join(el.itertext()) for el in text_elements]
        text_segments = [[{
            "tag": local_name(slot.tag),
            "id": slot.get("id"),
            "text": slot.text or "",
        } for slot in direct_text_slots(text_element)] for text_element in text_elements]
        elements.append({
            "element_id": element_id,
            "tag": local_name(element.tag),
            "text": text_values if text_values else None,
            "text_segments": text_segments if text_segments else None,
            "transform": element.get("transform"),
        })
    return {
        "schema_version": "svg-element-inventory/v1",
        "source_svg": svg_path.name,
        "sha256": sha256(svg_path),
        "element_count": sum(1 for _ in root.iter()),
        "identified_elements": elements,
    }


def output_metadata(paths: list[Path]) -> dict[str, Any]:
    return {
        path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)}
        for path in paths if path.is_file()
    }


def edit_svg(svg_path: Path, edits_path: Path, out_dir: Path, dpi: int, element_map: Path | None) -> dict[str, Any]:
    require(72 <= dpi <= 1200, "dpi must be between 72 and 1200")
    original_hash = sha256(svg_path)
    tree, root = parse_svg(svg_path)
    before_ids = [el.get("id") for el in root.iter() if el.get("id")]
    before_count = sum(1 for _ in root.iter())
    with edits_path.open(encoding="utf-8") as handle:
        case_id, edits = normalize_edits(json.load(handle))
    rows = apply_edits(root, edits)
    after_ids = [el.get("id") for el in root.iter() if el.get("id")]
    after_count = sum(1 for _ in root.iter())
    require(before_ids == after_ids and before_count == after_count, "edit operations must preserve SVG element IDs and counts")

    require(out_dir.resolve() != svg_path.parent.resolve(), "output directory must differ from the source SVG directory")
    if out_dir.exists():
        require(out_dir.is_dir() and not any(out_dir.iterdir()), "output directory must be new or empty so stale success files cannot be reused")
    out_dir.mkdir(parents=True, exist_ok=True)
    original_path = out_dir / "source_original.svg"
    edited_path = out_dir / "figure.svg"
    require(svg_path.resolve() not in {original_path.resolve(), edited_path.resolve()}, "refusing to overwrite the input SVG")
    shutil.copyfile(svg_path, original_path)
    tree.write(edited_path, encoding="utf-8", xml_declaration=True)
    log_path = out_dir / "change_log.csv"
    with log_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    map_path = out_dir / "element_map.csv"
    if element_map is not None:
        require(element_map.is_file(), f"element map not found: {element_map}")
        update_element_map(element_map, edits, map_path)

    pdf_path = out_dir / "figure.pdf"
    png_path = out_dir / "figure.png"
    artifacts = [original_path, edited_path, log_path, pdf_path, png_path]
    if element_map is not None:
        artifacts.append(map_path)
    try:
        import cairosvg
        cairosvg.svg2pdf(url=str(edited_path), write_to=str(pdf_path))
        cairosvg.svg2png(url=str(edited_path), write_to=str(png_path), dpi=dpi)
        from PIL import Image
        with Image.open(png_path) as image:
            pixels = list(image.size)
    except Exception as exc:
        report = {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "status": "partial",
            "error": f"SVG edited but preview export failed: {exc}",
            "source_original_sha256": original_hash,
            "edited_svg_sha256": sha256(edited_path),
            "outputs": output_metadata(artifacts),
        }
        (out_dir / "edit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise EditError(report["error"]) from exc

    report = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": "edited_and_exported",
        "source_original_sha256": original_hash,
        "source_copy_sha256": sha256(original_path),
        "edited_svg_sha256": sha256(edited_path),
        "operations_applied": len(rows),
        "element_count_before": before_count,
        "element_count_after": after_count,
        "element_ids_preserved": before_ids == after_ids,
        "editable_text_elements": sum(1 for el in root.iter() if local_name(el.tag) == "text"),
        "requested_dpi": dpi,
        "png_pixels": pixels,
        "outputs": output_metadata(artifacts),
        "technical_scope": "Target matching, source-copy preservation, edit ledger and exports only; biological semantics and rendered visual quality require separate Agent review.",
    }
    (out_dir / "edit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inspect_parser = sub.add_parser("inspect")
    inspect_parser.add_argument("--svg", type=Path, required=True)
    inspect_parser.add_argument("--out", type=Path)
    edit_parser = sub.add_parser("edit")
    edit_parser.add_argument("--svg", type=Path, required=True)
    edit_parser.add_argument("--edits", type=Path, required=True)
    edit_parser.add_argument("--out", type=Path, required=True)
    edit_parser.add_argument("--element-map", type=Path)
    edit_parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            report = inspect_svg(args.svg)
            text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(text, encoding="utf-8")
        else:
            report = edit_svg(args.svg, args.edits, args.out, args.dpi, args.element_map)
            text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        print(text, end="")
        return 0
    except (EditError, json.JSONDecodeError, OSError, ET.ParseError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
