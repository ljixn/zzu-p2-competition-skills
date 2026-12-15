#!/usr/bin/env python3
"""Source-bound evidence audit for scientific figure specifications."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def parse_csv_locator(locator: str, fields: list[str], row_count: int) -> tuple[bool, str]:
    row_match = re.search(
        r"rows?\s*([0-9]+)(?:\s*[-–—]\s*([0-9]+))?",
        locator,
        re.IGNORECASE,
    )
    if row_match:
        first = int(row_match.group(1))
        last = int(row_match.group(2) or row_match.group(1))
        if not (0 < first <= row_count + 1 and 0 < last <= row_count and first <= last):
            return False, f"row range {first}-{last} exceeds data rows {row_count}"
    column_match = re.search(
        r"columns?\s+([A-Za-z_][A-Za-z0-9_ ,\t]+)",
        locator,
        re.IGNORECASE,
    )
    if column_match:
        requested = [
            item.strip() for item in column_match.group(1).split(",") if item.strip()
        ]
        normalized_fields = [field.strip().lower() for field in fields]
        missing = [column for column in requested if column.lower() not in normalized_fields]
        if missing:
            return False, "missing columns: " + ", ".join(missing)
    return True, ""


def pdf_text(path: Path) -> list[str]:
    executable = None
    for candidate in ("pdftotext",):
        result = subprocess.run(["where", candidate], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            executable = result.stdout.strip().splitlines()[0]
            break
    if executable is None:
        raise RuntimeError("pdftotext is unavailable for source proof extraction")
    result = subprocess.run([executable, "-layout", str(path), "-"], capture_output=True, text=True, timeout=240)
    if result.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {result.stderr.strip()[:400]}")
    pages = result.stdout.split("\f")
    return [page.strip() for page in pages if page.strip()]


def collect_sources(spec: dict[str, Any], base_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    def add(element_id: str, element_type: str, label: str, source: dict[str, Any]) -> None:
        raw_file = str(source.get("file", "")).strip()
        if not raw_file:
            return
        path = Path(raw_file)
        if not path.is_absolute():
            path = base_dir / path
        records.append({
            "element_id": element_id,
            "element_type": element_type,
            "label": str(label),
            "source_path": str(path),
            "source_locator": str(source.get("locator", "")).strip(),
            "source_quote": str(source.get("quote", "")).strip(),
        })

    for panel in spec.get("panels", []):
        if panel.get("kind") == "diagram":
            for key, prefix in (("groups", "group"), ("nodes", "node"), ("edges", "edge")):
                for item in panel.get(key, []):
                    add(f"{prefix}-{panel['id']}-{item['id']}", prefix, item.get("label", item.get("id", "")), item.get("source", {}))
        elif panel.get("kind") == "chart":
            chart = panel.get("chart", {})
            for index, series in enumerate(chart.get("series", [])):
                add(f"panel-{panel['id']}-series-{index}", "series", series.get("name", ""), series.get("source", {}))
        elif panel.get("kind") == "text":
            add(f"panel-text-{panel['id']}", "text", panel.get("title", ""), panel.get("source", {}))
    for key, prefix in (("groups", "group"), ("nodes", "node"), ("edges", "edge")):
        for item in spec.get(key, []):
            add(f"{prefix}-{item['id']}", prefix, item.get("label", item.get("id", "")), item.get("source", {}))
    chart = spec.get("chart")
    if isinstance(chart, dict):
        for index, series in enumerate(chart.get("series", [])):
            add(f"series-{index}", "series", series.get("name", ""), series.get("source", {}))
    return records


def audit(spec_path: Path, out_dir: Path) -> dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    base_dir = spec_path.resolve().parent
    records = collect_sources(spec, base_dir)
    findings: list[dict[str, Any]] = []
    source_cache: dict[Path, Any] = {}
    for record in records:
        path = Path(record["source_path"])
        if not path.is_file():
            findings.append({**record, "level": "blocking", "check": "source_exists", "result": "missing"})
            continue
        if path not in source_cache:
            source_cache[path] = pdf_text(path) if path.suffix.lower() == ".pdf" else load_csv(path) if path.suffix.lower() == ".csv" else path.read_text(encoding="utf-8", errors="replace")
        content = source_cache[path]
        quote = record["source_quote"]
        locator = record["source_locator"]
        matched = True
        if path.suffix.lower() == ".pdf":
            pages = content
            page_match = re.search(r"(?:page|p\.)\s*(\d+)", locator, re.IGNORECASE)
            if quote:
                search_pages = [pages[int(page_match.group(1)) - 1]] if page_match and 0 < int(page_match.group(1)) <= len(pages) else pages
                matched = any(quote.strip() in page for page in search_pages)
            elif page_match and not (0 < int(page_match.group(1)) <= len(pages)):
                matched = False
        elif path.suffix.lower() == ".csv":
            fields, rows = content
            matched, locator_detail = parse_csv_locator(locator, fields, len(rows))
        else:
            matched = not quote or quote.strip() in str(content)
        if not matched:
            detail = locals().get("locator_detail", "")
            findings.append({**record, "level": "warning", "check": "source_locator", "result": "not_found", "detail": detail})
    report = {
        "schema_version": "scientific-figure-proof/v1",
        "status": "failed" if any(f["level"] == "blocking" for f in findings) else ("needs_review" if findings else "passed"),
        "source_count": len(source_cache),
        "record_count": len(records),
        "sources": [
            {"path": str(path), "sha256": sha256(path), "type": "pdf" if path.suffix.lower() == ".pdf" else "csv" if path.suffix.lower() == ".csv" else "text"}
            for path in sorted(source_cache)
        ],
        "findings": findings,
        "scope": "Deterministic file, quote, row, and column checks. Scientific meaning and visual quality require separate review.",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "evidence_index.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.spec, args.out), ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
