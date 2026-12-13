# Step 2 Validation Report

## Summary (37 Sample Cases)
- **Dataset:** `dataset/sample_marketing_requests.csv` vs. `dataset/sample_output.csv`
- **Mode:** Deterministic offline validation (`validate_sample_set(offline=True)`)
- **Total cases processed:** 37
- **Cases passed (schema, financial, evidence):** 37 / 37
- **Cases failed:** 0
- **Exact allocation matches vs. `sample_output.csv`:** 37 / 37
- **Exact `unallocated_budget_usd` matches:** 37 / 37
- **Primary & secondary metric value mismatches:** 0
- **Output schema errors:** 0
- **Allocation / cap / eligibility violations:** 0

## Key Findings & Fixes Implemented During Step 2
1. **Python `code` package shadowing:** Running `pytest` from `code/` initially failed because `code/__init__.py` shadowed Python's stdlib `code` module (`pdb.py`). Removed `code/__init__.py`, converted internal imports to direct package imports (`from agent...`, `from data...`, etc.), and added `code/pytest.ini` (`pythonpath = .`). Both `python code/main.py` and `pytest` now pass cleanly.
2. **Exact LP optimization without heavy C/Fortran dependencies:** Replaced `scipy.optimize.linprog` with an exact laminar-matroid greedy LP solver (`optimization/budget_optimizer.py`), eliminating a 35MB `scipy` install while guaranteeing the exact LP global optimum for disjoint scope caps + total budget.
3. **Multi-snapshot temporal filtering:** `temporal.py` filters `reported_on <= as_of` and `effective_on <= as_of` and selects the latest snapshot per `(delivery_id, event/metric)` and `(scope_id, ad_id)`, reproducing all 37 sample metric values and allocations with 0 mismatches.

## Known Limitations
- **API Key not configured in environment:** `GEMINI_API_KEY` is not yet set in `code/.env`, so Step 2 validation ran in deterministic `--offline` mode. In Step 3, setting `GEMINI_API_KEY` will enable Gemini LLM synthesis and cached VLM creative inspection for richer `creative_recommendations_json`, `comparisons_json`, and `rationale` text while keeping all deterministic allocations and metrics locked.
- **Evaluator (`code/evaluation/main.py`):** Full 500-case independent evaluation and `evaluation/usage_report.md` generation are scoped for Step 3.
