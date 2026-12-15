#!/usr/bin/env python3
"""Index a paper PDF and crop visually confirmed figures with source provenance.

This tool performs deterministic text/page operations only. Caption candidates and
crop bounds require Agent review against the rendered PDF page; no scientific
claim, figure identity or presentation quality is inferred automatically.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "paper-intake/v1"
CAPTION_RE = re.compile(
    r"^\s*(?P<label>(?:Figure|Fig\.?|Table|图|表)\s*S?\d+(?:[.:-]\d+)*[A-Za-z]?)\s*(?P<tail>.*)$",
    re.IGNORECASE,
)
BODY_REFERENCE_RE = re.compile(
    r"^(?:shows|showing|summarizes|summarises|illustrates|presents|reports|compares|depicts|lists|provides|contains|gives|demonstrates)\b",
    re.IGNORECASE,
)


class IntakeError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise IntakeError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        command,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=240,
    )
    if proc.returncode:
        raise IntakeError(
            f"command failed ({proc.returncode}): {' '.join(command)}\n"
            f"{proc.stdout.strip()}\n{proc.stderr.strip()}"
        )
    return proc


def executable(name: str) -> str:
    resolved = shutil.which(name)
    require(resolved is not None, f"required executable not found: {name}")
    return resolved


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    require(path.is_file(), f"JSON file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IntakeError(f"invalid JSON in {path}: {exc}") from exc


def load_manifest(path: Path) -> dict[str, Any]:
    manifest = load_json(path)
    require(isinstance(manifest, dict), "manifest must be a JSON object")
    require(manifest.get("schema_version") == SCHEMA_VERSION, f"manifest schema must be {SCHEMA_VERSION}")
    return manifest


def parse_info(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip()
    return result


def parse_pages(value: str, page_count: int) -> list[int]:
    pages: set[int] = set()
    for part in value.split(","):
        token = part.strip()
        require(bool(token), "pages must be comma-separated numbers or ranges such as 1,3-5")
        if "-" in token:
            start_text, end_text = token.split("-", 1)
            require(start_text.isdigit() and end_text.isdigit(), f"invalid page range: {token}")
            start, end = int(start_text), int(end_text)
            require(start <= end, f"descending page range: {token}")
            pages.update(range(start, end + 1))
        else:
            require(token.isdigit(), f"invalid page number: {token}")
            pages.add(int(token))
    require(bool(pages), "at least one page is required")
    require(all(1 <= page <= page_count for page in pages), f"pages must be within 1..{page_count}")
    return sorted(pages)


def caption_candidates(page_texts: list[str]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for page_number, text in enumerate(page_texts, start=1):
        lines = text.splitlines()
        local_index = 0
        for line_index, line in enumerate(lines):
            match = CAPTION_RE.match(line)
            if not match:
                continue
            local_index += 1
            label = re.sub(r"\s+", " ", match.group("label")).strip()
            kind = "table" if label.lower().startswith("table") or label.startswith("表") else "figure"
            parts = [line.strip()]
            end_line = line_index + 1
            for following in lines[line_index + 1 : line_index + 3]:
                if not following.strip() or CAPTION_RE.match(following):
                    break
                if len(" ".join(parts)) >= 480:
                    break
                parts.append(following.strip())
                end_line += 1
            caption_text = re.sub(r"\s+", " ", " ".join(parts)).strip()[:600]
            role = "in_text_reference_candidate" if BODY_REFERENCE_RE.match(match.group("tail").strip()) else "caption_candidate"
            candidates.append(
                {
                    "caption_id": f"p{page_number:04d}-{kind}-{local_index:02d}",
                    "kind": kind,
                    "label": label,
                    "page": page_number,
                    "start_line": line_index + 1,
                    "end_line": end_line,
                    "text": caption_text,
                    "role": role,
                    "review_status": "candidate_only_confirm_against_rendered_page",
                }
            )
    return candidates


def write_caption_files(out_dir: Path, candidates: list[dict[str, Any]]) -> None:
    write_json(out_dir / "caption_candidates.json", candidates)
    with (out_dir / "caption_candidates.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ["caption_id", "kind", "label", "page", "start_line", "end_line", "text", "role", "review_status"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(candidates)


def render_pages(pdf: Path, out_dir: Path, pages: list[int], dpi: int) -> list[dict[str, Any]]:
    require(72 <= dpi <= 300, "dpi must be between 72 and 300")
    pdftoppm = executable("pdftoppm")
    rendered: list[dict[str, Any]] = []
    for page in pages:
        prefix = out_dir / "rendered" / f"page-{page:04d}"
        prefix.parent.mkdir(parents=True, exist_ok=True)
        run([pdftoppm, "-f", str(page), "-l", str(page), "-singlefile", "-png", "-r", str(dpi), str(pdf), str(prefix)])
        image_path = prefix.with_suffix(".png")
        require(image_path.is_file() and image_path.stat().st_size > 0, f"renderer did not create page {page}")
        rendered.append(
            {
                "page": page,
                "path": image_path.relative_to(out_dir).as_posix(),
                "dpi": dpi,
                "sha256": sha256(image_path),
            }
        )
    return rendered


def merge_rendered(manifest: dict[str, Any], new_pages: list[dict[str, Any]]) -> None:
    by_page = {int(item["page"]): item for item in manifest.get("rendered_pages", [])}
    by_page.update({int(item["page"]): item for item in new_pages})
    manifest["rendered_pages"] = [by_page[page] for page in sorted(by_page)]


def intake(pdf: Path, out_dir: Path, dpi: int, render_mode: str, max_render_pages: int) -> dict[str, Any]:
    pdf = pdf.resolve()
    out_dir = out_dir.resolve()
    require(pdf.is_file(), f"PDF not found: {pdf}")
    require(max_render_pages > 0, "max-render-pages must be positive")
    pdfinfo = executable("pdfinfo")
    pdftotext = executable("pdftotext")
    info = parse_info(run([pdfinfo, str(pdf)]).stdout)
    require(info.get("Pages", "").isdigit(), "pdfinfo did not return a valid page count")
    page_count = int(info["Pages"])
    require(page_count > 0, "PDF has no pages")
    extracted = run([pdftotext, "-layout", str(pdf), "-"]).stdout
    page_texts = extracted.split("\f")
    if page_texts and not page_texts[-1].strip():
        page_texts.pop()
    require(len(page_texts) == page_count, f"text extraction returned {len(page_texts)} pages, expected {page_count}")

    out_dir.mkdir(parents=True, exist_ok=True)
    page_records = []
    combined = []
    for page_number, text in enumerate(page_texts, start=1):
        relative = Path("pages") / f"page-{page_number:04d}.txt"
        destination = out_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
        combined.append(f"===== PDF PAGE {page_number} =====\n{text}")
        page_records.append(
            {
                "page": page_number,
                "text_file": relative.as_posix(),
                "characters": len(text.strip()),
                "lines": len(text.splitlines()),
            }
        )
    (out_dir / "paper_layout.txt").write_text("\n\n".join(combined), encoding="utf-8")
    candidates = caption_candidates(page_texts)
    write_caption_files(out_dir, candidates)

    if render_mode == "all":
        requested_pages = list(range(1, page_count + 1))
    elif render_mode == "captions":
        requested_pages = sorted({int(item["page"]) for item in candidates})
    else:
        requested_pages = []
    warnings = [
        "Caption matches are candidates, not validated figure/table identities; inspect the rendered page before use.",
        "A page render is not yet a figure asset. Crop only after visually confirming complete content and caption bounds.",
    ]
    omitted = requested_pages[max_render_pages:]
    requested_pages = requested_pages[:max_render_pages]
    if omitted:
        warnings.append(f"Render budget omitted PDF pages: {omitted}; use the render command for selected additional pages.")
    if not any(record["characters"] for record in page_records):
        warnings.append("No extractable text layer was found. Use OCR before caption indexing; do not invent labels or evidence.")
    rendered = render_pages(pdf, out_dir, requested_pages, dpi) if requested_pages else []
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "status": "indexed" if any(record["characters"] for record in page_records) else "partial",
        "source_pdf": {
            "name": pdf.name,
            "path": str(pdf),
            "sha256": sha256(pdf),
            "page_count": page_count,
            "encrypted": info.get("Encrypted", "unknown"),
            "page_size": info.get("Page size", "unknown"),
        },
        "tools": {
            "pdftotext": pdftotext,
            "pdfinfo": pdfinfo,
            "pdftoppm": executable("pdftoppm") if requested_pages else None,
        },
        "pages": page_records,
        "caption_candidate_count": len(candidates),
        "caption_candidates_file": "caption_candidates.json",
        "rendered_pages": rendered,
        "render_dpi": dpi,
        "warnings": warnings,
        "technical_scope": "Deterministic PDF text extraction, caption candidates and page rendering; scientific interpretation and crop correctness require separate review.",
    }
    write_json(out_dir / "source_manifest.json", manifest)
    return manifest


def render_from_manifest(manifest_path: Path, pages_value: str, dpi: int) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    manifest = load_manifest(manifest_path)
    out_dir = manifest_path.parent
    pdf = Path(manifest["source_pdf"]["path"])
    require(pdf.is_file(), f"source PDF not found: {pdf}")
    require(sha256(pdf) == manifest["source_pdf"]["sha256"], "source PDF hash differs from intake manifest")
    pages = parse_pages(pages_value, int(manifest["source_pdf"]["page_count"]))
    rendered = render_pages(pdf, out_dir, pages, dpi)
    merge_rendered(manifest, rendered)
    write_json(manifest_path, manifest)
    return {"status": "rendered", "pages": pages, "rendered_pages": rendered}


def crop_asset(manifest_path: Path, caption_id: str, box_values: list[float], output: Path) -> dict[str, Any]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise IntakeError("Pillow is required for cropping") from exc
    manifest_path = manifest_path.resolve()
    manifest = load_manifest(manifest_path)
    out_dir = manifest_path.parent
    candidates = load_json(out_dir / manifest["caption_candidates_file"])
    require(isinstance(candidates, list), "caption candidates must be an array")
    matches = [item for item in candidates if item.get("caption_id") == caption_id]
    require(len(matches) == 1, f"caption-id not found or not unique: {caption_id}")
    caption = matches[0]
    require(caption.get("role", "caption_candidate") == "caption_candidate", f"caption-id is a suspected in-text reference, not a crop target: {caption_id}")
    page = int(caption["page"])
    rendered = next((item for item in manifest.get("rendered_pages", []) if int(item["page"]) == page), None)
    require(rendered is not None, f"PDF page {page} is not rendered; run the render command first")
    page_path = out_dir / rendered["path"]
    require(page_path.is_file(), f"rendered page not found: {page_path}")
    require(sha256(page_path) == rendered["sha256"], "rendered page hash differs from manifest")
    require(len(box_values) == 4 and all(math.isfinite(value) for value in box_values), "box must contain four finite numbers")
    x, y, width, height = box_values
    require(0 <= x < 1 and 0 <= y < 1, "box x/y must be in [0,1)")
    require(0 < width <= 1 and 0 < height <= 1, "box width/height must be in (0,1]")
    require(x + width <= 1 and y + height <= 1, "crop box exceeds the rendered page")

    output = output.resolve()
    require(output.is_relative_to(out_dir), "crop output must remain inside the intake output directory")
    require(output.suffix.lower() == ".png", "crop output must be a .png file")
    with Image.open(page_path) as page_image:
        image_width, image_height = page_image.size
        left = round(x * image_width)
        top = round(y * image_height)
        right = round((x + width) * image_width)
        bottom = round((y + height) * image_height)
        require(right - left >= 32 and bottom - top >= 32, "crop is smaller than 32 pixels in at least one dimension")
        cropped = page_image.crop((left, top, right, bottom))
        output.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(output, format="PNG")
    relative_output = output.relative_to(out_dir).as_posix()
    asset = {
        "asset_path": relative_output,
        "caption_id": caption_id,
        "kind": caption["kind"],
        "label": caption["label"],
        "page": page,
        "caption_text": caption["text"],
        "source_pdf": manifest["source_pdf"]["name"],
        "source_pdf_sha256": manifest["source_pdf"]["sha256"],
        "source_page_render": rendered["path"],
        "normalized_box": {"x": x, "y": y, "w": width, "h": height},
        "pixel_box": {"left": left, "top": top, "right": right, "bottom": bottom},
        "pixel_size": {"width": right - left, "height": bottom - top},
        "sha256": sha256(output),
        "evidence": {
            "file": manifest["source_pdf"]["name"],
            "locator": f"PDF p. {page}, {caption['label']}, {caption_id}",
            "supports": caption["text"],
        },
        "review_status": "bounds_not_certified_visually_confirm_complete_figure_or_table_and_caption",
    }
    write_json(output.with_suffix(output.suffix + ".json"), asset)
    asset_manifest_path = out_dir / "asset_manifest.json"
    if asset_manifest_path.is_file():
        asset_manifest = load_json(asset_manifest_path)
        require(asset_manifest.get("schema_version") == "paper-assets/v1", "invalid asset manifest schema")
    else:
        asset_manifest = {"schema_version": "paper-assets/v1", "source_pdf_sha256": manifest["source_pdf"]["sha256"], "assets": []}
    require(asset_manifest["source_pdf_sha256"] == manifest["source_pdf"]["sha256"], "asset manifest belongs to another PDF")
    assets = [item for item in asset_manifest["assets"] if item.get("asset_path") != relative_output]
    assets.append(asset)
    asset_manifest["assets"] = sorted(assets, key=lambda item: (int(item["page"]), str(item["caption_id"]), str(item["asset_path"])))
    write_json(asset_manifest_path, asset_manifest)
    return {"status": "cropped", "asset": asset, "warning": "Inspect the crop itself before inserting it into a slide; candidate caption and bounds are not scientific validation."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    intake_parser = subparsers.add_parser("intake", help="extract page text, caption candidates and selected page renders")
    intake_parser.add_argument("--pdf", type=Path, required=True)
    intake_parser.add_argument("--out", type=Path, required=True)
    intake_parser.add_argument("--dpi", type=int, default=180)
    intake_parser.add_argument("--render", choices=["captions", "all", "none"], default="captions")
    intake_parser.add_argument("--max-render-pages", type=int, default=12)
    render_parser = subparsers.add_parser("render", help="render additional selected PDF pages")
    render_parser.add_argument("--manifest", type=Path, required=True)
    render_parser.add_argument("--pages", required=True, help="for example 1,3-5")
    render_parser.add_argument("--dpi", type=int, default=180)
    crop_parser = subparsers.add_parser("crop", help="crop a reviewed caption-bound page region")
    crop_parser.add_argument("--manifest", type=Path, required=True)
    crop_parser.add_argument("--caption-id", required=True)
    crop_parser.add_argument("--box", type=float, nargs=4, required=True, metavar=("X", "Y", "W", "H"))
    crop_parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "intake":
            report = intake(args.pdf, args.out, args.dpi, args.render, args.max_render_pages)
        elif args.command == "render":
            report = render_from_manifest(args.manifest, args.pages, args.dpi)
        else:
            report = crop_asset(args.manifest, args.caption_id, args.box, args.out)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (IntakeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
