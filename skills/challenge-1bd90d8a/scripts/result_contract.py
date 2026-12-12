#!/usr/bin/env python3
"""Validate a case-bound result against JSON-Schema-like output_contract."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool, "null": type(None),
}

_SUPPORTED_KEYWORDS = {
    "type", "properties", "fields", "required", "items", "enum", "const",
    "additionalProperties", "minItems", "maxItems", "minLength", "maxLength",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
    "title", "description", "examples", "default", "$schema",
}


def _json_equal(left: Any, right: Any) -> bool:
    """JSON-aware equality, notably keeping booleans distinct from numbers."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) == float(right)
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(_json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return set(left) == set(right) and all(_json_equal(left[key], right[key]) for key in left)
    return left == right


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"Non-standard non-finite JSON constant is not permitted: {token}")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)


def check_type(value: Any, expected: Any, path: str, errors: list[str]) -> None:
    alternatives = expected if isinstance(expected, list) else [expected]
    if not alternatives or any(not isinstance(item, str) for item in alternatives):
        errors.append(f"{path}: invalid contract type {expected!r}")
        return
    passed = []
    for name in alternatives:
        if name == "number":
            passed.append(isinstance(value, (int, float)) and not isinstance(value, bool))
        elif name == "integer":
            passed.append(isinstance(value, int) and not isinstance(value, bool))
        elif name in _TYPES:
            passed.append(isinstance(value, _TYPES[name]))
        else:
            errors.append(f"{path}: unsupported contract type {name!r}; do not infer compatibility")
            return
    if not any(passed):
        errors.append(f"{path}: expected {expected}, got {type(value).__name__}")


def validate_node(value: Any, schema: Any, path: str, errors: list[str]) -> None:
    if not isinstance(schema, dict):
        errors.append(f"{path}: contract node must be an object, got {type(schema).__name__}")
        return
    for keyword in schema:
        if keyword not in _SUPPORTED_KEYWORDS:
            errors.append(f"{path}: unsupported contract keyword {keyword!r}; exact validation is required, not silent acceptance")
    for keyword in ("minItems", "maxItems", "minLength", "maxLength"):
        if keyword in schema and (isinstance(schema[keyword], bool) or not isinstance(schema[keyword], int) or schema[keyword] < 0):
            errors.append(f"{path}: {keyword} must be a nonnegative integer")
    for keyword in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
        if keyword in schema and (isinstance(schema[keyword], bool) or not isinstance(schema[keyword], (int, float))):
            errors.append(f"{path}: {keyword} must be numeric")
    if schema.get("type") is not None:
        check_type(value, schema["type"], path, errors)
    if "enum" in schema:
        if not isinstance(schema["enum"], list):
            errors.append(f"{path}: enum must be an array")
        elif not any(_json_equal(value, candidate) for candidate in schema["enum"]):
            errors.append(f"{path}: value is outside enum")
    if schema.get("const", ...) is not ... and not _json_equal(value, schema["const"]):
        errors.append(f"{path}: value does not equal contract const")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        for keyword, valid in (
            ("minimum", lambda bound: value >= bound), ("maximum", lambda bound: value <= bound),
            ("exclusiveMinimum", lambda bound: value > bound), ("exclusiveMaximum", lambda bound: value < bound),
        ):
            if keyword in schema and isinstance(schema[keyword], (int, float)) and not isinstance(schema[keyword], bool) and not valid(schema[keyword]):
                errors.append(f"{path}: numeric value violates {keyword}={schema[keyword]}")
    if isinstance(value, dict):
        properties = schema.get("properties", schema.get("fields", {}))
        if not isinstance(properties, dict):
            errors.append(f"{path}: properties/fields must be an object")
            properties = {}
        required = schema.get("required", [])
        if isinstance(required, list):
            if any(not isinstance(name, str) for name in required):
                errors.append(f"{path}: required entries must be strings")
            for name in required:
                if isinstance(name, str) and name not in value:
                    errors.append(f"{path}.{name}: required field is missing")
        if required is not None and not isinstance(required, (list, bool)):
            errors.append(f"{path}: required must be an array in schema form, or a boolean in a field descriptor")
        for name, child in properties.items():
            if isinstance(child, dict) and child.get("required") is True and name not in value:
                errors.append(f"{path}.{name}: required field is missing")
            if name in value:
                if isinstance(child, str):
                    check_type(value[name], child, f"{path}.{name}", errors)
                else:
                    validate_node(value[name], child, f"{path}.{name}", errors)
        if schema.get("additionalProperties") is False:
            for name in value:
                if name not in properties:
                    errors.append(f"{path}.{name}: additional property is not permitted")
    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and not isinstance(schema.get("minItems"), bool) and len(value) < schema["minItems"]:
            errors.append(f"{path}: array has fewer than minItems={schema['minItems']}")
        if isinstance(schema.get("maxItems"), int) and not isinstance(schema.get("maxItems"), bool) and len(value) > schema["maxItems"]:
            errors.append(f"{path}: array exceeds maxItems={schema['maxItems']}")
        if schema.get("items") is not None:
            for index, item in enumerate(value):
                validate_node(item, schema["items"], f"{path}[{index}]", errors)
    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and not isinstance(schema.get("minLength"), bool) and len(value) < schema["minLength"]:
            errors.append(f"{path}: string is shorter than minLength={schema['minLength']}")
        if isinstance(schema.get("maxLength"), int) and not isinstance(schema.get("maxLength"), bool) and len(value) > schema["maxLength"]:
            errors.append(f"{path}: string exceeds maxLength={schema['maxLength']}")


def normalize_contract(contract: Any) -> dict[str, Any]:
    if not isinstance(contract, dict):
        raise ValueError("case.json must contain an object output_contract; no default schema is permissible")
    for key in ("schema", "json_schema"):
        if key in contract:
            if not isinstance(contract[key], dict):
                raise ValueError(f"output_contract.{key} must be an object")
            return contract[key]
    if any(key in contract for key in ("type", "properties", "fields", "required", "items")):
        return contract
    raise ValueError("Unrecognized output_contract; Agent must follow the actual contract instead of inventing fields")


def validate_result(case: dict[str, Any], result: Any) -> dict[str, Any]:
    if "case_id" not in case:
        raise ValueError("case.json lacks case_id")
    if not isinstance(result, dict):
        raise ValueError("result.json must contain an object")
    errors = []
    if result.get("case_id") != case["case_id"]:
        errors.append(f"case_id mismatch: expected {case['case_id']!r}, got {result.get('case_id')!r}")
    schema = normalize_contract(case.get("output_contract"))
    validate_node(result, schema, "$", errors)
    return {
        "schema_version": "dynamic-result-contract-validation/v1",
        "status": "passed" if not errors else "failed",
        "case_id": case["case_id"], "errors": errors,
        "scope": "Current case identity and the exposed output_contract structure only; no scientific semantics inferred.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        report = validate_result(case, result)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "passed" else 2
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        failure = {"status": "failed", "errors": [str(exc)]}
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
