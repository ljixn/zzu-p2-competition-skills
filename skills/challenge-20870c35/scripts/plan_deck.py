#!/usr/bin/env python3
"""Compile an audience-aware academic presentation plan into deck-spec/v1.

The planner validates planning structure and source anchors, preserves the
report-goal/audience/narrative/Q&A rationale, and emits actual build input plus
review artifacts. It does not certify scientific or narrative quality.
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
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "academic-deck-spec/v2"
BUILD_SCHEMA_VERSION = "academic-deck-spec/v1"
ROLES = {
    "title", "background", "problem", "method", "result", "limitation",
    "conclusion", "summary", "backup_qa", "other",
}
CLAIM_STRENGTHS = {
    "not_applicable", "descriptive", "associational", "causal",
    "interpretive", "hypothesis", "limitation",
}
EVIDENCE_TYPES = {
    "experimental_result", "observational_result", "correlational_analysis",
    "source_text", "author_interpretation", "research_hypothesis",
    "external_background", "figure_or_table",
}
QA_CATEGORIES = ("mechanism", "data", "controls", "limitations")
QA_STATUSES = {"ready", "insufficient_source", "not_applicable"}
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".html", ".xml", ".tex"}


class PlanError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PlanError(message)


def text(value: Any, path: str, required: bool = True) -> str:
    result = str(value or "").strip()
    if required:
        require(bool(result), f"{path}: non-empty text required")
    return result


def text_list(value: Any, path: str, required: bool = True) -> list[str]:
    require(isinstance(value, list), f"{path}: expected array")
    result = [str(item).strip() for item in value if str(item).strip()]
    if required:
        require(bool(result), f"{path}: at least one non-empty item required")
    return result


def finite_number(value: Any, path: str, positive: bool = True) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool), f"{path}: number required")
    result = float(value)
    require(math.isfinite(result), f"{path}: finite number required")
    require(result > 0 if positive else result >= 0, f"{path}: must be {'positive' if positive else 'non-negative'}")
    return result


def sha256(path: Path) -> str:
    digest = hashlib.new("sha256")
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compact(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def compact_cjk_layout(value: str) -> str:
    """Remove layout whitespace only between CJK characters, not English words."""
    cjk = r"\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff"
    return re.sub(rf"(?<=[{cjk}])\s+(?=[{cjk}])", "", compact(value))


def display_units(value: str) -> int:
    """Approximate glyphs: wide/full-width characters count twice."""
    return sum(2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1 for char in value)


def normalize_for_comparison(value: str) -> str:
    return re.sub(r"[\W_]+", "", value, flags=re.UNICODE).lower()


def resolve_input_file(raw: Any, base_dir: Path, path: str) -> tuple[str, Path]:
    display = text(raw, f"{path}.file")
    candidate = Path(display)
    resolved = candidate if candidate.is_absolute() else (base_dir / candidate).resolve()
    require(resolved.is_file(), f"{path}.file: source file not found: {display}")
    return display, resolved


def extract_source_text(path: Path) -> tuple[str | None, str | None]:
    """Return source text when directly extractable, plus a nonfatal limitation."""
    if path.suffix.lower() in TEXT_SUFFIXES:
        try:
            return path.read_text(encoding="utf-8"), None
        except UnicodeDecodeError:
            return None, f"not UTF-8 text: {path.name}"
    if path.suffix.lower() == ".pdf":
        executable = shutil.which("pdftotext")
        if not executable:
            return None, "pdftotext unavailable; PDF excerpt was not machine-checked"
        try:
            proc = subprocess.run(
                [executable, "-layout", str(path), "-"],
                text=True, capture_output=True, timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, f"PDF text extraction failed: {exc}"
        if proc.returncode:
            return None, f"pdftotext failed for {path.name}: {proc.stderr.strip()[:300]}"
        return proc.stdout, None
    return None, f"no direct text extractor for {path.suffix.lower() or 'this file type'}"


def normalize_evidence(
    raw: Any,
    base_dir: Path,
    path: str,
    source_cache: dict[str, tuple[str | None, str | None]],
    warnings: list[str],
) -> dict[str, Any]:
    require(isinstance(raw, dict), f"{path}: evidence object required")
    display, resolved = resolve_input_file(raw.get("file"), base_dir, path)
    locator = text(raw.get("locator"), f"{path}.locator")
    supports = text(raw.get("supports"), f"{path}.supports")
    evidence_type = text(raw.get("evidence_type"), f"{path}.evidence_type")
    require(evidence_type in EVIDENCE_TYPES, f"{path}.evidence_type: unsupported value {evidence_type!r}")
    excerpt = text(raw.get("source_excerpt"), f"{path}.source_excerpt", required=False)
    excerpt_status = "not_provided"
    if excerpt:
        cache_key = str(resolved)
        if cache_key not in source_cache:
            source_cache[cache_key] = extract_source_text(resolved)
        source_text, limitation = source_cache[cache_key]
        if source_text is None:
            excerpt_status = "not_checked"
            warnings.append(f"{path}: {limitation}; retain an explicit visual/source review")
        else:
            if compact(excerpt) in compact(source_text):
                excerpt_status = "matched_normalized_text"
            else:
                require(compact_cjk_layout(excerpt) in compact_cjk_layout(source_text), f"{path}.source_excerpt: not found in {display}; check quotation, page extraction and source version")
                excerpt_status = "matched_cjk_layout_text"
    review_note = text(raw.get("source_review"), f"{path}.source_review", required=False)
    return {
        "file": display,
        "locator": locator,
        "supports": supports,
        "evidence_type": evidence_type,
        "source_excerpt": excerpt or None,
        "excerpt_check": excerpt_status,
        "source_review": review_note or None,
        "source_path": str(resolved),
        "source_sha256": sha256(resolved),
        "scope": text(raw.get("scope"), f"{path}.scope", required=False) or None,
    }


def normalize_delivery(raw: Any, path: str) -> dict[str, str]:
    require(isinstance(raw, dict), f"{path}: object required")
    return {
        "transition": text(raw.get("transition"), f"{path}.transition", required=False),
        "emphasis": text(raw.get("emphasis"), f"{path}.emphasis", required=False),
        "qualification": text(raw.get("qualification"), f"{path}.qualification", required=False),
        "additional_notes": text(raw.get("additional_notes"), f"{path}.additional_notes", required=False),
    }


def compose_notes(delivery: dict[str, str]) -> str:
    labels = (
        ("transition", "过渡"),
        ("emphasis", "强调"),
        ("qualification", "边界"),
        ("additional_notes", "补充"),
    )
    return "\n".join(f"{label}：{delivery[key]}" for key, label in labels if delivery[key])


def normalize_images(
    raw: Any,
    base_dir: Path,
    path: str,
    source_cache: dict[str, tuple[str | None, str | None]],
    warnings: list[str],
) -> list[dict[str, Any]]:
    require(isinstance(raw, list), f"{path}: expected array")
    images = []
    for index, item in enumerate(raw):
        ipath = f"{path}[{index}]"
        require(isinstance(item, dict), f"{ipath}: object required")
        image_path = Path(text(item.get("path"), f"{ipath}.path"))
        resolved = image_path if image_path.is_absolute() else (base_dir / image_path).resolve()
        require(resolved.is_file(), f"{ipath}.path: image not found")
        require(isinstance(item.get("box"), dict), f"{ipath}.box: normalized x/y/w/h object required")
        require(isinstance(item.get("evidence"), dict), f"{ipath}.evidence: object required")
        evidence = dict(item["evidence"])
        evidence.setdefault("evidence_type", "figure_or_table")
        normalized_evidence = normalize_evidence(evidence, base_dir, f"{ipath}.evidence", source_cache, warnings)
        images.append({
            "path": str(resolved),
            "box": item["box"],
            "alt_text": text(item.get("alt_text"), f"{ipath}.alt_text", required=False),
            "evidence": normalized_evidence,
        })
    return images


def normalize_slide(
    raw: Any,
    index: int,
    mode: str,
    base_dir: Path,
    source_cache: dict[str, tuple[str | None, str | None]],
    warnings: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    path = f"slides[{index}]"
    require(isinstance(raw, dict), f"{path}: object required")
    role = text(raw.get("role"), f"{path}.role")
    require(role in ROLES, f"{path}.role: unsupported value {role!r}")
    slide_number = index + 1
    if mode == "edit":
        slide_number = raw.get("slide_number")
        require(isinstance(slide_number, int) and not isinstance(slide_number, bool) and slide_number >= 1, f"{path}.slide_number: positive integer required in edit mode")
    title = text(raw.get("title"), f"{path}.title", required=False)
    claim = text(raw.get("claim"), f"{path}.claim", required=False)
    bullets = text_list(raw.get("bullets", []), f"{path}.bullets", required=False)
    images = normalize_images(raw.get("images", []), base_dir, f"{path}.images", source_cache, warnings)
    replacements = raw.get("replacements", [])
    require(isinstance(replacements, list), f"{path}.replacements: expected array")
    content_slide = bool(claim or bullets or images or replacements)
    is_primary = role != "backup_qa"
    is_title = role == "title"
    title_units = display_units(title)
    if content_slide and not is_title:
        require(bool(title), f"{path}.title: a concise claim-oriented title is required")
        require(title_units <= 60, f"{path}.title: {title_units} display units exceed the 60-unit planning limit; shorten the claim or move detail to body/notes (wide characters count twice)")
    time_seconds = finite_number(raw.get("time_seconds"), f"{path}.time_seconds", positive=is_primary)
    goal = text(raw.get("goal"), f"{path}.goal", required=is_primary and not is_title)
    audience_need = text(raw.get("audience_need"), f"{path}.audience_need", required=is_primary and not is_title)
    strength = text(raw.get("claim_strength"), f"{path}.claim_strength", required=content_slide)
    if content_slide:
        require(strength in CLAIM_STRENGTHS, f"{path}.claim_strength: unsupported value {strength!r}")
    scope = text(raw.get("scope"), f"{path}.scope", required=content_slide and not is_title)
    strength_rationale = text(raw.get("strength_rationale"), f"{path}.strength_rationale", required=content_slide and not is_title)
    evidence_raw = raw.get("evidence", [])
    require(isinstance(evidence_raw, list), f"{path}.evidence: expected array")
    evidence = [normalize_evidence(item, base_dir, f"{path}.evidence[{j}]", source_cache, warnings) for j, item in enumerate(evidence_raw)]
    evidence_optional = raw.get("evidence_optional", False) is True
    omission_reason = text(raw.get("evidence_omission_reason"), f"{path}.evidence_omission_reason", required=False)
    if content_slide and not evidence:
        require(evidence_optional or is_title, f"{path}.evidence: content slides require source evidence")
        require(bool(omission_reason or is_title), f"{path}.evidence_omission_reason: justify an evidence exception")
    if strength == "causal":
        causal_basis = text(raw.get("causal_basis"), f"{path}.causal_basis")
        require(bool(causal_basis), f"{path}.causal_basis: intervention/control/mechanistic basis required for a causal claim")
    else:
        causal_basis = text(raw.get("causal_basis"), f"{path}.causal_basis", required=False)
    delivery = normalize_delivery(raw.get("delivery", {}), f"{path}.delivery")
    notes = compose_notes(delivery)
    if content_slide and not is_title:
        require(bool(notes), f"{path}.delivery: non-duplicative transition/emphasis/qualification notes required")
    visible_parts = [part for part in (title, claim, *bullets) if part]
    visible_components = {normalize_for_comparison(part) for part in visible_parts}
    for field, spoken in delivery.items():
        normalized_spoken = normalize_for_comparison(spoken)
        if normalized_spoken:
            require(normalized_spoken not in visible_components, f"{path}.delivery.{field}: notes must not repeat a visible title, claim or bullet verbatim")
    visible = compact(" ".join(visible_parts))
    spoken_content = compact(" ".join(delivery.values()))
    notes_comparison = normalize_for_comparison(spoken_content)
    visible_comparison = normalize_for_comparison(visible)
    if notes_comparison and visible_comparison:
        require(notes_comparison != visible_comparison, f"{path}.delivery: notes must not repeat the visible slide verbatim")
        similarity = SequenceMatcher(None, notes_comparison, visible_comparison).ratio()
        if similarity >= 0.90:
            warnings.append(f"{path}.delivery: notes are highly similar to visible text; review whether they add spoken value")
    question_ids = text_list(raw.get("question_ids", []), f"{path}.question_ids", required=False)
    if role == "backup_qa":
        require(bool(question_ids), f"{path}.question_ids: backup slide must identify its questions")
    planned = {
        "slide_number": slide_number,
        "role": role,
        "title": title,
        "title_display_units": title_units,
        "goal": goal,
        "audience_need": audience_need,
        "claim": claim,
        "claim_strength": strength,
        "scope": scope,
        "strength_rationale": strength_rationale,
        "causal_basis": causal_basis,
        "time_seconds": time_seconds,
        "bullets": bullets,
        "delivery": delivery,
        "notes": notes,
        "evidence": evidence,
        "evidence_optional": evidence_optional,
        "evidence_omission_reason": omission_reason,
        "images": images,
        "replacements": replacements,
        "layout": raw.get("layout", 1),
        "body_box": raw.get("body_box"),
        "show_evidence": raw.get("show_evidence", True) is True,
        "question_ids": question_ids,
        "include_reason": text(raw.get("include_reason"), f"{path}.include_reason", required=is_primary and not is_title),
    }
    build = {
        "slide_number": slide_number if mode == "edit" else None,
        "layout": raw.get("layout", 1),
        "title": title,
        "claim": claim,
        "bullets": bullets,
        "notes": notes,
        "notes_optional": is_title and not notes,
        "evidence": [{"file": e["file"], "locator": e["locator"], "supports": e["supports"]} for e in evidence],
        "evidence_optional": evidence_optional or is_title,
        "images": images,
        "replacements": replacements,
        "body_box": raw.get("body_box"),
        "show_evidence": raw.get("show_evidence", True) is True,
    }
    return planned, build


def normalize_exclusions(raw: Any) -> list[dict[str, str]]:
    require(isinstance(raw, list), "excluded_content: expected array")
    exclusions = []
    for index, item in enumerate(raw):
        path = f"excluded_content[{index}]"
        require(isinstance(item, dict), f"{path}: object required")
        exclusions.append({
            "source_file": text(item.get("source_file"), f"{path}.source_file", required=False),
            "locator": text(item.get("locator"), f"{path}.locator"),
            "content": text(item.get("content"), f"{path}.content"),
            "reason": text(item.get("reason"), f"{path}.reason"),
        })
    return exclusions


def normalize_questions(
    raw: Any,
    slides: list[dict[str, Any]],
    base_dir: Path,
    source_cache: dict[str, tuple[str | None, str | None]],
    warnings: list[str],
) -> list[dict[str, Any]]:
    require(isinstance(raw, list) and raw, "questions: non-empty array covering mechanism/data/controls/limitations required")
    by_number = {slide["slide_number"]: slide for slide in slides}
    questions = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw):
        path = f"questions[{index}]"
        require(isinstance(item, dict), f"{path}: object required")
        question_id = text(item.get("id"), f"{path}.id")
        require(question_id not in seen_ids, f"{path}.id: duplicate {question_id}")
        seen_ids.add(question_id)
        category = text(item.get("category"), f"{path}.category")
        require(category in QA_CATEGORIES, f"{path}.category: expected one of {', '.join(QA_CATEGORIES)}")
        status = text(item.get("status", "ready"), f"{path}.status")
        require(status in QA_STATUSES, f"{path}.status: unsupported value {status!r}")
        question = text(item.get("question"), f"{path}.question")
        rationale = text(item.get("rationale"), f"{path}.rationale", required=status != "ready")
        answers = text_list(item.get("answer_points", []), f"{path}.answer_points", required=status == "ready")
        linked_slide = item.get("linked_slide")
        backup_slide = item.get("backup_slide")
        if status == "ready":
            require(isinstance(linked_slide, int) and linked_slide in by_number, f"{path}.linked_slide: must reference an existing slide")
            require(by_number[linked_slide]["role"] != "backup_qa", f"{path}.linked_slide: link the primary discussion slide, not only a backup")
        evidence_raw = item.get("evidence", [])
        require(isinstance(evidence_raw, list), f"{path}.evidence: expected array")
        evidence = [normalize_evidence(ev, base_dir, f"{path}.evidence[{j}]", source_cache, warnings) for j, ev in enumerate(evidence_raw)]
        if status == "ready":
            require(bool(evidence), f"{path}.evidence: a ready answer must cite source evidence")
        if backup_slide is not None:
            require(status == "ready", f"{path}.backup_slide: unresolved answers cannot claim a ready backup")
            require(isinstance(backup_slide, int) and backup_slide in by_number, f"{path}.backup_slide: must reference an existing slide")
            target = by_number[backup_slide]
            require(target["role"] == "backup_qa", f"{path}.backup_slide: target must have role backup_qa")
            require(question_id in target["question_ids"], f"{path}.backup_slide: target slide question_ids must include {question_id}")
        questions.append({
            "id": question_id,
            "category": category,
            "status": status,
            "question": question,
            "answer_points": answers,
            "evidence": evidence,
            "linked_slide": linked_slide,
            "backup_slide": backup_slide,
            "rationale": rationale,
        })
    for slide in slides:
        if slide["role"] != "backup_qa":
            continue
        for question_id in slide["question_ids"]:
            matches = [q for q in questions if q["id"] == question_id]
            require(bool(matches), f"slide {slide['slide_number']}: unknown question_id {question_id}")
            require(matches[0]["backup_slide"] == slide["slide_number"], f"slide {slide['slide_number']}: question {question_id} does not point back to this backup slide")
    return questions


def slide_evidence(slide: dict[str, Any]) -> list[dict[str, Any]]:
    return [*slide["evidence"], *(image["evidence"] for image in slide["images"])]


def unique_source_labels(slides: list[dict[str, Any]], questions: list[dict[str, Any]]) -> dict[str, str]:
    """Use basenames unless sources collide; then use shortest unique path suffixes."""
    sources = sorted({
        evidence["source_path"]
        for evidence in [*(ev for slide in slides for ev in slide_evidence(slide)), *(ev for question in questions for ev in question["evidence"])]
    })
    groups: dict[str, list[str]] = {}
    for source in sources:
        groups.setdefault(Path(source).name, []).append(source)
    labels: dict[str, str] = {}
    for basename, group in groups.items():
        if len(group) == 1:
            labels[group[0]] = basename
            continue
        for source in group:
            parts = Path(source).parts
            chosen = Path(source).as_posix()
            others = [other for other in group if other != source]
            for depth in range(2, len(parts) + 1):
                suffix = Path(*parts[-depth:]).as_posix()
                if all(Path(*Path(other).parts[-depth:]).as_posix() != suffix for other in others):
                    chosen = suffix
                    break
            labels[source] = chosen
    return labels


def v1_evidence(evidence: dict[str, Any], source_labels: dict[str, str]) -> dict[str, str]:
    return {
        "file": source_labels[evidence["source_path"]],
        "locator": evidence["locator"],
        "supports": evidence["supports"],
    }


def qa_note_block(question: dict[str, Any], source_labels: dict[str, str]) -> str:
    lines = [f"问答 {question['id']}（{question['category']}）：{question['question']}", "回答要点："]
    lines.extend(f"{index}. {answer}" for index, answer in enumerate(question["answer_points"], start=1))
    lines.append("来源：")
    lines.extend(
        f"- {source_labels[evidence['source_path']]} — {evidence['locator']}：{evidence['supports']}"
        for evidence in question["evidence"]
    )
    return "\n".join(lines)


def project_sources_and_qa(
    build_slides: list[dict[str, Any]],
    planned_slides: list[dict[str, Any]],
    questions: list[dict[str, Any]],
) -> tuple[dict[str, str], list[int]]:
    """Project unique source labels and embed every ready answer in PPT notes."""
    source_labels = unique_source_labels(planned_slides, questions)
    by_number = {planned["slide_number"]: build for planned, build in zip(planned_slides, build_slides, strict=True)}
    for planned_slide, build_slide in zip(planned_slides, build_slides, strict=True):
        build_slide["evidence"] = [v1_evidence(evidence, source_labels) for evidence in planned_slide["evidence"]]
        build_slide["images"] = [
            {
                "path": image["path"],
                "box": image["box"],
                "alt_text": image["alt_text"],
                "evidence": v1_evidence(image["evidence"], source_labels),
            }
            for image in planned_slide["images"]
        ]
    targets: set[int] = set()
    for question in questions:
        if question["status"] != "ready":
            continue
        block = qa_note_block(question, source_labels)
        slide_numbers = [question["linked_slide"]]
        if question["backup_slide"] is not None:
            slide_numbers.append(question["backup_slide"])
        for slide_number in slide_numbers:
            slide = by_number[slide_number]
            slide["notes"] = (slide["notes"] + "\n\n" if slide["notes"] else "") + block
            slide["notes_optional"] = False
            targets.add(slide_number)
    return source_labels, sorted(targets)


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def compile_plan(raw: dict[str, Any], base_dir: Path, spec_path: Path) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, str]], dict[str, Any]]:
    require(isinstance(raw, dict), "spec must be a JSON object")
    require(raw.get("schema_version") == SCHEMA_VERSION, f"schema_version must be {SCHEMA_VERSION}")
    mode = raw.get("mode", "build")
    require(mode in {"build", "edit"}, "mode must be build or edit")
    clear_template_slides = raw.get("clear_template_slides", True) is True
    require(mode == "edit" or clear_template_slides, "v2 build requires clear_template_slides: true because retained template pages would invalidate planned slide-number, Q&A and evidence offsets; legacy v1 retains the old behavior")
    case_id = text(raw.get("case_id"), "case_id")
    goal_raw = raw.get("report_goal")
    require(isinstance(goal_raw, dict), "report_goal: object required")
    report_goal = {key: text(goal_raw.get(key), f"report_goal.{key}") for key in ("outcome", "success_criterion", "conclusion_policy")}
    audience = text(raw.get("audience"), "audience")
    profile_raw = raw.get("audience_profile")
    require(isinstance(profile_raw, dict), "audience_profile: object required")
    audience_profile = {
        "prior_knowledge": text(profile_raw.get("prior_knowledge"), "audience_profile.prior_knowledge"),
        "concerns": text_list(profile_raw.get("concerns"), "audience_profile.concerns"),
        "terminology_policy": text(profile_raw.get("terminology_policy"), "audience_profile.terminology_policy"),
        "evidence_depth": text(profile_raw.get("evidence_depth"), "audience_profile.evidence_depth"),
    }
    narrative_raw = raw.get("narrative")
    require(isinstance(narrative_raw, dict), "narrative: object required")
    narrative = {key: text(narrative_raw.get(key), f"narrative.{key}") for key in ("arc", "rationale")}
    duration = finite_number(raw.get("duration_minutes"), "duration_minutes")
    max_slides = raw.get("max_slides")
    require(isinstance(max_slides, int) and not isinstance(max_slides, bool) and max_slides > 0, "max_slides: positive integer required")
    slides_raw = raw.get("slides")
    require(isinstance(slides_raw, list) and slides_raw, "slides: non-empty array required")
    require(len(slides_raw) <= max_slides, f"slide count {len(slides_raw)} exceeds max_slides {max_slides}; backups count toward the limit")
    warnings: list[str] = []
    source_cache: dict[str, tuple[str | None, str | None]] = {}
    planned_slides: list[dict[str, Any]] = []
    build_slides: list[dict[str, Any]] = []
    for index, item in enumerate(slides_raw):
        planned, build = normalize_slide(item, index, mode, base_dir, source_cache, warnings)
        planned_slides.append(planned)
        build_slides.append(build)
    numbers = [slide["slide_number"] for slide in planned_slides]
    require(len(numbers) == len(set(numbers)), "slides: duplicate final slide_number")
    primary_seconds = sum(slide["time_seconds"] for slide in planned_slides if slide["role"] != "backup_qa")
    require(primary_seconds <= duration * 60 + 1e-9, f"primary slide time budget {primary_seconds:g}s exceeds duration {duration:g} minutes; backups are not allocated presentation time")
    exclusions = normalize_exclusions(raw.get("excluded_content", []))
    template_value = raw.get("template" if mode == "build" else "source_deck")
    resolved_deck = None
    if template_value:
        _, resolved_deck = resolve_input_file(template_value, base_dir, "template" if mode == "build" else "source_deck")
    elif mode == "edit":
        raise PlanError("source_deck is required in edit mode")
    if mode == "edit":
        try:
            from pptx import Presentation
        except ImportError as exc:
            raise PlanError("v2 edit requires python-pptx to verify full final-deck coverage") from exc
        final_slide_count = len(Presentation(str(resolved_deck)).slides)
        expected_numbers = list(range(1, final_slide_count + 1))
        require(sorted(numbers) == expected_numbers, f"v2 edit requires one planning entry for every final slide 1..{final_slide_count}; use legacy v1 edit for a deliberately partial patch")
    questions = normalize_questions(raw.get("questions"), planned_slides, base_dir, source_cache, warnings)
    present_categories = {q["category"] for q in questions}
    missing_categories = [category for category in QA_CATEGORIES if category not in present_categories]
    require(not missing_categories, "questions: no record for categories: " + ", ".join(missing_categories) + "; use a status/rationale record rather than inventing an answer")
    source_labels, qa_note_targets = project_sources_and_qa(build_slides, planned_slides, questions)
    title = text(raw.get("title"), "title")
    planned = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "mode": mode,
        "title": title,
        "audience": audience,
        "report_goal": report_goal,
        "audience_profile": audience_profile,
        "narrative": narrative,
        "duration_minutes": duration,
        "max_slides": max_slides,
        "template": str(resolved_deck) if mode == "build" and resolved_deck else None,
        "source_deck": str(resolved_deck) if mode == "edit" and resolved_deck else None,
        "clear_template_slides": clear_template_slides,
        "slides": planned_slides,
        "questions": questions,
        "source_display_labels": source_labels,
        "qa_note_slide_numbers": qa_note_targets,
        "excluded_content": exclusions,
        "source_spec": str(spec_path.resolve()),
        "source_spec_sha256": sha256(spec_path),
    }
    build = {
        "schema_version": BUILD_SCHEMA_VERSION,
        "case_id": case_id,
        "mode": mode,
        "template": str(resolved_deck) if mode == "build" and resolved_deck else None,
        "source_deck": str(resolved_deck) if mode == "edit" and resolved_deck else None,
        "clear_template_slides": clear_template_slides,
        "title": title,
        "audience": audience,
        "duration_minutes": duration,
        "max_slides": max_slides,
        "slides": build_slides,
    }
    role_counts = Counter(slide["role"] for slide in planned_slides)
    expected_roles = {"problem", "method", "result", "limitation", "conclusion"}
    missing_roles = sorted(expected_roles - set(role_counts))
    if missing_roles:
        warnings.append("Narrative has no explicit pages for roles: " + ", ".join(missing_roles) + "; justify through exclusions or review whether this is intentional")
    ready_questions = [q for q in questions if q["status"] == "ready"]
    unresolved_questions = [q for q in questions if q["status"] != "ready"]
    all_evidence = [evidence for slide in planned_slides for evidence in slide_evidence(slide)] + [evidence for q in questions for evidence in q["evidence"]]
    evidence_counts = Counter(evidence["excerpt_check"] for evidence in all_evidence)
    coverage = {
        "schema_version": "academic-presentation-coverage/v1",
        "case_id": case_id,
        "status": "structurally_valid",
        "source_spec_sha256": planned["source_spec_sha256"],
        "audience": audience,
        "report_outcome": report_goal["outcome"],
        "slide_count": len(planned_slides),
        "primary_slide_count": sum(slide["role"] != "backup_qa" for slide in planned_slides),
        "backup_slide_count": role_counts["backup_qa"],
        "max_slides": max_slides,
        "duration_minutes": duration,
        "planned_primary_seconds": primary_seconds,
        "remaining_primary_seconds": duration * 60 - primary_seconds,
        "role_counts": dict(sorted(role_counts.items())),
        "slide_sequence": [
            {"slide": s["slide_number"], "role": s["role"], "title": s["title"], "goal": s["goal"], "audience_need": s["audience_need"], "time_seconds": s["time_seconds"]}
            for s in planned_slides
        ],
        "qa": {
            "record_count": len(questions),
            "ready_count": len(ready_questions),
            "unresolved_count": len(unresolved_questions),
            "ready_categories": sorted({q["category"] for q in ready_questions}),
            "unresolved_categories": sorted({q["category"] for q in unresolved_questions}),
            "ready_answers_embedded_in_slide_notes": len(ready_questions),
            "note_target_slides": qa_note_targets,
        },
        "evidence": {
            "anchor_count": len(all_evidence),
            "excerpt_status_counts": dict(sorted(evidence_counts.items())),
            "scope": "File existence/hash and supplied excerpt matching are checked. Scientific support, claim strength and visual evidence still require actual source review.",
        },
        "excluded_content_count": len(exclusions),
        "warnings": sorted(set(warnings)),
        "semantic_review_required": [
            "Verify every title/claim/number/unit/figure and qualifier against the actual source.",
            "Review whether page order, terminology and evidence depth fit this specific audience.",
            "Inspect every rendered PNG and all Q&A answers; structural validity is not scientific certification.",
        ],
    }
    return planned, build, questions, exclusions, coverage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True, help="academic-deck-spec/v2 JSON")
    parser.add_argument("--out", type=Path, required=True, help="planning artifact output directory")
    args = parser.parse_args()
    try:
        spec_path = args.spec.resolve()
        require(spec_path.is_file(), f"spec not found: {args.spec}")
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        planned, build, questions, exclusions, coverage = compile_plan(raw, spec_path.parent, spec_path)
        args.out.mkdir(parents=True, exist_ok=True)
        outputs = {
            "presentation_plan.json": planned,
            "build_spec.json": build,
            "coverage_report.json": coverage,
        }
        for filename, payload in outputs.items():
            (args.out / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        qa_fields = ["question_id", "category", "status", "question", "answer_points", "evidence_file", "evidence_locator", "supports", "linked_slide", "backup_slide", "rationale"]
        qa_rows: list[dict[str, Any]] = []
        for question in questions:
            base = {
                "question_id": question["id"], "category": question["category"], "status": question["status"],
                "question": question["question"], "answer_points": " | ".join(question["answer_points"]),
                "linked_slide": question["linked_slide"] if question["linked_slide"] is not None else "",
                "backup_slide": question["backup_slide"] if question["backup_slide"] is not None else "",
                "rationale": question["rationale"],
            }
            if question["evidence"]:
                for evidence in question["evidence"]:
                    qa_rows.append({**base, "evidence_file": planned["source_display_labels"][evidence["source_path"]], "evidence_locator": evidence["locator"], "supports": evidence["supports"]})
            else:
                qa_rows.append({**base, "evidence_file": "", "evidence_locator": "", "supports": ""})
        write_csv(args.out / "qa_map.csv", qa_fields, qa_rows)
        decision_fields = ["decision", "slide", "title", "role", "goal", "audience_need", "source_files", "evidence_locators", "content", "reason", "time_seconds"]
        decision_rows: list[dict[str, Any]] = []
        for slide in planned["slides"]:
            evidence_items = slide_evidence(slide)
            decision_rows.append({
                "decision": "included", "slide": slide["slide_number"], "title": slide["title"], "role": slide["role"],
                "goal": slide["goal"], "audience_need": slide["audience_need"],
                "source_files": " | ".join(sorted({planned["source_display_labels"][e["source_path"]] for e in evidence_items})),
                "evidence_locators": " | ".join(f"{planned['source_display_labels'][e['source_path']]} — {e['locator']}" for e in evidence_items),
                "content": slide["claim"], "reason": slide["include_reason"], "time_seconds": slide["time_seconds"],
            })
        for item in exclusions:
            decision_rows.append({
                "decision": "excluded", "slide": "", "title": "", "role": "", "goal": "", "audience_need": "",
                "source_files": item["source_file"], "evidence_locators": item["locator"],
                "content": item["content"], "reason": item["reason"], "time_seconds": "",
            })
        write_csv(args.out / "content_decisions.csv", decision_fields, decision_rows)
        summary = {
            "status": "planned",
            "case_id": planned["case_id"],
            "build_spec": str((args.out / "build_spec.json").resolve()),
            "coverage": str((args.out / "coverage_report.json").resolve()),
            "qa_rows": len(qa_rows),
            "warnings": coverage["warnings"],
            "next": "Build build_spec.json with deck_engine.py, render all slides, then complete the required scientific and visual review.",
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (PlanError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
