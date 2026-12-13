# Final Output Validation (`output.csv`)

## Verification Summary
- **File:** `output.csv` (repository root)
- **Encoding & Line Endings:** UTF-8, LF (`\n`, 0 `\r\n` occurrences)
- **Header Match:** Exact 8-column header (`case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`)
- **Row Count:** 500 data rows, 500 unique `case_id`s matching `dataset/marketing_requests.csv` in exact order (0 missing, 0 duplicates, 0 unexpected)
- **JSON Syntax:** 2,500/2,500 JSON cells parse cleanly as valid JSON arrays
- **Independent Evaluator (`evaluation/main.py`):** 500/500 PASS (0 PARTIAL, 0 FAIL) across retrieval, temporal cutoff (`as_of`), metric recomputation, budget/scope/ad-limit reconciliation, experiment reasoning, creative references, and schema compliance.

## Limitations
- Executed in **Mode B: Deterministic Offline Mode** (`GEMINI_API_KEY` not configured in `code/.env`). All deterministic allocations, metrics, A/B arm analyses, and grounded recommendations are verified; live Gemini LLM/VLM prose/visual enrichment was not run.
