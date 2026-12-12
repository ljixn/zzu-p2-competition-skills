#!/usr/bin/env python3
"""Apply auditable, source-documented local edits to an existing SVG.

Source files must exist. The Agent—not a string-matching heuristic—must judge
whether each locator authorizes the semantic change. Numeric data changes belong
in a source-bound figure specification; arbitrary path-coordinate replacement
would bypass source-to-value validation and is intentionally unsupported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "source-preserving-svg-edit-plan/v1"
_ALLOWED_ATTRIBUTES = {
    "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-dasharray",
    "opacity", "fill-opacity", "stroke-opacity", "color", "font-family",
    "font-size", "font-style", "font-weight", "text-anchor",
}


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def source_anchor(value: Any, path: str) -> dict[str, str]:
    if not isinstance(value, dict) or not str(value.get("file", "")).strip() or not str(value.get("locator", "")).strip():
        raise ValueError(f"{path}: source.file and source.locator are required")
    result = {"file": str(value["file"]), "locator": str(value["locator"])}
    if value.get("quote"):
        result["quote"] = str(value["quote"])
    return result


def source_file_records(records: list[dict[str, Any]], base_dir: Path) -> None:
    """Resolve declared evidence paths; locator semantics remain an Agent duty."""
    for record in records:
        source = record["source"]
        raw_path = Path(source["file"]).expanduser()
        candidates = [raw_path] if raw_path.is_absolute() else [base_dir / raw_path, Path.cwd() / raw_path, Path("/input") / raw_path]
        matched = next((path.resolve() for path in candidates if path.is_file()), None)
        if matched is None:
            raise ValueError(f"Edit evidence file not found: {source['file']}")
        source["resolved_file"] = str(matched)
        source["evidence_scope"] = "File existence checked; authorization of the semantic edit requires Agent review of the locator and material"


def parse_document(path: Path) -> tuple[Any, Any]:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.fromstring(path.read_bytes(), parser=parser)
    if local_name(root.tag) != "svg":
        raise ValueError("Input is not an SVG document")
    # Maps are keyed only by unique IDs. Queries reject duplicate IDs explicitly.
    return root, ET.ElementTree(root)


def nodes_with_id(root: Any, element_id: str) -> list[Any]:
    return [element for element in root.iter() if element.get("id") == element_id]


def named_serializations(root: Any) -> dict[str, bytes]:
    result = {}
    for element in root.iter():
        element_id = element.get("id")
        if element_id:
            # Duplicate IDs are rejected before editing, so this cannot hide one.
            result[element_id] = ET.tostring(element, encoding="utf-8")
    return result


def one_text_node(target: Any) -> Any:
    candidates = [target] if local_name(target.tag) == "text" else [element for element in target.iter() if local_name(element.tag) == "text"]
    if len(candidates) != 1:
        raise ValueError("set_text requires a target containing exactly one text element")
    return candidates[0]


def old_text(target: Any) -> str:
    return "".join(one_text_node(target).itertext())


def replace_text(target: Any, value: str) -> None:
    text = one_text_node(target)
    # Only children of the intended text node are removed. This collapses
    # tspans while retaining the target text node and its typography attributes.
    for child in list(text):
        text.remove(child)
    text.text = value


def parse_style(target: Any) -> list[tuple[str, str]]:
    declarations = []
    for item in target.get("style", "").split(";"):
        if ":" in item:
            key, value = item.split(":", 1)
            declarations.append((key.strip(), value.strip()))
    return declarations


def set_style_property(target: Any, name: str, value: str) -> None:
    if name not in _ALLOWED_ATTRIBUTES:
        raise ValueError(f"Style property is outside the source-preserving allowlist: {name}")
    declarations = [(key, current) for key, current in parse_style(target) if key != name]
    declarations.append((name, value))
    target.set("style", "; ".join(f"{key}: {current}" for key, current in declarations))


def apply_plan(root: Any, plan: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, bytes], dict[str, bytes], set[str]]:
    if plan.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"schema_version must be {SCHEMA_VERSION}")
    edits = plan.get("edits")
    if not isinstance(edits, list) or not edits:
        raise ValueError("edits must be a non-empty array")
    if len({element.get("id") for element in root.iter() if element.get("id")}) != len([element for element in root.iter() if element.get("id")]):
        raise ValueError("Input SVG contains duplicate IDs; identify and repair the authoring workflow before local editing")
    before = named_serializations(root)
    parent_map = {child: parent for parent in root.iter() for child in parent}
    changed_targets: set[str] = set()
    records = []
    for index, edit in enumerate(edits):
        path = f"edits[{index}]"
        if not isinstance(edit, dict):
            raise ValueError(f"{path}: object required")
        selector = edit.get("selector")
        if not isinstance(selector, dict) or not isinstance(selector.get("id"), str) or not selector["id"]:
            raise ValueError(f"{path}.selector.id is required; text-only XPath replacement is not supported")
        matches = nodes_with_id(root, selector["id"])
        if len(matches) != 1:
            raise ValueError(f"{path}: selector must match exactly one ID, found {len(matches)}")
        target = matches[0]
        operation = edit.get("operation")
        if operation == "set_text":
            actual_old = old_text(target)
            new_value = edit.get("value")
            if not isinstance(new_value, str):
                raise ValueError(f"{path}.value: string required")
        elif operation == "set_attribute":
            name = edit.get("attribute")
            if name not in _ALLOWED_ATTRIBUTES:
                raise ValueError(f"{path}.attribute: not in allowlist")
            actual_old = target.get(name)
            new_value = edit.get("value")
            if not isinstance(new_value, str):
                raise ValueError(f"{path}.value: string required")
        elif operation == "set_style_property":
            name = edit.get("property")
            if name not in _ALLOWED_ATTRIBUTES:
                raise ValueError(f"{path}.property: not in allowlist")
            actual_old = dict(parse_style(target)).get(name)
            new_value = edit.get("value")
            if not isinstance(new_value, str):
                raise ValueError(f"{path}.value: string required")
        else:
            raise ValueError(f"{path}.operation: set_text, set_attribute or set_style_property required")
        if "expected_old" not in edit:
            raise ValueError(f"{path}.expected_old is required to reject stale plans")
        if edit["expected_old"] != actual_old:
            raise ValueError(f"{path}: stale target; expected {edit['expected_old']!r}, found {actual_old!r}")
        source = source_anchor(edit.get("source"), f"{path}.source")
        reason = str(edit.get("reason", "")).strip()
        if not reason:
            raise ValueError(f"{path}.reason: required")
        if operation == "set_text":
            replace_text(target, new_value)
        elif operation == "set_attribute":
            target.set(name, new_value)
        else:
            set_style_property(target, name, new_value)
        ancestor = target
        while ancestor is not None:
            if ancestor.get("id"):
                changed_targets.add(ancestor.get("id"))
            ancestor = parent_map.get(ancestor)
        record = {
            "operation": operation, "selector": selector, "expected_old": edit["expected_old"],
            "actual_old": actual_old, "new_value": new_value, "source": source, "reason": reason,
        }
        if operation == "set_attribute":
            record["attribute"] = name
        elif operation == "set_style_property":
            record["property"] = name
        records.append(record)
    after = named_serializations(root)
    return records, before, after, changed_targets


def inventory(svg_path: Path) -> dict[str, Any]:
    root, _ = parse_document(svg_path)
    elements = []
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        direct_text_nodes = [element] if local_name(element.tag) == "text" else [child for child in element if local_name(child.tag) == "text"]
        direct_text = " ".join("".join(text_node.itertext()).strip() for text_node in direct_text_nodes).strip()
        elements.append({
            "id": element_id, "tag": local_name(element.tag),
            "text": direct_text,
            "fill": element.get("fill"), "stroke": element.get("stroke"),
            "style": element.get("style"),
        })
    duplicate_ids = sorted({item["id"] for item in elements if sum(entry["id"] == item["id"] for entry in elements) > 1})
    return {
        "schema_version": "source-preserving-svg-inventory/v1", "source_svg": str(svg_path),
        "sha256": sha256_file(svg_path), "duplicate_ids": duplicate_ids, "elements": elements,
    }


def edit_svg(svg_path: Path, plan_path: Path, out_dir: Path, dpi: int) -> dict[str, Any]:
    if not 72 <= dpi <= 1200:
        raise ValueError("dpi must be between 72 and 1200")
    input_identity = svg_path.resolve()
    if input_identity in {(out_dir / "figure.svg").resolve(), (out_dir / "original.svg").resolve()}:
        raise ValueError("Input SVG must be outside the output directory's figure.svg/original.svg paths; no input bytes were changed")
    original_bytes = svg_path.read_bytes()
    original_hash = sha256_bytes(original_bytes)
    root, tree = parse_document(svg_path)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    case_id = str(plan.get("case_id", "")).strip()
    if not case_id:
        raise ValueError("plan.case_id is required")
    records, before, after, changed_targets = apply_plan(root, plan)
    source_file_records(records, plan_path.parent.resolve())
    unchanged = {element_id: before[element_id] == after.get(element_id) for element_id in before if element_id not in changed_targets}
    unexpected = [element_id for element_id, preserved in unchanged.items() if not preserved]
    if unexpected:
        raise ValueError(f"Unapproved named elements changed: {unexpected}")
    out_dir.mkdir(parents=True, exist_ok=True)
    original_copy = out_dir / "original.svg"
    original_copy.write_bytes(original_bytes)
    edited_path = out_dir / "figure.svg"
    try:
        ET.register_namespace("", "http://www.w3.org/2000/svg")
        ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
        tree.write(edited_path, encoding="utf-8", xml_declaration=True)
        if sha256_file(svg_path) != original_hash or sha256_file(original_copy) != original_hash:
            raise ValueError("Original SVG changed during editing or archival")
        try:
            import cairosvg
        except ImportError as exc:
            raise ValueError("SVG editing requires CairoSVG for actual PDF/PNG validation") from exc
        pdf_path, png_path = out_dir / "figure.pdf", out_dir / "figure.png"
        cairosvg.svg2pdf(url=str(edited_path), write_to=str(pdf_path))
        cairosvg.svg2png(url=str(edited_path), write_to=str(png_path), dpi=dpi)
        from PIL import Image
        with Image.open(png_path) as image:
            pixel_size = list(image.size)
            mode = image.mode
    except Exception:
        # Successful output must never be reported after rendering or checks fail.
        raise
    edited_root, _ = parse_document(edited_path)
    validation = {
        "schema_version": "source-preserving-svg-edit-validation/v1", "status": "passed",
        "case_id": case_id, "original_sha256": original_hash,
        "source_files_exist_checked": len({record["source"]["resolved_file"] for record in records}),
        "source_locator_semantics_review_required": True,
        "original_input_unchanged": True, "original_archive_matches_input": True,
        "requested_targets": sorted({record["selector"]["id"] for record in records}),
        "authorized_changed_named_ancestors": sorted(changed_targets - {record["selector"]["id"] for record in records}),
        "unchanged_named_elements_checked": len(unchanged),
        "unchanged_named_elements_passed": sum(unchanged.values()), "unexpected_changed_ids": unexpected,
        "editable_text_elements_after_edit": sum(local_name(element.tag) == "text" for element in edited_root.iter()),
        "scope": "Authorized local XML changes and true rendering; scientific meaning and visual review remain separate.",
    }
    (out_dir / "edit_validation.json").write_text(json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": "source-preserving-svg-change-manifest/v1", "case_id": case_id,
        "original_svg": "original.svg", "edited_svg": "figure.svg", "original_sha256": original_hash,
        "edited_sha256": sha256_file(edited_path), "changes": records,
        "data_edit_policy": "Numeric source changes must rebuild the source-bound figure; path coordinate editing is intentionally unsupported.",
        "change_manifest_sha256_note": "This file excludes its own hash to avoid recursive self-reference.",
    }
    manifest_path = out_dir / "change_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    outputs = [edited_path, pdf_path, png_path, original_copy, manifest_path]
    report = {
        "schema_version": "source-preserving-svg-technical-report/v1", "status": "exported",
        "case_id": case_id, "change_count": len(records), "unchanged_named_elements_checked": len(unchanged),
        "edit_validation_status": "passed", "png_pixels": pixel_size, "png_color_mode": mode, "requested_dpi": dpi,
        "outputs": {path.name: {"bytes": path.stat().st_size, "sha256": sha256_file(path)} for path in outputs},
        "technical_scope": "Source-preserving XML edit and export checks only; scientific semantics and visual quality need separate review.",
    }
    (out_dir / "technical_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect")
    inspect_parser.add_argument("--svg", type=Path, required=True)
    inspect_parser.add_argument("--out", type=Path)
    edit_parser = subparsers.add_parser("edit")
    edit_parser.add_argument("--input", type=Path, required=True)
    edit_parser.add_argument("--plan", type=Path, required=True)
    edit_parser.add_argument("--out", type=Path, required=True)
    edit_parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            report = inventory(args.svg)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        else:
            report = edit_svg(args.input, args.plan, args.out, args.dpi)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, ET.ParseError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
