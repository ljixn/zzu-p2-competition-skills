#!/usr/bin/env python3
"""Read tabular sources and bind chart specifications to exact cells.

Only values explicitly selected by a binding are read. Statistical analysis,
unit conversion, and error-bar interpretation are deliberately not inferred.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any


class SourceBindingError(ValueError):
    """A source file, sheet, column, or cell cannot support the requested binding."""


_MISSING = {"", "na", "n/a", "nan", "null", "none"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_source(file_value: str, base_dir: Path) -> Path:
    path = Path(file_value).expanduser()
    candidates = [path] if path.is_absolute() else [base_dir / path, Path.cwd() / path, Path("/input") / path]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise SourceBindingError(f"Source file not found: {file_value}")


def column_letter(number: int) -> str:
    if number < 1:
        raise ValueError("Column numbers are one-based")
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _headers(values: list[Any], row_number: int) -> list[str]:
    headers = ["" if value is None else str(value).strip() for value in values]
    while headers and not headers[-1]:
        headers.pop()
    if not headers or any(not value for value in headers):
        raise SourceBindingError(f"Header row {row_number} must contain non-empty names for every used column")
    if len(headers) != len(set(headers)):
        raise SourceBindingError(f"Header row {row_number} contains duplicate column names")
    return headers


class TableSource:
    """A table with stable physical row numbers and spreadsheet cell addresses."""

    def __init__(self, path: Path, sheet: str | None = None, header_row: int = 1):
        if header_row < 1:
            raise SourceBindingError("header_row must be positive")
        self.path = path
        self.header_row = header_row
        suffix = path.suffix.lower()
        if suffix not in {".csv", ".tsv", ".txt", ".xlsx"}:
            raise SourceBindingError(f"Unsupported tabular source extension: {suffix or '(none)'}")
        if suffix == ".xlsx":
            try:
                from openpyxl import load_workbook
            except ImportError as exc:
                raise SourceBindingError("XLSX binding requires openpyxl") from exc
            workbook = load_workbook(path, read_only=True, data_only=True)
            try:
                if sheet is None:
                    if len(workbook.sheetnames) != 1:
                        raise SourceBindingError("sheet is required for a workbook with multiple sheets")
                    sheet = workbook.sheetnames[0]
                if sheet not in workbook.sheetnames:
                    raise SourceBindingError(f"Worksheet not found: {sheet}")
                worksheet = workbook[sheet]
                self.sheet = sheet
                raw_rows = [list(row) for row in worksheet.iter_rows(values_only=True)]
            finally:
                workbook.close()
            self.format = "xlsx"
        else:
            if sheet is not None:
                raise SourceBindingError("sheet is only valid for XLSX sources")
            self.sheet = None
            delimiter = "\t" if suffix == ".tsv" else ","
            try:
                with path.open(encoding="utf-8-sig", newline="") as handle:
                    raw_rows = [list(row) for row in csv.reader(handle, delimiter=delimiter)]
            except UnicodeDecodeError as exc:
                raise SourceBindingError(f"Tabular source must be UTF-8: {path}") from exc
            self.format = "delimited"
        if len(raw_rows) < header_row:
            raise SourceBindingError(f"Header row {header_row} is absent from {path}")
        self.headers = _headers(raw_rows[header_row - 1], header_row)
        self.raw_rows = raw_rows
        self.column_index = {name: index for index, name in enumerate(self.headers)}

    def cell(self, row_number: int, column: str) -> tuple[Any, str]:
        if column not in self.column_index:
            raise SourceBindingError(f"Column {column!r} not found in {self.path}; available: {self.headers}")
        if row_number <= self.header_row or row_number > len(self.raw_rows):
            raise SourceBindingError(f"Data row {row_number} is outside the source table")
        index = self.column_index[column]
        row = self.raw_rows[row_number - 1]
        value = row[index] if index < len(row) else None
        return value, f"{column_letter(index + 1)}{row_number}"

    def rows(self) -> list[int]:
        last = len(self.raw_rows)
        return list(range(self.header_row + 1, last + 1))

    def anchor(self, row_number: int, column: str, *, raw_value: Any = ...) -> dict[str, Any]:
        stored, address = self.cell(row_number, column)
        result: dict[str, Any] = {
            "file": str(self.path),
            "locator": (f"sheet {self.sheet}; " if self.sheet else "") + f"cell {address}; column {column}",
            "cell": address,
            "column": column,
            "header_row": self.header_row,
            "raw_value": stored if raw_value is ... else raw_value,
        }
        if self.sheet:
            result["sheet"] = self.sheet
        return result

    def manifest(self) -> dict[str, Any]:
        return {
            "file": str(self.path),
            "sha256": _sha256(self.path),
            "format": self.format,
            "sheet": self.sheet,
            "header_row": self.header_row,
            "columns": self.headers,
            "value_mode": "cached cell values; formulas are not recalculated" if self.format == "xlsx" else "literal delimited cells",
        }


def numeric(value: Any, label: str, missing_tokens: list[str] | None = None) -> float | int | None:
    """Return a finite number, preserving integers and explicit missing values."""
    tokens = _MISSING if missing_tokens is None else {str(item).strip().lower() for item in missing_tokens}
    if value is None or (isinstance(value, str) and value.strip().lower() in tokens):
        return None
    if isinstance(value, bool):
        raise SourceBindingError(f"{label}: booleans are not scientific measurements")
    if isinstance(value, str):
        value = value.strip()
        try:
            value = float(value)
        except ValueError as exc:
            raise SourceBindingError(f"{label}: expected a bare finite number, got {value!r}; units must be mapped separately") from exc
    if not isinstance(value, (int, float)):
        raise SourceBindingError(f"{label}: expected numeric cell content, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise SourceBindingError(f"{label}: values must be finite or explicitly missing")
    return value if isinstance(value, int) else result


def category(value: Any, label: str) -> str | None:
    if value is None or (isinstance(value, str) and value.strip().lower() in _MISSING):
        return None
    return str(value).strip()


def _table(chart: dict[str, Any], base_dir: Path) -> tuple[TableSource | None, list[int]]:
    binding = chart.get("data_source")
    if binding is None:
        return None, []
    if not isinstance(binding, dict) or not isinstance(binding.get("file"), str):
        raise SourceBindingError("data_source.file is required when table binding is used")
    table = TableSource(resolve_source(binding["file"], base_dir), binding.get("sheet"), int(binding.get("header_row", 1)))
    selected = binding.get("rows", table.rows())
    if not isinstance(selected, list) or not selected or any(isinstance(row, bool) or not isinstance(row, int) for row in selected):
        raise SourceBindingError("data_source.rows must be a non-empty array of physical row numbers")
    if len(selected) != len(set(selected)):
        raise SourceBindingError("data_source.rows contains duplicates")
    return table, selected


def _series_source(series: dict[str, Any], table: TableSource, columns: list[str]) -> dict[str, Any]:
    return {
        "file": str(table.path),
        "locator": (f"sheet {table.sheet}; " if table.sheet else "") + "columns " + ", ".join(columns),
    }


def _anchors_with_values(table: TableSource, rows: list[int], column: str, values: list[Any]) -> list[dict[str, Any]]:
    anchors = [table.anchor(row, column) for row in rows]
    for anchor, value in zip(anchors, values):
        anchor["normalized_value"] = value
    return anchors


def _bind_numeric_column(table: TableSource, rows: list[int], column: str, missing_tokens: list[str] | None) -> tuple[list[Any], list[dict[str, Any]]]:
    values = [numeric(table.cell(row, column)[0], f"{table.path.name}:{column}{row}", missing_tokens) for row in rows]
    return values, _anchors_with_values(table, rows, column, values)


def _bind_chart(chart: dict[str, Any], base_dir: Path, manifests: list[dict[str, Any]]) -> dict[str, Any]:
    chart = deepcopy(chart)
    table, rows = _table(chart, base_dir)
    if table is None:
        binding_keys = {"x_column", "matrix_columns"} | {key for series in chart.get("series", []) for key in series if key.endswith("_column") or key == "summary_columns"}
        if binding_keys:
            raise SourceBindingError(f"Column bindings require data_source; found {sorted(binding_keys)}")
        return chart
    manifests.append(table.manifest())
    missing_tokens = chart.get("data_source", {}).get("missing_tokens")

    if chart.get("type") == "heatmap" and chart.get("matrix_columns") is not None:
        columns = chart["matrix_columns"]
        if not isinstance(columns, list) or not columns or any(not isinstance(column, str) for column in columns):
            raise SourceBindingError("heatmap matrix_columns must be a non-empty string array")
        chart["x"] = chart.get("x", columns)
        if len(chart["x"]) != len(columns):
            raise SourceBindingError("heatmap x labels must match matrix_columns")
        if chart.get("y_column"):
            chart["y"] = [category(table.cell(row, chart["y_column"])[0], f"heatmap row {row}") for row in rows]
        if not isinstance(chart.get("y"), list) or len(chart["y"]) != len(rows):
            raise SourceBindingError("heatmap requires y labels matching the selected source rows")
        chart["matrix"] = []
        chart["cell_sources"] = []
        for row in rows:
            values = [numeric(table.cell(row, column)[0], f"heatmap {row}/{column}", missing_tokens) for column in columns]
            chart["matrix"].append(values)
            chart["cell_sources"].append([table.anchor(row, column) for column in columns])
        for row_values, row_sources in zip(chart["matrix"], chart["cell_sources"]):
            for value, cell_anchor in zip(row_values, row_sources):
                cell_anchor["normalized_value"] = value
        chart["source"] = _series_source(chart, table, columns)
        return chart

    if chart.get("x_column"):
        values = [category(table.cell(row, chart["x_column"])[0], f"x label row {row}") for row in rows]
        if any(value is None for value in values):
            raise SourceBindingError("Category labels cannot be missing")
        chart["x"] = values
        chart["x_sources"] = _anchors_with_values(table, rows, chart["x_column"], values)

    bound_series = []
    for index, series in enumerate(chart.get("series", [])):
        series = deepcopy(series)
        chart_type = chart.get("type")
        if chart_type == "heatmap":
            raise SourceBindingError("heatmap uses matrix_columns, not series bindings")
        if chart_type == "boxplot" and series.get("summary_columns") is not None:
            summary_columns = series["summary_columns"]
            required = {"min", "q1", "median", "q3", "max"}
            if not isinstance(summary_columns, dict) or set(summary_columns) != required:
                raise SourceBindingError(f"summary_columns must contain exactly {sorted(required)}")
            if len(rows) != 1:
                raise SourceBindingError("A precomputed boxplot summary requires exactly one source row per series")
            summary = {}
            summary_sources = {}
            for statistic, column in summary_columns.items():
                summary[statistic] = numeric(table.cell(rows[0], column)[0], f"boxplot {statistic} {column}", missing_tokens)
                summary_sources[statistic] = table.anchor(rows[0], column)
                summary_sources[statistic]["normalized_value"] = summary[statistic]
            series["summary"] = summary
            series["summary_sources"] = summary_sources
            series["source"] = _series_source(series, table, list(summary_columns.values()))
            bound_series.append(series)
            continue
        if series.get("y_column") is None:
            raise SourceBindingError(f"series[{index}].y_column is required with data_source")
        series["y"], series["point_sources"] = _bind_numeric_column(table, rows, series["y_column"], missing_tokens)
        own_rows = rows
        if chart_type in {"line", "scatter"}:
            x_column = series.get("x_column", chart.get("x_column"))
            if x_column:
                numeric_x = series.get("x_type") == "numeric" or chart.get("x_type") == "numeric"
                if numeric_x:
                    series["x"] = [numeric(table.cell(row, x_column)[0], f"series x {x_column}{row}", missing_tokens) for row in rows]
                else:
                    series["x"] = [category(table.cell(row, x_column)[0], f"series x {x_column}{row}") for row in rows]
                series["x_point_sources"] = _anchors_with_values(table, rows, x_column, series["x"])
        if series.get("yerr_column"):
            series["yerr"], series["yerr_point_sources"] = _bind_numeric_column(table, rows, series["yerr_column"], missing_tokens)
        low_column, high_column = series.get("yerr_low_column"), series.get("yerr_high_column")
        if low_column or high_column:
            if not (low_column and high_column):
                raise SourceBindingError("Asymmetric error bars require both yerr_low_column and yerr_high_column")
            low, series["yerr_low_sources"] = _bind_numeric_column(table, rows, low_column, missing_tokens)
            high, series["yerr_high_sources"] = _bind_numeric_column(table, rows, high_column, missing_tokens)
            series["yerr"] = {"low": low, "high": high}
        used = [series["y_column"]]
        used.extend(key for key in [series.get("x_column"), series.get("yerr_column"), low_column, high_column] if isinstance(key, str))
        series["source"] = _series_source(series, table, used)
        if len(own_rows) != len(series["y"]):
            raise SourceBindingError("Internal binding length mismatch")
        bound_series.append(series)
    if bound_series:
        chart["series"] = bound_series
    return chart


def bind_spec(spec: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    """Resolve all declared column bindings, leaving already literal specs intact."""
    if not isinstance(spec, dict):
        raise SourceBindingError("Specification must be a JSON object")
    bound = deepcopy(spec)
    manifests: list[dict[str, Any]] = []
    if bound.get("kind", "chart") != "chart":
        raise SourceBindingError("Tabular binding is only available for kind=chart")
    if isinstance(bound.get("panels"), list):
        bound["panels"] = [_bind_chart(panel, base_dir, manifests) for panel in bound["panels"]]
    else:
        if not isinstance(bound.get("chart"), dict):
            raise SourceBindingError("chart object or panels array is required")
        bound["chart"] = _bind_chart(bound["chart"], base_dir, manifests)
    unique = {json.dumps(item, sort_keys=True, ensure_ascii=False): item for item in manifests}
    bound["source_manifest"] = list(unique.values())
    bound["binding_status"] = "bound_from_cells" if unique else "literal_spec_not_table_bound"
    return bound


@lru_cache(maxsize=32)
def _cached_table(path_value: str, sheet: str | None, header_row: int, content_sha256: str) -> TableSource:
    return TableSource(Path(path_value), sheet, header_row)


def verify_anchor(anchor: dict[str, Any], base_dir: Path, content_cache: dict[tuple[str, str | None, int], str] | None = None) -> bool:
    """Re-read a machine-generated cell anchor and compare its original value."""
    if not anchor.get("cell"):
        return True
    if "raw_value" not in anchor:
        raise SourceBindingError(f"Cell anchor {anchor['cell']} lacks raw_value")
    resolved = resolve_source(anchor["file"], base_dir)
    cache_key = (str(resolved), anchor.get("sheet"), int(anchor.get("header_row", 1)))
    if content_cache is not None and cache_key not in content_cache:
        content_cache[cache_key] = _sha256(resolved)
    content_hash = content_cache[cache_key] if content_cache is not None else _sha256(resolved)
    source = _cached_table(str(resolved), anchor.get("sheet"), int(anchor.get("header_row", 1)), content_hash)
    address = anchor["cell"]
    row_number = int("".join(character for character in address if character.isdigit()))
    column_name = "".join(character for character in address if character.isalpha())
    if not column_name or not row_number:
        raise SourceBindingError(f"Invalid cell address: {address}")
    index = 0
    for character in column_name.upper():
        index = index * 26 + ord(character) - 64
    expected_header = source.headers[index - 1] if 0 < index <= len(source.headers) else "(outside table)"
    column = anchor.get("column")
    if not column or column != expected_header:
        raise SourceBindingError(f"Cell anchor {address} column {column!r} does not match source header {expected_header!r}")
    actual, actual_address = source.cell(row_number, column)
    if actual_address != address:
        raise SourceBindingError(f"Cell address mismatch: {address} != {actual_address}")
    if actual != anchor["raw_value"]:
        raise SourceBindingError(f"Source drift at {source.path}:{address}: {actual!r} != {anchor['raw_value']!r}")
    return True
