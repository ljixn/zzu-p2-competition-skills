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
from io import BytesIO
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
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
    template_path = None
    if mode == "edit" and raw.get("template"):
        template_value = raw["template"]
        template_path = Path(str(template_value))
        template_path = (base_dir / template_path).resolve() if not template_path.is_absolute() else template_path
        require(template_path.is_file(), f"target template not found: {template_value}")
        template_path = str(template_path)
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
        require(bool(title or claim or bullets or item.get("images") or item.get("replacements") or (mode == "edit" and template_path)), f"{path}: slide has no requested content/edit or target-layout mapping")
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
            require(isinstance(replacement, dict), f"{path}.replacements[{j}]: expected object")
            find = str(replacement.get("find", ""))
            replace = str(replacement.get("replace", ""))
            require(bool(find), f"{path}.replacements[{j}].find: required")
            replacements.append({"find": find, "replace": replace})
        slide_number = item.get("slide_number")
        if mode == "edit":
            require(isinstance(slide_number, int) and slide_number >= 1, f"{path}.slide_number: 1-based number required in edit mode")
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
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "mode": mode,
        "template": str(deck_path) if mode == "build" and deck_path else template_path,
        "source_deck": str(deck_path) if mode == "edit" else None,
        "clear_template_slides": raw.get("clear_template_slides", True) is True,
        "title": str(raw.get("title", "")).strip(),
        "audience": str(raw.get("audience", "")).strip(),
        "duration_minutes": raw.get("duration_minutes"),
        "max_slides": max_slides,
        "slides": slides,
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


def iter_text_frames(shape):
    if getattr(shape, "has_text_frame", False):
        yield shape.text_frame
    if getattr(shape, "shape_type", None) == 6:  # group
        for child in shape.shapes:
            yield from iter_text_frames(child)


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


def add_evidence_footer(slide, prs: Presentation, evidence: list[dict[str, str]]) -> None:
    if not evidence:
        return
    text = "来源：" + "；".join(f"{e['file']} — {e['locator']}" for e in evidence)
    if len(text) > 260:
        text = text[:257] + "…"
    shape = slide.shapes.add_textbox(int(0.06 * prs.slide_width), int(0.935 * prs.slide_height), int(0.88 * prs.slide_width), int(0.045 * prs.slide_height))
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


def scaled_shape_box(shape, source_prs: Presentation, target_prs: Presentation) -> tuple[int, int, int, int]:
    """Scale a source shape's relative box without assuming equal slide sizes."""
    return (
        int(shape.left / source_prs.slide_width * target_prs.slide_width),
        int(shape.top / source_prs.slide_height * target_prs.slide_height),
        int(shape.width / source_prs.slide_width * target_prs.slide_width),
        int(shape.height / source_prs.slide_height * target_prs.slide_height),
    )


def copy_text_frame(source_frame, target_frame) -> None:
    """Copy text and hierarchy while letting the target layout supply typography."""
    target_frame.clear()
    target_frame.word_wrap = True
    for index, source_paragraph in enumerate(source_frame.paragraphs):
        paragraph = target_frame.paragraphs[0] if index == 0 else target_frame.add_paragraph()
        paragraph.text = source_paragraph.text
        paragraph.level = source_paragraph.level
        if source_paragraph.alignment is not None:
            paragraph.alignment = source_paragraph.alignment


def copy_source_picture(source_shape, target_slide, source_prs: Presentation, target_prs: Presentation, warnings: list[str]) -> None:
    x, y, w, h = scaled_shape_box(source_shape, source_prs, target_prs)
    image_width, image_height = source_shape.image.size
    require(image_width > 0 and image_height > 0, "source picture has invalid dimensions")
    scale = min(w / image_width, h / image_height)
    actual_w, actual_h = image_width * scale, image_height * scale
    picture = target_slide.shapes.add_picture(
        BytesIO(source_shape.image.blob),
        int(x + (w - actual_w) / 2),
        int(y + (h - actual_h) / 2),
        int(actual_w),
        int(actual_h),
    )
    picture.name = source_shape.name
    if any(abs(getattr(source_shape, side)) > 1e-9 for side in ("crop_left", "crop_right", "crop_top", "crop_bottom")):
        warnings.append(f"Source picture '{source_shape.name}' had cropping; the full source image was placed instead")


def copy_source_table(source_shape, target_slide, source_prs: Presentation, target_prs: Presentation) -> None:
    source_table = source_shape.table
    x, y, w, h = scaled_shape_box(source_shape, source_prs, target_prs)
    target_table = target_slide.shapes.add_table(len(source_table.rows), len(source_table.columns), x, y, w, h).table
    for column_index, source_column in enumerate(source_table.columns):
        if source_shape.width:
            target_table.columns[column_index].width = int(source_column.width / source_shape.width * w)
    for row_index, source_row in enumerate(source_table.rows):
        if source_shape.height:
            target_table.rows[row_index].height = int(source_row.height / source_shape.height * h)
        for column_index, source_cell in enumerate(source_row.cells):
            copy_text_frame(source_cell.text_frame, target_table.cell(row_index, column_index).text_frame)


