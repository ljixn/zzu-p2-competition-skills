#!/usr/bin/env python3
"""Validate generic result.json contracts without assuming a hidden schema."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate(case_path: Path, result_path: Path, output_dir: Path) -> dict[str, Any]:
    case = json.loads(case_path.read_text(encoding="utf-8"))
    result = json.loads(result_path.read_text(encoding="utf-8"))
    require(isinstance(case, dict), "case.json must be an object")
    require(isinstance(result, dict), "result.json must be an object")
    require(result.get("case_id") == case.get("case_id"), "result.case_id does not match input case_id")
    contract = case.get("output_contract", case.get("output_contract_fields", {}))
    if isinstance(contract, dict):
        fields = contract.get("fields", [])
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    missing_fields = [str(field) for field in fields if str(field) not in result]
    require(not missing_fields, "missing output contract fields: " + ", ".join(missing_fields))
    for key in ("status", "uncertainty", "change_log"):
        require(bool(result.get(key)), f"result.{key} must be non-empty")
    artifacts = result.get("artifacts", result.get("outputs", {}))
    if isinstance(artifacts, dict):
        missing_paths = []
        for name, raw_path in artifacts.items():
            path = Path(str(raw_path))
            if not path.is_absolute():
                path = output_dir / path
            if not path.is_file():
                missing_paths.append(f"{name}: {path}")
        require(not missing_paths, "missing artifacts: " + "; ".join(missing_paths))
        hashes = result.get("hashes", {})
        mismatched = []
        if isinstance(hashes, dict):
            for name, expected in hashes.items():
                raw_path = artifacts.get(name)
                if raw_path is None:
                    continue
                path = Path(str(raw_path))
                if not path.is_absolute():
                    path = output_dir / path
                if path.is_file() and sha256(path) != str(expected):
                    mismatched.append(name)
        require(not mismatched, "hash mismatch: " + ", ".join(mismatched))
    return {
        "schema_version": "result-contract-validation/v1",
        "status": "valid",
        "case_id": result.get("case_id"),
        "contract_fields": [str(field) for field in fields],
        "artifact_count": len(artifacts) if isinstance(artifacts, dict) else 0,
        "scope": "Generic contract/path/hash checks; scientific fidelity and narrative quality require separate review.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(validate(args.case, args.result, args.output_dir), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
