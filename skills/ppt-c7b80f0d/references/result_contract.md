# Result contract validation

Use this check before final delivery when the case provides a machine-readable output contract:

```bash
python3 scripts/result_contract.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --output-dir /app/output
```

The checker verifies that `result.case_id` matches the current case, all declared contract fields exist, required `status`, `uncertainty`, and `change_log` values are non-empty, referenced artifacts exist, and declared hashes match. It intentionally does not guess hidden schemas or certify scientific fidelity; the Agent must still perform source and rendered-page review.
