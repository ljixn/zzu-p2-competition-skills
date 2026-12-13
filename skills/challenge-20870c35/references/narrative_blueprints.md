# Audience-led research narrative

Use these patterns after reading the actual case instructions and research materials. They reorganize evidence-backed page cards; they do not determine scientific content from an audience label or supply results for an unknown paper.

## 1. Establish the source-supported cards

Extract only what the material supports: research question, method or progress, primary result, comparison/control when present, limitation and warranted conclusion. For every card, retain its exact source file, figure/table/page locator, numerical values, units and claim-strength boundary. A missing result or control is a limitation of the current material, not a reason to invent one.

The cover and any backup pages count toward the case's slide limit. Reserve time for the primary result and its evidential qualification rather than giving all sections equal space.

## 2. Select an order from the listener's task

| Listener's actual task | Default content-page order | What the listener should resolve early |
|---|---|---|
| Evidence review or methodological evaluation | `result` → `method` → `comparison` when supported → `limitation` → `conclusion` | What was found, how strong it is, and which design features constrain it |
| Research group meeting focused on methods or progress | `context` or `question` → `method` → `result` → `limitation` → `conclusion` | What the method/progress means and which evidence is available now |
| Defense centered on the research question and innovation boundary | `question` → `method` → `result` or `comparison` → `limitation` → `conclusion` | Why the question matters and what the study actually establishes |

Adapt the order when the case specifies otherwise. `comparison` requires a real control, comparator or repeated observation; omit it otherwise. Do not insert background merely to imitate a paper's section order. Conversely, when a result depends on a definition, estimate or mechanism unfamiliar to the specified listeners, give the necessary method/definition first even on an evidence-led path.

## 3. Attach three lightweight tags to each page

In the existing `academic-deck-spec/v1`, add:

- `narrative_role`: one of `cover`, `context`, `question`, `method`, `result`, `comparison`, `limitation`, `conclusion`, `backup`.
- `audience_question`: the single question this page answers for the specified listener, not a generic topic heading; at most 240 characters.
- `seconds`: a positive integer for the planned talk time of each main page. Keep the sum of main-page seconds within `duration_minutes`; reserve any question period required by the case. A `backup` page may omit `seconds` or record a response time, which is not counted in the main-talk total.

For substantive content pages, provide all three. Cover pages normally need only `cover` and a short time label. When any tag is used, incomplete tags on other requested content pages produce warnings so an early partial deck remains editable but cannot be mistaken for a fully covered narrative plan.

The builder prepends these tags to the actual PPTX speaker notes under `[Narrative]`, then preserves the authored transition, emphasis and qualification text. It also writes the role sequence and timing coverage to `technical_report.json`. In edit mode, coverage refers only to requested edit entries, not to untouched slides.

Tags must agree with the title, claim, figure and evidence. They are not a substitute for reading the paper or judging narrative quality. A `result` tag does not turn an opinion into a result, and a `limitation` tag must not be used to hide or overstate missing evidence.

## 4. Keep the original build path

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" build --spec /app/work/deck_spec.json --out /app/output
python3 "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --out /app/output/rendered --dpi 150
```

The example `examples/synthetic_narrative_spec.json` demonstrates only an evidence-review sequence and note injection. Replace its audience, audience questions, titles, claims, values, sources, locators, timing and page count with current-case content. For a group meeting or defense, rearrange the source-supported cards according to the listener's actual task. Never reuse its synthetic A/B observations as if they were findings in the user's material.

Inspect the rendered page order and notes after saving. Check that the sequence serves the specified listener, no supporting card contradicts the visible conclusion, the main talk fits its duration, and backup pages do not consume its speaking time. Structural tag coverage alone does not establish scientific correctness or presentation quality.
