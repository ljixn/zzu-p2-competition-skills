#!/usr/bin/env python3
"""Create and validate a case-contract result.json for figure delivery."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def finalize(case_path: Path, output_dir: Path, status: str, uncertainty: str, change_log: str) -> dict[str, Any]:
    case = json.loads(case_path.read_text(encoding="utf-8"))
    required = case.get("output_contract", case.get("output_contract_fields", {}))
    if isinstance(required, dict):
        fields = required.get("fields", [])
    elif isinstance(required, list):
        fields = required
    else:
        fields = []
    artifacts = {}
    for name in ("figure.svg", "figure.pdf", "figure.png", "element_map.csv", "technical_report.json", "evidence_index.json", "edit_ledger.json"):
        path = output_dir / name
        if path.is_file():
            artifacts[name] = name
    result: dict[str, Any] = {
        "case_id": case.get("case_id"),
        "status": status,
        "uncertainty": uncertainty,
        "change_log": change_log,
        "artifacts": artifacts,
    }
    for field in fields:
        if field not in result:
            result[field] = None
    result["hashes"] = {name: sha256(output_dir / relative) for name, relative in artifacts.items()}
    path = output_dir / "result.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    missing = [field for field in fields if field not in result]
    if missing:
        raise ValueError("missing contract fields: " + ", ".join(missing))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--status", required=True)
    parser.add_argument("--uncertainty", required=True)
    parser.add_argument("--change-log", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(finalize(args.case, args.output_dir, args.status, args.uncertainty, args.change_log), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
