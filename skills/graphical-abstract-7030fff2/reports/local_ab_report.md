# Local synthetic A/B report

## Scope

This comparison uses the same Python runtime, Matplotlib export path, 12×7 inch canvas, 300 DPI setting, and synthetic source locators. The baseline is `examples/synthetic_chart_spec.json`; the candidate is `examples/synthetic_figure_spec.json`. It is a deterministic local technical comparison, not an official benchmark, hidden-case score, or scientific review.

| Measure | Baseline standalone chart | Candidate graphical abstract |
|---|---:|---:|
| Kind | `chart` | `graphical_abstract` |
| Panels | 0 | 4 |
| Narrative roles covered | 0 of 4 | 4 of 4 |
| Source-mapped element rows | 2 | 11 |
| Editable SVG | Yes | Yes |
| PDF and PNG exports | Yes | Yes |
| Normalized spec | Yes | Yes |
| Panel-aware element map | No | Yes |
| Technical report | Yes | Yes |

The candidate panel order is `question → method → result → conclusion`. It includes two diagram panels, one real-value bar-chart panel, and one source-scoped text panel. The rendered preview was visually checked for panel labels, ordering, text readability, chart axes, conclusion scope, and absence of obvious clipping or overlap.

The candidate also retains the current validation improvements: numeric-string acceptance, aggregated errors, duplicate-connection rejection, self-loop rejection, unknown-node reporting, legend consistency warnings, and tolerant wrap validation. `scripts/proof.py` confirms the synthetic positive validates, the full composite builds, and the duplicate-connection negative case exits with status 2.

Re-running the candidate build produced the same output hashes under the configured `SOURCE_DATE_EPOCH=0`; this demonstrates byte-stable exports for the local synthetic input, not reproducibility for every possible source or Matplotlib version.

Artifacts are retained at `../../../regression/graphical-abstract-7030fff2/` relative to the skill root:

- `baseline/` and `baseline_preview.png`
- `candidate/` and `candidate_preview.png`
- `finalized/` and `figure_spec.amended.json`
- `proof.json`