def source_notes_text(slide) -> str:
    try:
        frame = slide.notes_slide.notes_text_frame
        return frame.text.strip() if frame is not None else ""
    except (AttributeError, NotImplementedError):
        return ""


def retemplate_slide(
    source_slide,
    target_slide,
    source_prs: Presentation,
    target_prs: Presentation,
    slide_spec: dict[str, Any],
    warnings: list[str],
) -> int:
    """Migrate editable source content into one actual target-template layout."""
    source_title = source_slide.shapes.title
    target_title = target_slide.shapes.title
    if source_title is not None and source_title.text_frame.text.strip():
        if target_title is not None:
            copy_text_frame(source_title.text_frame, target_title.text_frame)
        else:
            x, y, w, h = scaled_shape_box(source_title, source_prs, target_prs)
            copy_text_frame(source_title.text_frame, target_slide.shapes.add_textbox(x, y, w, h).text_frame)
            warnings.append(f"Slide {slide_spec['slide_number']}: target layout has no title placeholder; used a positioned text box")

    used_placeholders: set[int] = set()
    target_placeholders = list(target_slide.placeholders)
    body_types = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
    skipped_placeholders = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER}
    for source_shape in source_slide.shapes:
        if source_title is not None and source_shape._element is source_title._element:
            continue
        if source_shape.is_placeholder and source_shape.placeholder_format.type in skipped_placeholders:
            continue
        if getattr(source_shape, "has_text_frame", False) and source_shape.text_frame.text.strip():
            target_shape = None
            if source_shape.is_placeholder:
                source_type = source_shape.placeholder_format.type
                for candidate in target_placeholders:
                    if candidate.placeholder_format.idx not in used_placeholders and candidate.placeholder_format.type == source_type:
                        target_shape = candidate
                        break
            if target_shape is None:
                for candidate in target_placeholders:
                    if candidate.placeholder_format.idx not in used_placeholders and candidate.placeholder_format.type in body_types:
                        target_shape = candidate
                        break
            if target_shape is None:
                x, y, w, h = scaled_shape_box(source_shape, source_prs, target_prs)
                target_shape = target_slide.shapes.add_textbox(x, y, w, h)
            else:
                used_placeholders.add(target_shape.placeholder_format.idx)
            copy_text_frame(source_shape.text_frame, target_shape.text_frame)
        elif getattr(source_shape, "has_table", False):
            copy_source_table(source_shape, target_slide, source_prs, target_prs)
        elif source_shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            copy_source_picture(source_shape, target_slide, source_prs, target_prs, warnings)
        elif source_shape.is_placeholder:
            continue
        else:
            warnings.append(
                f"Slide {slide_spec['slide_number']}: unsupported source object '{source_shape.name}' "
                f"({source_shape.shape_type}); recreate it explicitly and verify completeness"
            )

    if slide_spec["body_box"] is not None:
        body = next((shape for shape in target_slide.placeholders if shape.placeholder_format.type in body_types), None)
        if body is None:
            warnings.append(f"Slide {slide_spec['slide_number']}: body_box was requested but the target layout has no body placeholder")
        else:
            box = slide_spec["body_box"]
            body.left = int(box["x"] * target_prs.slide_width)
            body.top = int(box["y"] * target_prs.slide_height)
            body.width = int(box["w"] * target_prs.slide_width)
            body.height = int(box["h"] * target_prs.slide_height)

    replacement_count, replacement_found = replace_text(target_slide, slide_spec["replacements"], warnings)
    for replacement in slide_spec["replacements"]:
        if replacement["find"] not in replacement_found:
            warnings.append(f"Slide {slide_spec['slide_number']}: replacement target not found after migration: {replacement['find'][:60]}")
    if slide_spec["title"]:
        if target_title is not None:
            set_shape_text(target_title, slide_spec["title"], bold=True)
        else:
            for shape in target_slide.shapes:
                if getattr(shape, "has_text_frame", False) and source_title is not None and shape.text == source_title.text:
                    set_shape_text(shape, slide_spec["title"], bold=True)
                    break
    if slide_spec["claim"] or slide_spec["bullets"]:
        add_body(target_slide, target_prs, slide_spec)
    add_images(target_slide, target_prs, slide_spec["images"], warnings)
    if slide_spec["show_evidence"]:
        add_evidence_footer(target_slide, target_prs, slide_spec["evidence"])
    return replacement_count


def replace_text(slide, replacements: list[dict[str, str]], warnings: list[str]) -> tuple[int, set[str]]:
    count = 0
    found: set[str] = set()
    for shape in slide.shapes:
        for tf in iter_text_frames(shape):
            for p in tf.paragraphs:
                for run in p.runs:
                    for replacement in replacements:
                        if replacement["find"] in run.text:
                            found.add(replacement["find"])
                            count += run.text.count(replacement["find"])
                            run.text = run.text.replace(replacement["find"], replacement["replace"])
    return count, found


