# Audience-aware presentation planning contract

`plan_deck.py` compiles `academic-deck-spec/v2` into the stable `academic-deck-spec/v1` accepted by `deck_engine.py`. Planning uses Python 3; full `v2 edit` additionally uses the already declared `python-pptx` dependency to verify final-deck coverage. Optional source excerpts in PDFs are checked with `pdftotext` when available. The planner does not replace scientific, narrative or visual judgement.

## Required workflow

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/plan_deck.py" \
  --spec /app/work/deck_spec.json \
  --out /app/output/planning
python3 "$SKILL_ROOT/scripts/deck_engine.py" build \
  --spec /app/output/planning/build_spec.json \
  --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" \
  --deck /app/output/presentation.pptx \
  --out /app/output/rendered --dpi 150
```

Do not build the original v2 JSON directly with `deck_engine.py`; build the generated `planning/build_spec.json`. The v2 plan must describe the final full deck. Legacy v1 remains available for small source-preserving patches when a full re-plan is outside the case request.

For `v2 build`, `clear_template_slides` must remain `true`: retained template pages would shift planned slide numbers and invalidate Q&A/evidence offsets that the stable v1 engine does not offset. Preserve the template's masters/layouts/theme but remove its example slides. `v2 edit` requires one planning entry for every final source-deck slide and verifies the complete slide-number sequence; use legacy `v1 edit` for a deliberately partial patch instead of calling an edit subset full-deck coverage.

## Planning objects

### Report goal

- `report_goal.outcome`: what the audience should understand, judge or be able to discuss after the talk.
- `report_goal.success_criterion`: an observable completion criterion, not an aspiration such as “make a good presentation”.
- `report_goal.conclusion_policy`: permitted claim strength and mandatory limits for this material.

### Audience

`audience` is the case's audience label. `audience_profile` requires:

- `prior_knowledge`: knowledge that can be assumed and knowledge that cannot;
- `concerns`: anticipated audience priorities or objections;
- `terminology_policy`: terms to define, replace or retain;
- `evidence_depth`: which methods, controls, numerical details and limitations need to be shown.

Do not copy one deck across audiences. Change page roles/order, explanation, evidence selection or Q&A as justified by the profile; fixed slide proportions are not a universal rule.

### Narrative and slides

`narrative.arc` summarizes the actual presentation route; `narrative.rationale` explains why that route serves the goal and audience rather than the paper's section order.

Each slide requires a `role`: `title`, `background`, `problem`, `method`, `result`, `limitation`, `conclusion`, `summary`, `backup_qa` or `other`. Primary slides have positive `time_seconds`; backup slides use zero unless the case explicitly allocates time to them. The sum of primary-slide allocations cannot exceed `duration_minutes`. All slides, including backups, count toward `max_slides`.

For every non-title content page provide:

- one concise claim-oriented `title` of at most 60 display units (wide/full-width characters count twice); move secondary detail into bullets or notes instead of allowing a multi-line title to invade body content—the threshold is a planning guard, not a rendering guarantee;
- one `claim`, with `claim_strength`, `scope` and `strength_rationale`;
- `goal`, `audience_need` and `include_reason` explaining why this page belongs in this talk;
- source `evidence` with file, precise locator, exact supported element, and `evidence_type`;
- `delivery.transition` plus useful `emphasis`, `qualification` or `additional_notes` that do not repeat visible text;
- normal v1 `layout`, `bullets`, `images`, `body_box` and `show_evidence` fields where needed.

Claim strengths are `descriptive`, `associational`, `causal`, `interpretive`, `hypothesis`, `limitation` or `not_applicable`. A causal page additionally requires a source-specific `causal_basis`; this field forces an explicit basis but does not prove causality. Evidence types are `experimental_result`, `observational_result`, `correlational_analysis`, `source_text`, `author_interpretation`, `research_hypothesis`, `external_background` and `figure_or_table`.

An evidence exception requires both `evidence_optional: true` and `evidence_omission_reason`. Do not use the exception to conceal missing support.

### Source excerpts and review

An optional `source_excerpt` is checked against UTF-8 text or text extracted by `pdftotext -layout`, after whitespace normalization. A second comparison removes layout whitespace only between CJK characters, so a Chinese line break does not cause a false mismatch; English whitespace is not globally deleted. A genuine mismatch is a hard failure. When no extractor is available, the plan records `not_checked`; it never treats an unverified excerpt as matched. `source_review` can record the actual source inspection performed, while `coverage_report.json` still requires scientific review. Image evidence uses the same file-existence, type, excerpt and hash checks as text evidence and is included in coverage counts.

Source hashes bind the plan to the supplied version. They establish identity, not factual support. Slide footers use the source basename for legibility. If sources from different directories share a basename, footers and mappings use the shortest unique parent-path suffix rather than conflating them. Full input paths, hashes and display labels remain in `presentation_plan.json`.

### Questions and backup slides

`questions` must contain records for all four categories: `mechanism`, `data`, `controls` and `limitations`.

A `ready` record requires:

- unique `id` and a concrete `question`;
- nonempty `answer_points` and source `evidence`;
- `linked_slide` pointing to the primary slide used for the answer;
- optional `backup_slide` pointing to a slide with `role: backup_qa` and this question ID in its `question_ids`.

If source material is insufficient or a category is genuinely irrelevant, use `status: insufficient_source` or `not_applicable` and give `rationale`; do not invent an answer. Backup slides also require their own evidence and delivery notes. For each `ready` question, the compiler appends its ID, question, answer points and source locators to the linked primary slide's speaker notes and to any linked backup slide. Consequently, answer revisions change the actual PPTX even when companion files are not retained. Keep unresolved gaps explicit in `result.json`; they are not converted into fabricated ready answers.

### Content decisions

`excluded_content` records material deliberately left off the main pages. Each item requires `locator`, `content` and `reason`; `source_file` is recommended. Reasons should concern audience, time, redundancy or evidence status, not merely “not important”. Included pages and exclusions are emitted together in `content_decisions.csv`; included rows aggregate actual source files and evidence locators, while excluded rows retain their declared `source_file` and `locator`.

## Emitted artifacts

- `presentation_plan.json`: normalized v2 plan with source identities, timings, rationale and Q&A links;
- `build_spec.json`: fully resolved v1 build/edit input;
- `coverage_report.json`: page/time/role/QA/evidence coverage and explicit semantic-review requirements;
- `qa_map.csv`: answer points and source anchors for each question;
- `content_decisions.csv`: inclusion and exclusion rationale.

`structurally_valid` means the plan satisfies these deterministic checks. It does not mean the science is correct, the narrative is effective or the rendering is usable. After building, compare every claim, number, unit, figure and qualifier with the actual sources; inspect every rendered PNG; record real defects and corrections in `result.json` and the change log.

`examples/synthetic_presentation_plan.json` is a synthetic interface example containing placeholder files, not a formal case, scientific evidence or a pre-generated answer.
