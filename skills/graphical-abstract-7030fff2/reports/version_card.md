# Version card

| Field | Value |
|---|---|
| Skill | `graphical-abstract-7030fff2` |
| Version | `composite-restored-20261215` |
| Restoration basis | Git commits `12eafb0` and `691ab3b` |
| Validation basis | Current commit `8334229` hardening retained |
| Status | Implemented; local regression passed |
| Commit status | Public commit `51009ad2c1efd38661b30133efd1cecb4914e204` |
| Official score claim | None |

## Change summary

- Restored `kind: graphical_abstract` normalization and rendering for non-overlapping question, method, result, and conclusion panels.
- Restored nested diagram/chart rendering, panel-scoped SVG element IDs, panel-aware `element_map.csv`, and panel metadata in the technical report.
- Restored the composite synthetic example and full reference contract.
- Added `scripts/proof.py`, `scripts/amend.py`, and `scripts/finalize.py`.
- Added the standalone synthetic chart baseline, local A/B report, and this version card.

## Local regression

- Python syntax compilation: passed for all four scripts.
- Composite validation: passed.
- Composite build: passed with SVG, PDF, PNG, normalized spec, element map, and technical report.
- Amendment and finalization: passed; `change_record` propagated to the final technical report.
- Validation negative: duplicate connection rejected with exit code 2.
- Visual check: candidate preview inspected; four-panel composition readable with no obvious clipping or overlap.

## Boundaries

The local A/B uses synthetic data only. It does not measure official judge scores, model requests, scientific correctness on real papers, or cross-platform font availability. Scientific semantics and final visual quality still require case-specific review.
