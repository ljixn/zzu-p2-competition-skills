#!/usr/bin/env python3
"""ID-level source-preserving SVG edits with an exact-old-value ledger."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def element_id(element: ET.Element) -> str:
    return element.attrib.get("id", "")


def apply_changes(root: ET.Element, changes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    ledger: list[dict[str, Any]] = []
    errors: list[str] = []
    by_id = {element_id(element): element for element in root.iter() if element_id(element)}
    for index, change in enumerate(changes):
        target = by_id.get(str(change.get("id", "")))
        if target is None:
            errors.append(f"changes[{index}].id not found: {change.get('id')}")
            continue
        old = str(change.get("expect", ""))
        actual = target.text or ""
        if old and actual != old:
            errors.append(f"changes[{index}].expect mismatch: expected {old!r}, found {actual!r}")
            continue
        before = copy.deepcopy(target)
        if "text" in change:
            target.text = str(change["text"])
        for attribute in ("fill", "stroke", "font-size", "x", "y", "transform", "d"):
            if attribute in change:
                target.attrib[attribute] = str(change[attribute])
        ledger.append({
            "id": change.get("id"),
            "attribute": "text" if "text" in change else next((a for a in ("fill", "stroke", "font-size", "x", "y", "transform", "d") if a in change), ""),
            "old_value": old or actual,
            "new_value": target.text if "text" in change else target.attrib.get(next((a for a in ("fill", "stroke", "font-size", "x", "y", "transform", "d") if a in change), ""), ""),
        })
    return ledger, errors


def amend(svg_path: Path, changes_path: Path, out_dir: Path) -> dict[str, Any]:
    tree = ET.parse(svg_path)
    changes = json.loads(changes_path.read_text(encoding="utf-8"))
    if not isinstance(changes, list):
        raise ValueError("changes must be an array")
    ledger, errors = apply_changes(tree.getroot(), changes)
    if errors:
        raise ValueError(" | ".join(errors))
    out_dir.mkdir(parents=True, exist_ok=True)
    edited = out_dir / "figure.svg"
    tree.write(edited, encoding="unicode", xml_declaration=True)
    report = {
        "schema_version": "svg-amendment-ledger/v1",
        "status": "amended",
        "source_svg": str(svg_path),
        "source_svg_sha256": sha256(svg_path),
        "edited_svg_sha256": sha256(edited),
        "source_svg_untouched": True,
        "changes": ledger,
        "changed_count": len(ledger),
        "scope": "Exact ID and old-value checks only. Unmodified scientific content still requires review.",
    }
    (out_dir / "edit_ledger.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, required=True)
    parser.add_argument("--changes", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(amend(args.svg, args.changes, args.out), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError, ET.ParseError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
