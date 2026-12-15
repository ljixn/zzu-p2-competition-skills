#!/usr/bin/env python3
"""Build or edit source-bound editable academic PPTX decks from JSON specs.

Technical checks do not certify presentation science, narrative quality, or visual
quality. The Agent must verify those separately against actual source materials.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_COLOR_TYPE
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
    role = str(value.get("role", "")).strip()
    source_quote = str(value.get("source_quote", "")).strip()
    result = {
        "file": str(value.get("file", "")).strip(),
        "locator": str(value.get("locator", "")).strip(),
        "supports": str(value.get("supports", "")).strip(),
        "role": role,
        "source_quote": source_quote,
        "unit": str(value.get("unit", "")).strip(),
        "condition": str(value.get("condition", "")).strip(),
        "uncertainty": str(value.get("uncertainty", "")).strip(),
    }
    require(bool(result["file"]), f"{path}.file: required")
    require(bool(result["locator"]), f"{path}.locator: required (page/section/figure/table)")
    require(bool(result["supports"]), f"{path}.supports: state exactly what the evidence supports")
    require(result["role"] in {"own_result", "other_work", "schematic", "method", "limitation"}, f"{path}.role: own_result/other_work/schematic/method/limitation required")
    require(bool(source_quote), f"{path}.source_quote: short verbatim source quote required")
    require(bool(result["condition"]), f"{path}.condition: experimental condition or scope required")
    require(bool(result["uncertainty"]), f"{path}.uncertainty: explicit uncertainty or limitation required")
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
        "template": str(deck_path) if mode == "build" and deck_path else None,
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
    catalog = "; ".join(f"{i}: {layout.name!r}" for i, layout in enumerate(layouts))
    if isinstance(selector, int):
        require(0 <= selector < len(layouts),
                f"layout index {selector} out of range; this deck has {len(layouts)} layouts (0..{len(layouts) - 1}): {catalog}")
        return layouts[selector]
    matches = [layout for layout in layouts if layout.name == selector]
    if len(matches) != 1:
        suggestion = difflib.get_close_matches(selector, [layout.name for layout in layouts], n=1, cutoff=0.6)
        hint = f" Closest layout name: {suggestion[0]!r}." if suggestion else ""
        require(False,
                f"layout name {selector!r} matched {len(matches)} layouts; available layouts: {catalog}.{hint}")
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


def box_score(box: dict[str, float], prs: Presentation) -> float:
    width_inches = box["w"] * prs.slide_width / Inches(1)
    height_inches = box["h"] * prs.slide_height / Inches(1)
    return box["w"] * box["h"] * min(1.0, width_inches / 4.0) * min(1.0, height_inches / 1.5)


def subtract_image_box(box: dict[str, float], image_box: dict[str, float], gap: float = 0.02) -> list[dict[str, float]]:
    right = box["x"] + box["w"]
    bottom = box["y"] + box["h"]
    image_right = image_box["x"] + image_box["w"]
    image_bottom = image_box["y"] + image_box["h"]
    if image_right + gap <= box["x"] or image_box["x"] - gap >= right or image_bottom + gap <= box["y"] or image_box["y"] - gap >= bottom:
        return [box]
    candidates = [
        {"x": box["x"], "y": box["y"], "w": image_box["x"] - gap - box["x"], "h": box["h"]},
        {"x": image_right + gap, "y": box["y"], "w": right - image_right - gap, "h": box["h"]},
        {"x": box["x"], "y": box["y"], "w": box["w"], "h": image_box["y"] - gap - box["y"]},
        {"x": box["x"], "y": image_bottom + gap, "w": box["w"], "h": bottom - image_bottom - gap},
    ]
    return [candidate for candidate in candidates if candidate["w"] > 0 and candidate["h"] > 0]


def automatic_body_box(body, prs: Presentation, spec: dict[str, Any]) -> dict[str, float] | None:
    if spec["body_box"] is not None or not spec["images"] or not (spec["claim"] or spec["bullets"]):
        return None
    if body is None:
        initial = {"x": 0.08, "y": 0.24, "w": 0.84, "h": 0.61}
    else:
        initial = {
            "x": body.left / prs.slide_width,
            "y": body.top / prs.slide_height,
            "w": body.width / prs.slide_width,
            "h": body.height / prs.slide_height,
        }
    regions = [initial]
    for image in spec["images"]:
        regions = [piece for region in regions for piece in subtract_image_box(region, image["box"])]
        unique = {(round(r["x"], 6), round(r["y"], 6), round(r["w"], 6), round(r["h"], 6)): r for r in regions}
        regions = sorted(unique.values(), key=lambda r: box_score(r, prs), reverse=True)[:32]
    usable = [
        region for region in regions
        if region["w"] * prs.slide_width >= Inches(1.8) and region["h"] * prs.slide_height >= Inches(0.8)
    ]
    require(bool(usable), "images leave no usable body area; adjust image boxes or set an explicit body_box")
    best = max(usable, key=lambda region: (box_score(region, prs), region["w"], region["h"], -region["y"], -region["x"]))
    if all(abs(best[key] - initial[key]) < 1e-9 for key in ("x", "y", "w", "h")):
        return None
    return best


def explicit_placeholder_font_style(slide, body) -> tuple[float | None, tuple[Any, Any, float] | None]:
    candidates = [body]
    idx = body.placeholder_format.idx
    for owner in (slide.slide_layout, slide.slide_layout.slide_master):
        match = next((p for p in owner.placeholders if p.placeholder_format.idx == idx), None)
        if match is not None:
            candidates.append(match)
    size = None
    color = None
    for shape in candidates:
        for paragraph in shape.text_frame.paragraphs:
            fonts = [paragraph.font, *(run.font for run in paragraph.runs)]
            for font in fonts:
                if size is None and font.size is not None:
                    size = font.size.pt
                if color is None and font.color.type in (MSO_COLOR_TYPE.RGB, MSO_COLOR_TYPE.SCHEME):
                    value = font.color.rgb if font.color.type == MSO_COLOR_TYPE.RGB else font.color.theme_color
                    color = (font.color.type, value, font.color.brightness)
        if size is not None and color is not None:
            break
    return size, color


def apply_template_color(run, color: tuple[Any, Any, float] | None) -> None:
    if color is None:
        return
    color_type, value, brightness = color
    if color_type == MSO_COLOR_TYPE.RGB:
        run.font.color.rgb = value
    else:
        run.font.color.theme_color = value
    run.font.color.brightness = brightness


def add_body(slide, prs: Presentation, spec: dict[str, Any]) -> None:
    body = next((s for s in slide.placeholders if s.placeholder_format.type in (2, 7)), None)
    automatic_box = automatic_body_box(body, prs, spec)
    template_size, template_color = explicit_placeholder_font_style(slide, body) if body is not None else (None, None)
    inherit_template_style = body is not None
    claim_size = min(20.0, template_size) if template_size is not None else 20.0
    bullet_size = min(16.0, template_size) if template_size is not None else 16.0
    box = spec["body_box"] or automatic_box or {"x": 0.08, "y": 0.24, "w": 0.84, "h": 0.61}
    if body is None:
        body = slide.shapes.add_textbox(int(box["x"] * prs.slide_width), int(box["y"] * prs.slide_height), int(box["w"] * prs.slide_width), int(box["h"] * prs.slide_height))
    elif spec["body_box"] is not None or automatic_box is not None:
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
            run.font.size = Pt(claim_size)
            run.font.bold = True
            if template_color is not None:
                apply_template_color(run, template_color)
            elif not inherit_template_style:
                run.font.color.rgb = RGBColor(0x17, 0x36, 0x4D)
        first = False
    for bullet in spec["bullets"]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = bullet
        p.level = 0
        p.space_after = Pt(5)
        for run in p.runs:
            run.font.size = Pt(bullet_size)
            apply_template_color(run, template_color)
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
    source_path = spec["template"] if spec["mode"] == "build" else spec["source_deck"]
    prs = Presentation(source_path) if source_path else Presentation()
    if spec["mode"] == "build" and spec["clear_template_slides"]:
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
        fields = ["slide", "title", "claim", "evidence_file", "evidence_locator", "role", "source_quote", "unit", "condition", "uncertainty", "supports", "image_path"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for i, slide_spec in enumerate(spec["slides"]):
            slide_number = slide_spec["slide_number"] if spec["mode"] == "edit" else i + 1
            if slide_spec["evidence"]:
                for e in slide_spec["evidence"]:
                    writer.writerow({"slide": slide_number, "title": slide_spec["title"], "claim": slide_spec["claim"], "evidence_file": e["file"], "evidence_locator": e["locator"], "role": e["role"], "source_quote": e["source_quote"], "unit": e["unit"], "condition": e["condition"], "uncertainty": e["uncertainty"], "supports": e["supports"], "image_path": ""})
            for image in slide_spec["images"]:
                e = image["evidence"]
                writer.writerow({"slide": slide_number, "title": slide_spec["title"], "claim": slide_spec["claim"], "evidence_file": e["file"], "evidence_locator": e["locator"], "role": e["role"], "source_quote": e["source_quote"], "unit": e["unit"], "condition": e["condition"], "uncertainty": e["uncertainty"], "supports": e["supports"], "image_path": image["path"]})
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


def validate_spec(spec_path: Path) -> dict[str, Any]:
    with spec_path.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    spec = normalize_spec(raw, spec_path.resolve().parent)
    deck_file = spec["template"] if spec["mode"] == "build" else spec["source_deck"]
    available_layouts: list[str] | None = None
    deck_slide_count: int | None = None
    if deck_file:
        prs = Presentation(deck_file)
        available_layouts = [layout.name for master in prs.slide_masters for layout in master.slide_layouts]
        deck_slide_count = len(prs.slides)
        if spec["mode"] == "build":
            for i, slide_spec in enumerate(spec["slides"]):
                selector = slide_spec["layout"]
                path = f"slides[{i}].layout"
                if isinstance(selector, int):
                    require(0 <= selector < len(available_layouts),
                            f"{path}: index {selector} out of range; this deck has {len(available_layouts)} layouts (0..{len(available_layouts) - 1}): " +
                            "; ".join(f"{idx}: {name!r}" for idx, name in enumerate(available_layouts)))
                else:
                    if selector not in available_layouts:
                        suggestion = difflib.get_close_matches(selector, available_layouts, n=1, cutoff=0.6)
                        hint = f" Closest layout name: {suggestion[0]!r}." if suggestion else ""
                        require(False,
                                f"{path}: name {selector!r} not found; available layouts: " +
                                "; ".join(f"{idx}: {name!r}" for idx, name in enumerate(available_layouts)) + "." + hint)
        else:
            for i, slide_spec in enumerate(spec["slides"]):
                number = slide_spec["slide_number"]
                require(1 <= number <= deck_slide_count,
                        f"slides[{i}].slide_number: {number} exceeds source deck length {deck_slide_count}")
    return {
        "schema_version": "academic-deck-validation/v1",
        "status": "valid",
        "case_id": spec["case_id"],
        "mode": spec["mode"],
        "slide_count": len(spec["slides"]),
        "available_layouts": available_layouts,
        "deck_slide_count": deck_slide_count,
        "technical_scope": "Mechanical spec and layout cross-check only; scientific, narrative and visual quality require separate review.",
    }


LABEL_RE = re.compile(r"\b(?:Figure|Fig\.?|Table)\s*S?\d+(?:[.:]\d+)*[A-Za-z]?", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![A-Za-z_])\d+(?:\.\d+)?%?")


def paper_text(pdf: Path) -> str:
    pdftotext = shutil.which("pdftotext")
    require(pdftotext is not None, "pdftotext is required for source-fidelity audit")
    require(pdf.is_file(), f"paper PDF not found: {pdf}")
    proc = subprocess.run([pdftotext, "-layout", str(pdf), "-"], capture_output=True, text=True, timeout=240)
    require(proc.returncode == 0, f"pdftotext failed for {pdf}: {proc.stderr.strip()[:400]}")
    return " ".join(proc.stdout.split())


def audit_delivery(deck: Path, paper: Path | None, rendered: Path | None, out: Path | None) -> dict[str, Any]:
    require(deck.is_file(), f"deck not found: {deck}")
    prs = Presentation(deck)
    errors: list[str] = []
    findings: list[dict[str, Any]] = []
    source = paper_text(paper) if paper is not None else None
    source_numbers = set(NUMBER_RE.findall(source)) if source is not None else None
    slides_report = []
    total_pictures = 0
    for index, slide in enumerate(prs.slides, start=1):
        text_parts = []
        content_parts = []
        has_evidence_footer = False
        title_shape = slide.shapes.title
        for shape in slide.shapes:
            for frame in iter_text_frames(shape):
                value = frame.text.strip()
                if value.startswith("来源："):
                    has_evidence_footer = True
                if value and not value.startswith("来源："):
                    text_parts.append(value)
                    if title_shape is None or shape.shape_id != title_shape.shape_id:
                        content_parts.append(value)
        slide_text = " ".join(" ".join(text_parts).split())
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except (AttributeError, NotImplementedError):
            notes = ""
        pictures = [s for s in slide.shapes if s.shape_type == 13]
        total_pictures += len(pictures)
        is_content_slide = bool(content_parts or pictures)
        if is_content_slide and not notes:
            errors.append(f"slide {index}: content slide has no speaker notes")
        if is_content_slide and not has_evidence_footer:
            errors.append(f"slide {index}: content slide has no evidence footer")
        for picture in pictures:
            try:
                blob = picture.image.blob
                with Image.open(io.BytesIO(blob)) as im:
                    iw, ih = im.size
                expected = iw / ih
                actual = picture.width / picture.height
                if abs(actual / expected - 1) > 0.02:
                    errors.append(f"slide {index}: picture '{picture.name}' aspect ratio changed {expected:.3f} -> {actual:.3f}")
            except (OSError, ValueError) as exc:
                errors.append(f"slide {index}: unreadable picture '{picture.name}': {exc}")
        text_shapes = [s for s in slide.shapes if getattr(s, "has_text_frame", False) and s.text_frame.text.strip() and not s.text_frame.text.strip().startswith("来源：")]
        for picture in pictures:
            for shape in text_shapes:
                overlap_w = max(0, min(shape.left + shape.width, picture.left + picture.width) - max(shape.left, picture.left))
                overlap_h = max(0, min(shape.top + shape.height, picture.top + picture.height) - max(shape.top, picture.top))
                area = overlap_w * overlap_h / (prs.slide_width * prs.slide_height)
                if area >= 0.005:
                    findings.append({"slide": index, "type": "text_image_box_overlap", "shape": shape.name, "picture": picture.name, "normalized_area": round(area, 6), "detail": "text and picture boxes intersect; inspect the rendered PNG and move or resize one if glyphs are covered"})
        normalized_notes = " ".join(notes.split())
        if normalized_notes and slide_text and (normalized_notes == slide_text or normalized_notes in slide_text or slide_text in normalized_notes):
            findings.append({"slide": index, "type": "notes_repeat_slide_text", "detail": "speaker notes repeat visible slide text instead of adding explanation, transition, or emphasis"})
        if source_numbers is not None:
            missing = sorted(set(NUMBER_RE.findall(slide_text)) - source_numbers)
            for value in missing:
                findings.append({"slide": index, "type": "number_not_found_in_paper", "value": value, "detail": "verify this number against the paper; remove or correct it if it was rewritten"})
            for label in sorted(set(LABEL_RE.findall(slide_text))):
                if label not in source:
                    findings.append({"slide": index, "type": "label_not_found_in_paper", "value": label, "detail": "this figure/table label does not occur in extracted paper text"})
        slides_report.append({"slide": index, "characters": len(slide_text), "notes_characters": len(notes), "pictures": len(pictures)})
    if source is not None and total_pictures == 0 and len(prs.slides) > 1:
        findings.append({"slide": None, "type": "no_paper_visuals", "detail": "deck embeds no figure/table image although a paper PDF was supplied"})
    render_report = None
    if rendered is not None:
        pdf = rendered / "presentation.pdf"
        if not pdf.is_file():
            errors.append("rendered/presentation.pdf is missing")
        else:
            pdfinfo = shutil.which("pdfinfo")
            if pdfinfo:
                info = subprocess.run([pdfinfo, str(pdf)], capture_output=True, text=True).stdout
                match = re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE)
                pages = int(match.group(1)) if match else None
                if pages != len(prs.slides):
                    errors.append(f"rendered PDF page count {pages} != slide count {len(prs.slides)}")
                render_report = {"pdf_pages": pages}
        pngs = sorted(rendered.glob("slide-*.png"))
        if len(pngs) != len(prs.slides):
            errors.append(f"rendered PNG count {len(pngs)} != slide count {len(prs.slides)}")
        if any(p.stat().st_size == 0 for p in pngs):
            errors.append("one or more rendered PNG files are empty")
    status = "failed" if errors else ("needs_review" if findings else "passed")
    report = {
        "schema_version": "academic-deck-audit/v1",
        "status": status,
        "deck": deck.name,
        "slide_count": len(prs.slides),
        "paper": paper.name if paper is not None else None,
        "errors": errors,
        "findings": findings,
        "slides": slides_report,
        "render": render_report,
        "scope": "Deterministic artifact checks. Findings require source comparison by the Agent; absence of findings is not proof of scientific or visual quality.",
    }
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("--spec", type=Path, required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--spec", type=Path, required=True)
    build_parser.add_argument("--out", type=Path, required=True)
    inspect_parser = sub.add_parser("inspect")
    inspect_parser.add_argument("--deck", type=Path, required=True)
    inspect_parser.add_argument("--out", type=Path)
    audit_parser = sub.add_parser("audit", help="check delivered deck against paper text and render contract")
    audit_parser.add_argument("--deck", type=Path, required=True)
    audit_parser.add_argument("--paper", type=Path)
    audit_parser.add_argument("--rendered", type=Path)
    audit_parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "validate":
            report = validate_spec(args.spec)
        elif args.command == "build":
            with args.spec.open(encoding="utf-8") as handle:
                raw = json.load(handle)
            spec = normalize_spec(raw, args.spec.resolve().parent)
            report = build_or_edit(spec, args.out)
        elif args.command == "inspect":
            report = inspect_presentation(args.deck)
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        else:
            report = audit_delivery(args.deck, args.paper, args.rendered, args.out)
            if report["status"] == "failed":
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 3
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (DeckError, json.JSONDecodeError, OSError, ValueError) as exc:
        detail = str(exc)
        if isinstance(exc, json.JSONDecodeError):
            detail = f"invalid JSON at line {exc.lineno} column {exc.colno}: {exc.msg}"
        print(json.dumps({"status": "failed", "error": detail}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