def build_or_edit(spec: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    retemplate = spec["mode"] == "edit" and spec["template"] is not None
    source_path = spec["template"] if spec["mode"] == "build" or retemplate else spec["source_deck"]
    source_deck_path = spec["source_deck"] if spec["mode"] == "edit" else None
    original_source_hash = sha256(Path(source_deck_path)) if source_deck_path else None
    source_prs = Presentation(source_deck_path) if retemplate else None
    prs = Presentation(source_path) if source_path else Presentation()
    if (spec["mode"] == "build" or retemplate) and spec["clear_template_slides"]:
        clear_slides(prs)
    warnings: list[str] = []
    change_rows: list[dict[str, Any]] = []
    notes_status: dict[str, str] = {}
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
    elif retemplate:
        require(spec["clear_template_slides"], "cross-template edit requires clear_template_slides: true")
        require(source_prs is not None, "cross-template edit requires a readable source_deck")
        mapped_numbers = {slide_spec["slide_number"] for slide_spec in spec["slides"]}
        expected_numbers = set(range(1, len(source_prs.slides) + 1))
        require(mapped_numbers == expected_numbers, "cross-template edit requires exactly one target-layout mapping for every source slide; use build mode for intentional omissions")
        for slide_spec in spec["slides"]:
            number = slide_spec["slide_number"]
            source_slide = source_prs.slides[number - 1]
            layout = find_layout(prs, slide_spec["layout"])
            slide = prs.slides.add_slide(layout)
            replacement_count = retemplate_slide(source_slide, slide, source_prs, prs, slide_spec, warnings)
            notes = slide_spec["notes"] or source_notes_text(source_slide)
            notes_status[str(number)] = set_notes(slide, notes)
            title = slide_spec["title"] or (source_slide.shapes.title.text if source_slide.shapes.title is not None else "")
            change_rows.append({"slide": number, "action": "retemplated", "layout": layout.name, "title": title, "replacements": replacement_count})
    else:
        require(len(spec["slides"]) <= len(prs.slides), "more edit entries than existing slides")
        for slide_spec in spec["slides"]:
            number = slide_spec["slide_number"]
            require(number <= len(prs.slides), f"slide_number {number} exceeds deck length {len(prs.slides)}")
            slide = prs.slides[number - 1]
            replacement_count, replacement_found = replace_text(slide, slide_spec["replacements"], warnings)
            for replacement in slide_spec["replacements"]:
                if replacement["find"] not in replacement_found:
                    warnings.append(f"Slide {number}: replacement target not found in a single text run: {replacement['find'][:60]}")
            if slide_spec["title"]:
                if slide.shapes.title is not None:
                    set_shape_text(slide.shapes.title, slide_spec["title"], bold=True)
                else:
                    warnings.append(f"Slide {number}: no title placeholder; title was not injected automatically")
            if slide_spec["claim"] or slide_spec["bullets"]:
                add_body(slide, prs, slide_spec)
            add_images(slide, prs, slide_spec["images"], warnings)
            if slide_spec["show_evidence"] and slide_spec["evidence"]:
                add_evidence_footer(slide, prs, slide_spec["evidence"])
            if slide_spec["notes"]:
                notes_status[str(number)] = set_notes(slide, slide_spec["notes"])
            change_rows.append({"slide": number, "action": "edited", "layout": slide.slide_layout.name, "title": slide_spec["title"], "replacements": replacement_count})
    if spec["max_slides"] is not None:
        require(len(prs.slides) <= spec["max_slides"], f"final slide count {len(prs.slides)} exceeds max_slides {spec['max_slides']}")
    unavailable = [k for k, v in notes_status.items() if v == "unavailable"]
    if unavailable:
        warnings.append("Speaker notes could not be written for slides: " + ", ".join(unavailable))
    deck_path = out_dir / "presentation.pptx"
    prs.save(deck_path)
    # Re-open the saved artifact so the report describes the actual deliverable.
    reopened = Presentation(deck_path)
    inspection = inspect_presentation(deck_path)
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
        "source_deck_sha256": original_source_hash or (sha256(Path(source_path)) if source_path else None),
        "source_deck_untouched": sha256(Path(source_deck_path)) == original_source_hash if source_deck_path else True,
        "target_template_sha256": sha256(Path(spec["template"])) if spec["template"] else None,
        "cross_template_adaptation": retemplate,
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
            item = {
                "name": shape.name,
                "type": str(shape.shape_type),
                "left": shape.left,
                "top": shape.top,
                "width": shape.width,
                "height": shape.height,
                "text": shape.text if getattr(shape, "has_text_frame", False) else "",
                "font_sizes_pt": sorted({round(run.font.size.pt, 2) for p in shape.text_frame.paragraphs for run in p.runs if run.font.size} if getattr(shape, "has_text_frame", False) else []),
            }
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
        "technical_scope": "Bounds/font inventory only; text overflow, clipping, scientific fidelity and visual quality require rendered review.",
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
