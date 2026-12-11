#!/usr/bin/env python3
"""Build or edit source-bound editable academic PPTX decks from JSON specs.

Technical checks do not certify presentation science, narrative quality, or visual
quality. The Agent must verify those separately against actual source materials.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from PIL import Image

SCHEMA_VERSION = "academic-deck-spec/v1"


class DeckError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DeckError(message)


def finite(value: Any, path: str) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool), f"{path}: expected number")
    result = float(value)
    require(math.isfinite(result), f"{path}: expected finite number")
    return result


def anchor(value: Any, path: str) -> dict[str, str]:
    require(isinstance(value, dict), f"{path}: evidence object required")
    result = {
        "file": str(value.get("file", "")).strip(),
        "locator": str(value.get("locator", "")).strip(),
        "supports": str(value.get("supports", "")).strip(),
    }
    require(bool(result["file"]), f"{path}.file: required")
    require(bool(result["locator"]), f"{path}.locator: required (page/section/figure/table)")
    require(bool(result["supports"]), f"{path}.supports: state exactly what the evidence supports")
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalized_box(raw: Any, path: str) -> dict[str, float] | None:
    if raw is None:
        return None
    require(isinstance(raw, dict), f"{path}: expected object")
    box = {k: finite(raw.get(k), f"{path}.{k}") for k in ["x", "y", "w", "h"]}
    require(0 <= box["x"] <= 1 and 0 <= box["y"] <= 1, f"{path}: x/y must be normalized")
    require(0 < box["w"] <= 1 and 0 < box["h"] <= 1, f"{path}: w/h must be positive")
    require(box["x"] + box["w"] <= 1 and box["y"] + box["h"] <= 1, f"{path}: box exceeds slide")
    return box


def normalize_spec(raw: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    require(isinstance(raw, dict), "spec must be a JSON object")
    require(raw.get("schema_version") == SCHEMA_VERSION, f"schema_version must be {SCHEMA_VERSION}")
    mode = raw.get("mode", "build")
    require(mode in {"build", "edit"}, "mode must be build or edit")
    case_id = str(raw.get("case_id", "")).strip()
    require(bool(case_id), "case_id is required and must come from the current case")
    deck_path = raw.get("template" if mode == "build" else "source_deck")
    if deck_path:
        resolved = (base_dir / str(deck_path)).resolve() if not Path(str(deck_path)).is_absolute() else Path(str(deck_path))
        require(resolved.is_file(), f"template/source_deck not found: {deck_path}")
        deck_path = str(resolved)
    elif mode == "edit":
        raise DeckError("source_deck is required in edit mode")
    slides_raw = raw.get("slides")
    require(isinstance(slides_raw, list) and slides_raw, "slides must be a non-empty array")
    slides = []
    seen_numbers: set[int] = set()
    for i, item in enumerate(slides_raw):
        path = f"slides[{i}]"
        require(isinstance(item, dict), f"{path}: expected object")
        title = str(item.get("title", "")).strip()
        claim = str(item.get("claim", "")).strip()
        bullets_raw = item.get("bullets", [])
        require(isinstance(bullets_raw, list), f"{path}.bullets: expected array")
        bullets = [str(v).strip() for v in bullets_raw if str(v).strip()]
        require(bool(title or claim or bullets or item.get("images") or item.get("replacements")), f"{path}: slide has no requested content/edit")
        evidence_raw = item.get("evidence", [])
        require(isinstance(evidence_raw, list), f"{path}.evidence: expected array")
        evidence = [anchor(v, f"{path}.evidence[{j}]") for j, v in enumerate(evidence_raw)]
        content_slide = bool(claim or bullets or item.get("images"))
        require(evidence or item.get("evidence_optional", False) is True or not content_slide, f"{path}.evidence: content slides require source evidence")
        notes = str(item.get("notes", "")).strip()
        require(bool(notes) or item.get("notes_optional", False) is True or not content_slide, f"{path}.notes: content slides require non-duplicative speaker notes or explicit exception")
        images = []
        for j, image in enumerate(item.get("images", [])):
            ipath = f"{path}.images[{j}]"
            require(isinstance(image, dict), f"{ipath}: expected object")
            image_path = Path(str(image.get("path", "")))
            resolved = (base_dir / image_path).resolve() if not image_path.is_absolute() else image_path
            require(resolved.is_file(), f"{ipath}.path: image not found")
            box = normalized_box(image.get("box"), ipath + ".box")
            require(box is not None, f"{ipath}.box: required normalized x/y/w/h")
            images.append({
                "path": str(resolved),
                "box": box,
                "alt_text": str(image.get("alt_text", "")).strip(),
                "evidence": anchor(image.get("evidence"), ipath + ".evidence"),
            })
        replacements = []
        for j, replacement in enumerate(item.get("replacements", [])):
            rpath = f"{path}.replacements[{j}]"
            require(isinstance(replacement, dict), f"{rpath}: expected object")
            find = str(replacement.get("find", ""))
            replace = str(replacement.get("replace", ""))
            require(bool(find), f"{rpath}.find: required")
            expected = replacement.get("expected")
            require(expected is None or (isinstance(expected, int) and not isinstance(expected, bool) and expected > 0), f"{rpath}.expected: positive integer when supplied")
            shape = str(replacement.get("shape", "")).strip()
            replacements.append({"find": find, "replace": replace, "expected": expected, "shape": shape})
        slide_number = item.get("slide_number")
        if mode == "edit":
            require(isinstance(slide_number, int) and not isinstance(slide_number, bool) and slide_number >= 1, f"{path}.slide_number: 1-based number required in edit mode")
            require(slide_number not in seen_numbers, f"{path}.slide_number: duplicate")
            seen_numbers.add(slide_number)
        layout = item.get("layout", 1)
        require(isinstance(layout, (str, int)) and not isinstance(layout, bool), f"{path}.layout: layout name or zero-based index required")
        slides.append({
            "slide_number": slide_number,
            "layout": layout,
            "title": title,
            "claim": claim,
            "bullets": bullets,
            "notes": notes,
            "notes_optional": item.get("notes_optional", False) is True,
            "evidence": evidence,
            "evidence_optional": item.get("evidence_optional", False) is True,
            "images": images,
            "replacements": replacements,
            "body_box": normalized_box(item.get("body_box"), f"{path}.body_box"),
            "show_evidence": item.get("show_evidence", True) is True,
        })
    max_slides = raw.get("max_slides")
    if max_slides is not None:
        require(isinstance(max_slides, int) and max_slides > 0, "max_slides must be positive integer")
        if mode == "build":
            require(len(slides) <= max_slides, f"slide count {len(slides)} exceeds max_slides {max_slides}")
    retained_raw = raw.get("retained_pages", [])
    require(isinstance(retained_raw, list), "retained_pages: expected array")
    require(mode == "edit" or not retained_raw, "retained_pages is only valid in edit mode")
    retained_pages = []
    for j, item in enumerate(retained_raw):
        rpath = f"retained_pages[{j}]"
        require(isinstance(item, dict), f"{rpath}: expected object")
        number = item.get("slide_number")
        require(isinstance(number, int) and not isinstance(number, bool) and number >= 1, f"{rpath}.slide_number: 1-based number required")
        require(number not in seen_numbers, f"{rpath}.slide_number: duplicates an edited or retained page")
        seen_numbers.add(number)
        evidence_raw = item.get("evidence", [])
        require(isinstance(evidence_raw, list), f"{rpath}.evidence: expected array")
        retained_pages.append({
            "slide_number": number,
            "evidence": [anchor(v, f"{rpath}.evidence[{k}]") for k, v in enumerate(evidence_raw)],
            "uncertainty": str(item.get("uncertainty", "")).strip(),
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "mode": mode,
        "template": str(deck_path) if mode == "build" and deck_path else None,
        "source_deck": str(deck_path) if mode == "edit" else None,
        "clear_template_slides": raw.get("clear_template_slides", True) is True,
        "title": str(raw.get("title", "")).strip(),
        "audience": str(raw.get("audience", "")).strip(),
        "duration_minutes": raw.get("duration_minutes"),
        "max_slides": max_slides,
        "slides": slides,
        "retained_pages": retained_pages,
    }


def find_layout(prs: Presentation, selector: str | int):
    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    if isinstance(selector, int):
        require(0 <= selector < len(layouts), f"layout index {selector} out of range")
        return layouts[selector]
    matches = [layout for layout in layouts if layout.name == selector]
    require(len(matches) == 1, f"layout name {selector!r} matched {len(matches)} layouts")
    return matches[0]


def clear_slides(prs: Presentation) -> None:
    # Removes only slide relationships; masters, layouts and theme remain intact.
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def set_shape_text(shape, text: str, font_size: float | None = None, bold: bool = False) -> None:
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    for run in p.runs:
        run.font.bold = bold
        if font_size:
            run.font.size = Pt(font_size)


def set_notes(slide, notes: str) -> str:
    if not notes:
        return "unchanged"
    try:
        frame = slide.notes_slide.notes_text_frame
        if frame is None:
            return "unavailable"
        frame.text = notes
        return "written"
    except (AttributeError, NotImplementedError):
        return "unavailable"


def add_body(slide, prs: Presentation, spec: dict[str, Any]) -> None:
    body = next((s for s in slide.placeholders if s.placeholder_format.type in (2, 7)), None)
    box = spec["body_box"] or {"x": 0.08, "y": 0.24, "w": 0.84, "h": 0.61}
    if body is None:
        body = slide.shapes.add_textbox(int(box["x"] * prs.slide_width), int(box["y"] * prs.slide_height), int(box["w"] * prs.slide_width), int(box["h"] * prs.slide_height))
    elif spec["body_box"] is not None:
        body.left = int(box["x"] * prs.slide_width)
        body.top = int(box["y"] * prs.slide_height)
        body.width = int(box["w"] * prs.slide_width)
        body.height = int(box["h"] * prs.slide_height)
    tf = body.text_frame
    tf.clear()
    tf.word_wrap = True
    first = True
    if spec["claim"]:
        p = tf.paragraphs[0]
        p.text = spec["claim"]
        p.level = 0
        pPr = p._p.get_or_add_pPr()
        for child in list(pPr):
            if child.tag.rsplit("}", 1)[-1] in {"buChar", "buAutoNum", "buNone"}:
                pPr.remove(child)
        pPr.append(OxmlElement("a:buNone"))
        p.space_after = Pt(8)
        for run in p.runs:
            run.font.size = Pt(20)
            run.font.bold = True
            run.font.color.rgb = RGBColor(0x17, 0x36, 0x4D)
        first = False
    for bullet in spec["bullets"]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = bullet
        p.level = 0
        p.space_after = Pt(5)
        for run in p.runs:
            run.font.size = Pt(16)
    if not first and not spec["claim"] and not spec["bullets"]:
        tf.clear()


def add_evidence_footer(slide, prs: Presentation, evidence: list[dict[str, str]], replace_existing: bool = False) -> None:
    if not evidence:
        return
    text = "来源：" + "；".join(f"{e['file']} — {e['locator']}" for e in evidence)
    if len(text) > 260:
        text = text[:257] + "…"
    existing = []
    if replace_existing:
        for candidate in slide.shapes:
            legacy_position = (
                getattr(candidate, "has_text_frame", False)
                and candidate.text.startswith("来源：")
                and abs(candidate.left - int(0.06 * prs.slide_width)) <= 2
                and abs(candidate.top - int(0.935 * prs.slide_height)) <= 2
                and abs(candidate.width - int(0.88 * prs.slide_width)) <= 2
                and abs(candidate.height - int(0.045 * prs.slide_height)) <= 2
            )
            if candidate.name == "Academic Evidence Footer" or legacy_position:
                existing.append(candidate)
    for duplicate in existing[1:]:
        duplicate._element.getparent().remove(duplicate._element)
    if existing:
        shape = existing[0]
    else:
        shape = slide.shapes.add_textbox(int(0.06 * prs.slide_width), int(0.935 * prs.slide_height), int(0.88 * prs.slide_width), int(0.045 * prs.slide_height))
    if replace_existing:
        shape.name = "Academic Evidence Footer"
    set_shape_text(shape, text, 8)
    for p in shape.text_frame.paragraphs:
        for run in p.runs:
            run.font.color.rgb = RGBColor(0x55, 0x5F, 0x6B)


def add_images(slide, prs: Presentation, images: list[dict[str, Any]], warnings: list[str]) -> None:
    for image in images:
        box = image["box"]
        x = box["x"] * prs.slide_width
        y = box["y"] * prs.slide_height
        w = box["w"] * prs.slide_width
        h = box["h"] * prs.slide_height
        with Image.open(image["path"]) as im:
            iw, ih = im.size
        require(iw > 0 and ih > 0, f"invalid image dimensions: {image['path']}")
        scale = min(w / iw, h / ih)
        actual_w, actual_h = iw * scale, ih * scale
        actual_x, actual_y = x + (w - actual_w) / 2, y + (h - actual_h) / 2
        picture = slide.shapes.add_picture(image["path"], int(actual_x), int(actual_y), int(actual_w), int(actual_h))
        picture.name = image["alt_text"] or Path(image["path"]).stem
        if abs((actual_w / actual_h) / (iw / ih) - 1) > 0.001:
            warnings.append(f"Image aspect ratio changed unexpectedly: {image['path']}")


def contiguous_run_segments(paragraph):
    """Yield ordinary runs separated by soft breaks, fields or tabs."""
    run_iterator = iter(paragraph.runs)
    segment = []
    for child in paragraph._p:
        kind = child.tag.rsplit("}", 1)[-1]
        if kind == "r":
            segment.append(next(run_iterator))
        elif kind in {"br", "fld", "tab"} and segment:
            yield segment
            segment = []
    if segment:
        yield segment


def iter_selected_text_frames(shape, selector: str = "", inherited: bool = False):
    selected = inherited or not selector or shape.name == selector
    if selected:
        if getattr(shape, "has_text_frame", False):
            yield shape.text_frame
        if getattr(shape, "has_table", False):
            for row in shape.table.rows:
                for cell in row.cells:
                    yield cell.text_frame
    if getattr(shape, "shape_type", None) == 6:  # group
        for child in shape.shapes:
            yield from iter_selected_text_frames(child, selector, selected)


def replace_across_runs(runs, find: str, replace: str) -> int:
    """Replace contiguous run text without flattening unaffected formatting."""
    count = 0
    cursor = 0
    while True:
        runs = list(runs)
        full_text = "".join(run.text for run in runs)
        start = full_text.find(find, cursor)
        if start < 0:
            return count
        end = start + len(find)
        spans = []
        position = 0
        for run in runs:
            spans.append((position, position + len(run.text)))
            position += len(run.text)
        start_index = next(i for i, (_, span_end) in enumerate(spans) if span_end > start)
        end_index = next(i for i, (_, span_end) in enumerate(spans) if span_end > end - 1)
        start_run = runs[start_index]
        end_run = runs[end_index]
        prefix = start_run.text[:start - spans[start_index][0]]
        suffix = end_run.text[end - spans[end_index][0]:]
        if start_index == end_index:
            start_run.text = prefix + replace + suffix
        else:
            start_run.text = prefix + replace
            for index in range(start_index + 1, end_index):
                runs[index].text = ""
            end_run.text = suffix
        count += 1
        cursor = start + len(replace)


def replace_text(slide, replacements: list[dict[str, Any]], warnings: list[str]) -> list[dict[str, Any]]:
    results = []
    for replacement in replacements:
        matched = 0
        for shape in slide.shapes:
            for tf in iter_selected_text_frames(shape, replacement["shape"]):
                for paragraph in tf.paragraphs:
                    for segment in contiguous_run_segments(paragraph):
                        matched += replace_across_runs(segment, replacement["find"], replacement["replace"])
        expected = replacement["expected"]
        require(matched > 0, f"replacement target not found: {replacement['find'][:80]}")
        if expected is not None:
            require(matched == expected, f"replacement target {replacement['find'][:80]!r}: expected {expected} match(es), found {matched}")
        if expected is None and matched > 1:
            warnings.append(f"Replacement target matched {matched} locations; set expected to enforce an exact count: {replacement['find'][:60]}")
        results.append({"find": replacement["find"], "replace": replacement["replace"], "shape": replacement["shape"] or None, "expected": expected, "actual": matched, "status": "applied"})
    return results


def text_frame_record(text_frame) -> list[dict[str, Any]]:
    paragraphs = []
    for paragraph in text_frame.paragraphs:
        runs = []
        for run in paragraph.runs:
            try:
                rgb = str(run.font.color.rgb) if run.font.color.rgb is not None else None
            except (AttributeError, ValueError):
                rgb = None
            try:
                theme_color = str(run.font.color.theme_color) if run.font.color.theme_color is not None else None
            except (AttributeError, ValueError):
                theme_color = None
            runs.append({
                "text": run.text,
                "bold": run.font.bold,
                "italic": run.font.italic,
                "underline": str(run.font.underline),
                "font_name": run.font.name,
                "font_size_pt": round(run.font.size.pt, 2) if run.font.size else None,
                "font_rgb": rgb,
                "font_theme_color": theme_color,
                "hyperlink": run.hyperlink.address,
            })
        paragraphs.append({"level": paragraph.level, "alignment": str(paragraph.alignment), "runs": runs})
    return paragraphs


def shape_record(shape) -> dict[str, Any]:
    record = {
        "name": shape.name,
        "type": str(shape.shape_type),
        "left": shape.left,
        "top": shape.top,
        "width": shape.width,
        "height": shape.height,
        "text": shape.text if getattr(shape, "has_text_frame", False) else "",
        "font_sizes_pt": sorted({round(run.font.size.pt, 2) for p in shape.text_frame.paragraphs for run in p.runs if run.font.size} if getattr(shape, "has_text_frame", False) else []),
    }
    if getattr(shape, "has_text_frame", False):
        record["paragraphs"] = text_frame_record(shape.text_frame)
    if getattr(shape, "has_table", False):
        record["table"] = [[{"text": cell.text, "paragraphs": text_frame_record(cell.text_frame)} for cell in row.cells] for row in shape.table.rows]
    if getattr(shape, "shape_type", None) == 6:  # group
        record["children"] = [shape_record(child) for child in shape.shapes]
    crop_values = [getattr(shape, name, None) for name in ("crop_left", "crop_right", "crop_top", "crop_bottom")]
    if all(value is not None for value in crop_values):
        record["crop"] = crop_values
    try:
        record["image_sha256"] = hashlib.sha256(shape.image.blob).hexdigest()
    except (AttributeError, ValueError):
        pass
    return record


def shape_texts(shape: dict[str, Any]):
    if shape["text"]:
        yield shape["text"]
    for row in shape.get("table", []):
        for cell in row:
            if cell["text"]:
                yield cell["text"]
    for child in shape.get("children", []):
        yield from shape_texts(child)


def page_text(slide: dict[str, Any]) -> str:
    return "\n".join(text for shape in slide["shapes"] for text in shape_texts(shape))


def slide_projection(slide: dict[str, Any]) -> dict[str, Any]:
    return {key: slide[key] for key in ("layout", "master", "title", "notes", "shapes")}


def finalize_edit(spec: dict[str, Any], out_dir: Path, source_path: str, source_hash_before: str,
                  before: dict[str, Any], after: dict[str, Any], reopened,
                  notes_status: dict[str, str], replacement_results: dict[str, list[dict[str, Any]]],
                  warnings: list[str], deck_path: Path) -> dict[str, Any]:
    targets = {item["slide_number"]: item for item in spec["slides"]}
    retained = {item["slide_number"]: item for item in spec["retained_pages"]}
    require(all(number <= len(after["slides"]) for number in retained), "retained_pages slide_number exceeds deck length")
    before_by_number = {item["slide"]: item for item in before["slides"]}

    evidence_path = out_dir / "evidence_map.csv"
    outline_path = out_dir / "deck_outline.md"
    normalized_path = out_dir / "deck_spec.normalized.json"
    changes_path = out_dir / "change_log.csv"
    preservation_path = out_dir / "preservation_report.json"
    normalized_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    page_records = []
    for slide in after["slides"]:
        number = slide["slide"]
        target = targets.get(number)
        retained_page = retained.get(number)
        evidence = target["evidence"] if target else (retained_page["evidence"] if retained_page else [])
        image_evidence = target["images"] if target else []
        has_evidence = bool(evidence or image_evidence)
        uncertainty = ("" if has_evidence else (retained_page["uncertainty"] if retained_page else "No source mapping supplied for this retained page"))
        page_records.append({
            "slide": number,
            "action": "edited" if target else "retained",
            "target": target,
            "evidence": evidence,
            "image_evidence": image_evidence,
            "has_evidence": has_evidence,
            "uncertainty": uncertainty,
            "before": before_by_number.get(number),
            "after": slide,
        })

    fields = ["slide", "action", "title", "claim", "evidence_file", "evidence_locator", "supports", "image_path", "evidence_status", "uncertainty"]
    with evidence_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in page_records:
            target = record["target"]
            base = {
                "slide": record["slide"],
                "action": record["action"],
                "title": record["after"]["title"],
                "claim": target["claim"] if target else "",
                "evidence_status": "mapped" if record["has_evidence"] else "unverified",
                "uncertainty": record["uncertainty"],
            }
            if record["evidence"]:
                for evidence in record["evidence"]:
                    writer.writerow(base | {"evidence_file": evidence["file"], "evidence_locator": evidence["locator"], "supports": evidence["supports"], "image_path": ""})
            elif not record["has_evidence"]:
                writer.writerow(base | {"evidence_file": "", "evidence_locator": "", "supports": "", "image_path": ""})
            if target:
                for image in target["images"]:
                    evidence = image["evidence"]
                    writer.writerow(base | {"evidence_file": evidence["file"], "evidence_locator": evidence["locator"], "supports": evidence["supports"], "image_path": image["path"], "evidence_status": "mapped"})

    lines = [f"# {spec['title'] or 'Academic presentation'}", "", f"- Case: `{spec['case_id']}`", f"- Audience: {spec['audience'] or 'not specified in spec'}", f"- Duration: {spec['duration_minutes'] if spec['duration_minutes'] is not None else 'not specified in spec'} minutes", ""]
    for record in page_records:
        target = record["target"]
        after_slide = record["after"]
        lines += [f"## Slide {record['slide']}: {after_slide['title']}", "", f"Action: {record['action']}", ""]
        body_text = [text for shape in after_slide["shapes"] if shape["name"] != "Academic Evidence Footer" for text in shape_texts(shape) if text and text != after_slide["title"] and not text.startswith("来源：")]
        lines += [f"- {text}" for text in body_text]
        if after_slide["notes"]:
            lines += ["", f"Speaker notes: {after_slide['notes']}"]
        lines += ["", "Evidence:"]
        if record["evidence"]:
            lines += [f"- {evidence['file']} — {evidence['locator']}: {evidence['supports']}" for evidence in record["evidence"]]
        if record["image_evidence"]:
            lines += [f"- {image['evidence']['file']} — {image['evidence']['locator']}: {image['evidence']['supports']}" for image in record["image_evidence"]]
        if not record["has_evidence"]:
            lines += [f"- Unverified. {record['uncertainty']}"]
        lines += [""]
    outline_path.write_text("\n".join(lines), encoding="utf-8")

    with changes_path.open("w", encoding="utf-8", newline="") as handle:
        fields = ["slide", "action", "layout", "title", "replacements", "requested", "applied", "before_text", "after_text"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in page_records:
            number = record["slide"]
            target = record["target"]
            requested = {"retain": True}
            applied = {"status": "unchanged"}
            replacement_items = replacement_results.get(str(number), [])
            if target:
                requested = {"title": target["title"], "claim": target["claim"], "bullets": target["bullets"], "notes": target["notes"], "replacements": target["replacements"]}
                applied = {"status": "completed", "replacements": replacement_items, "notes": notes_status.get(str(number), "unchanged")}
            writer.writerow({
                "slide": number,
                "action": record["action"],
                "layout": record["after"]["layout"],
                "title": record["after"]["title"],
                "replacements": sum(item["actual"] for item in replacement_items),
                "requested": json.dumps(requested, ensure_ascii=False),
                "applied": json.dumps(applied, ensure_ascii=False),
                "before_text": page_text(record["before"]) if record["before"] else "",
                "after_text": page_text(record["after"]),
            })

    preservation_rows = []
    for record in page_records:
        if record["action"] == "edited":
            continue
        before_slide = record["before"]
        after_slide = record["after"]
        differences = []
        if before_slide is None:
            differences = ["missing_source_slide"]
        else:
            before_projection = slide_projection(before_slide)
            after_projection = slide_projection(after_slide)
            differences = [key for key in before_projection if before_projection[key] != after_projection[key]]
        preservation_rows.append({"slide": record["slide"], "preserved": not differences, "differences": differences})
    preservation_status = "passed" if all(row["preserved"] for row in preservation_rows) else "needs_review"
    preservation = {
        "schema_version": "academic-deck-preservation/v1",
        "case_id": spec["case_id"],
        "status": preservation_status,
        "retained_pages": preservation_rows,
        "technical_scope": "Saved PPTX layout, master, notes, shape geometry, recursive text/table/group content, run formatting, hyperlinks, picture crop and image-content hashes; rendered visual identity requires separate PNG review.",
    }
    preservation_path.write_text(json.dumps(preservation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if preservation_status != "passed":
        warnings.append("One or more retained pages changed during save; inspect preservation_report.json and rendered slides")

    mapped_pages = sum(record["has_evidence"] for record in page_records)
    source_untouched = sha256(Path(source_path)) == source_hash_before
    outputs = [deck_path, evidence_path, outline_path, normalized_path, changes_path, preservation_path]
    report = {
        "schema_version": "academic-deck-technical-report/v1",
        "status": "saved" if preservation_status == "passed" and source_untouched else "saved_with_warnings",
        "case_id": spec["case_id"],
        "mode": spec["mode"],
        "slide_count": len(reopened.slides),
        "slide_masters": len(reopened.slide_masters),
        "slide_layouts": [slide.slide_layout.name for slide in reopened.slides],
        "source_deck_sha256": source_hash_before,
        "source_deck_untouched": source_untouched,
        "notes_status": notes_status,
        "evidence_coverage": {"slides": len(page_records), "mapped": mapped_pages, "unverified": len(page_records) - mapped_pages},
        "preservation_status": preservation_status,
        "warnings": sorted(set(warnings + after["warnings"])),
        "outputs": {path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)} for path in outputs},
        "technical_scope": "PPTX structure and save/reopen checks only; scientific, narrative and visual quality require separate review.",
    }
    report_path = out_dir / "technical_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def build_or_edit(spec: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    source_path = spec["template"] if spec["mode"] == "build" else spec["source_deck"]
    deck_path = (out_dir / "presentation.pptx").resolve()
    if spec["mode"] == "edit":
        source_resolved = Path(source_path).resolve()
        require(deck_path != source_resolved, "output presentation.pptx must not overwrite source_deck")
        require(not deck_path.exists() or not deck_path.samefile(source_resolved), "output presentation.pptx must not alias source_deck")
    source_hash_before = sha256(Path(source_path)) if source_path else None
    before_inspection = inspect_presentation(Path(source_path)) if spec["mode"] == "edit" else None
    prs = Presentation(source_path) if source_path else Presentation()
    if spec["mode"] == "edit":
        page_numbers = [item["slide_number"] for item in spec["slides"] + spec["retained_pages"]]
        require(all(number <= len(prs.slides) for number in page_numbers), "slide_number in slides/retained_pages exceeds deck length")
    if spec["mode"] == "build" and spec["clear_template_slides"]:
        clear_slides(prs)
    warnings: list[str] = []
    change_rows: list[dict[str, Any]] = []
    notes_status: dict[str, str] = {}
    replacement_results: dict[str, list[dict[str, Any]]] = {}
    if spec["mode"] == "build":
        for i, slide_spec in enumerate(spec["slides"]):
            layout = find_layout(prs, slide_spec["layout"])
            slide = prs.slides.add_slide(layout)
            if slide.shapes.title is not None and slide_spec["title"]:
                set_shape_text(slide.shapes.title, slide_spec["title"], bold=True)
            elif slide_spec["title"]:
                title_box = slide.shapes.add_textbox(int(0.06 * prs.slide_width), int(0.05 * prs.slide_height), int(0.88 * prs.slide_width), int(0.12 * prs.slide_height))
                set_shape_text(title_box, slide_spec["title"], 26, True)
            add_body(slide, prs, slide_spec)
            add_images(slide, prs, slide_spec["images"], warnings)
            if slide_spec["show_evidence"]:
                add_evidence_footer(slide, prs, slide_spec["evidence"])
            notes_status[str(i + 1)] = set_notes(slide, slide_spec["notes"])
            change_rows.append({"slide": i + 1, "action": "created", "layout": layout.name, "title": slide_spec["title"], "replacements": 0})
    else:
        require(len(spec["slides"]) <= len(prs.slides), "more edit entries than existing slides")
        for slide_spec in spec["slides"]:
            number = slide_spec["slide_number"]
            require(number <= len(prs.slides), f"slide_number {number} exceeds deck length {len(prs.slides)}")
            slide = prs.slides[number - 1]
            replacement_items = replace_text(slide, slide_spec["replacements"], warnings)
            replacement_results[str(number)] = replacement_items
            replacement_count = sum(item["actual"] for item in replacement_items)
            if slide_spec["title"]:
                if slide.shapes.title is not None:
                    set_shape_text(slide.shapes.title, slide_spec["title"], bold=True)
                else:
                    warnings.append(f"Slide {number}: no title placeholder; title was not injected automatically")
            if slide_spec["claim"] or slide_spec["bullets"]:
                add_body(slide, prs, slide_spec)
            add_images(slide, prs, slide_spec["images"], warnings)
            if slide_spec["show_evidence"] and slide_spec["evidence"]:
                add_evidence_footer(slide, prs, slide_spec["evidence"], replace_existing=True)
            if slide_spec["notes"]:
                notes_status[str(number)] = set_notes(slide, slide_spec["notes"])
            change_rows.append({"slide": number, "action": "edited", "layout": slide.slide_layout.name, "title": slide_spec["title"], "replacements": replacement_count})
    if spec["max_slides"] is not None:
        require(len(prs.slides) <= spec["max_slides"], f"final slide count {len(prs.slides)} exceeds max_slides {spec['max_slides']}")
    unavailable = [k for k, v in notes_status.items() if v == "unavailable"]
    if unavailable:
        warnings.append("Speaker notes could not be written for slides: " + ", ".join(unavailable))
    prs.save(deck_path)
    # Re-open the saved artifact so the report describes the actual deliverable.
    reopened = Presentation(deck_path)
    inspection = inspect_presentation(deck_path)
    if spec["mode"] == "edit":
        return finalize_edit(spec, out_dir, source_path, source_hash_before, before_inspection,
                             inspection, reopened, notes_status, replacement_results, warnings, deck_path)
    evidence_path = out_dir / "evidence_map.csv"
    with evidence_path.open("w", encoding="utf-8", newline="") as handle:
        fields = ["slide", "title", "claim", "evidence_file", "evidence_locator", "supports", "image_path"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for i, slide_spec in enumerate(spec["slides"]):
            slide_number = slide_spec["slide_number"] if spec["mode"] == "edit" else i + 1
            if slide_spec["evidence"]:
                for e in slide_spec["evidence"]:
                    writer.writerow({"slide": slide_number, "title": slide_spec["title"], "claim": slide_spec["claim"], "evidence_file": e["file"], "evidence_locator": e["locator"], "supports": e["supports"], "image_path": ""})
            for image in slide_spec["images"]:
                e = image["evidence"]
                writer.writerow({"slide": slide_number, "title": slide_spec["title"], "claim": slide_spec["claim"], "evidence_file": e["file"], "evidence_locator": e["locator"], "supports": e["supports"], "image_path": image["path"]})
    outline_path = out_dir / "deck_outline.md"
    lines = [f"# {spec['title'] or 'Academic presentation'}", "", f"- Case: `{spec['case_id']}`", f"- Audience: {spec['audience'] or 'not specified in spec'}", f"- Duration: {spec['duration_minutes'] if spec['duration_minutes'] is not None else 'not specified in spec'} minutes", ""]
    for i, slide_spec in enumerate(spec["slides"]):
        number = slide_spec["slide_number"] if spec["mode"] == "edit" else i + 1
        lines += [f"## Slide {number}: {slide_spec['title']}", "", slide_spec["claim"], ""]
        lines += [f"- {b}" for b in slide_spec["bullets"]]
        if slide_spec["notes"]:
            lines += ["", f"Speaker notes: {slide_spec['notes']}"]
        lines += ["", "Evidence:"] + [f"- {e['file']} — {e['locator']}: {e['supports']}" for e in slide_spec["evidence"]] + [""]
    outline_path.write_text("\n".join(lines), encoding="utf-8")
    normalized_path = out_dir / "deck_spec.normalized.json"
    normalized_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    changes_path = out_dir / "change_log.csv"
    with changes_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slide", "action", "layout", "title", "replacements"])
        writer.writeheader()
        writer.writerows(change_rows)
    outputs = [deck_path, evidence_path, outline_path, normalized_path, changes_path]
    report = {
        "schema_version": "academic-deck-technical-report/v1",
        "status": "saved",
        "case_id": spec["case_id"],
        "mode": spec["mode"],
        "slide_count": len(reopened.slides),
        "slide_masters": len(reopened.slide_masters),
        "slide_layouts": [s.slide_layout.name for s in reopened.slides],
        "source_deck_sha256": sha256(Path(source_path)) if source_path else None,
        "source_deck_untouched": True,
        "notes_status": notes_status,
        "warnings": sorted(set(warnings + inspection["warnings"])),
        "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in outputs},
        "technical_scope": "PPTX structure and save/reopen checks only; scientific, narrative and visual quality require separate review.",
    }
    report_path = out_dir / "technical_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report



def inspect_presentation(deck_path: Path) -> dict[str, Any]:
    require(deck_path.is_file(), f"deck not found: {deck_path}")
    prs = Presentation(deck_path)
    warnings: list[str] = []
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        shapes = []
        notes = ""
        try:
            notes = slide.notes_slide.notes_text_frame.text
        except (AttributeError, NotImplementedError):
            warnings.append(f"Slide {i}: notes unavailable through python-pptx")
        for shape in slide.shapes:
            item = shape_record(shape)
            if shape.left < 0 or shape.top < 0 or shape.left + shape.width > prs.slide_width or shape.top + shape.height > prs.slide_height:
                warnings.append(f"Slide {i}: shape '{shape.name}' exceeds slide bounds")
            if item["text"] and item["font_sizes_pt"] and min(item["font_sizes_pt"]) < 8:
                warnings.append(f"Slide {i}: text below 8 pt in '{shape.name}'")
            if item["text"] and shape.width > 0 and shape.height > 0:
                font_size = max(item["font_sizes_pt"] or [16])
                width_pt = shape.width / 12700
                height_pt = shape.height / 12700
                chars_per_line = max(1, width_pt / (font_size * 0.58))
                estimated_lines = sum(max(1, math.ceil(len(line) / chars_per_line)) for line in item["text"].splitlines())
                capacity = max(1, height_pt / (font_size * 1.25))
                if estimated_lines > capacity * 1.15:
                    warnings.append(f"Slide {i}: possible text overflow in '{shape.name}' (heuristic; inspect rendered slide)")
            shapes.append(item)
        slides.append({"slide": i, "layout": slide.slide_layout.name, "master": slide.slide_layout.slide_master.name, "title": slide.shapes.title.text if slide.shapes.title is not None else "", "notes": notes, "shapes": shapes})
    return {
        "schema_version": "academic-deck-inspection/v1",
        "file": str(deck_path),
        "sha256": sha256(deck_path),
        "slide_width": prs.slide_width,
        "slide_height": prs.slide_height,
        "slide_count": len(prs.slides),
        "master_count": len(prs.slide_masters),
        "layouts": [layout.name for master in prs.slide_masters for layout in master.slide_layouts],
        "slides": slides,
        "warnings": sorted(set(warnings)),
        "technical_scope": "Bounds, recursive content/format and image inventories; text overflow, clipping, scientific fidelity and visual quality require rendered review.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--spec", type=Path, required=True)
    build_parser.add_argument("--out", type=Path, required=True)
    inspect_parser = sub.add_parser("inspect")
    inspect_parser.add_argument("--deck", type=Path, required=True)
    inspect_parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            with args.spec.open(encoding="utf-8") as handle:
                raw = json.load(handle)
            spec = normalize_spec(raw, args.spec.resolve().parent)
            report = build_or_edit(spec, args.out)
        else:
            report = inspect_presentation(args.deck)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (DeckError, json.JSONDecodeError, OSError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
