# Source proof, SVG amendment, and result contract

## Source proof

```bash
python3 scripts/proof.py --spec /app/work/figure_spec.json --out /app/work/proof
```

`proof.py` reads all source anchors from diagram, chart, text, and composite panels. It verifies that files exist, PDF quotes and page locators can be found, and CSV row/column locators resolve. It records source hashes in `evidence_index.json` and separates blocking, warning, and manual-review findings. PDF extraction failure is an honest tool limitation, not evidence of scientific correctness.

## SVG amendment

```bash
python3 scripts/amend.py --svg /app/work/source-copy.svg --changes /app/work/changes.json --out /app/work/amended
python3 scripts/figure_engine.py render-svg --svg /app/work/amended/figure.svg --out /app/output --dpi 300
```

Each change requires an `id` and, for text edits, an exact `expect` old value. Supported properties are text, fill, stroke, font-size, x, y, transform, and d. The tool writes `edit_ledger.json` with source and edited hashes. The source file is never modified.

## Result contract

```bash
python3 scripts/finalize.py --case /input/case.json --output-dir /app/output \
  --status complete --uncertainty "..." --change-log "..."
```

The tool copies `case_id`, passes through fields declared by `output_contract`, attaches available artifacts and hashes, and writes `/app/output/result.json`. It does not guess hidden schemas or invent scientific results.
