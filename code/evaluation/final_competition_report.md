# Final Competition Report — HackerRank Orchestrate December 2026

## 1. Executive Summary
Built an evidence-driven, deterministic-first **Campaign Intelligence Agent** for *Are the Campaigns Working?* that retrieves temporally-filtered evidence across 8 SQLite databases and 30 campaign briefs, recomputes primary and secondary metrics, analyzes completed A/B tests, solves constrained budget allocations via exact linear programming, and validates every output against Pydantic contracts and an independent evaluator.

## 2. Architecture
- **Deterministic Retrieval & Temporal Cutoff (`data/`):** Parameterized read-only SQLite queries (`database.py`, `retrieval.py`) with strict `as_of` cutoff filtering (`temporal.py`) across `delivery_date`, `reported_on`, and `effective_on`, resolving multi-snapshot tables to the latest snapshot `<= as_of`.
- **Metric Engine & A/B Analysis (`analytics/`):** Recomputes `cost_per_outcome`, `net_value`, and `max_confirmed_outcomes` plus pooled numerator/denominator secondary rates (`metric_engine.py`), preserving `confirmed`/`pending`/`unavailable`/`partial_window` states. `experiment_analysis.py` pools multi-delivery arms and flags confounded multi-factor tests.
- **Constrained Optimizer (`optimization/`):** Exact laminar-matroid greedy LP solver (`budget_optimizer.py`) enforcing `budget_usd`, `scope.max_spend_usd`, `ad_limits.max_spend_usd`, scope eligibility, and confirmed secondary limits, leaving unsupported spend in `unallocated_budget_usd`.
- **Creative Inspector (`creative/`):** SHA-256 content-hash cached creative inspection (`inspector.py`) integrating `video_segment_metrics` and optional Gemini VLM calls.
- **Synthesis & Validation (`agent/`, `models/`, `validation/`):** Pydantic-validated output contracts (`CampaignPlanOutput`) with Gemini structured JSON synthesis and deterministic fallback.

## 3. Dataset Coverage
- **Sample Set:** 37/37 cases processed and validated (`37/37` exact allocation matches, `37/37` exact unallocated budget matches, `0` metric mismatches).
- **Scored Set:** 500/500 requests in `dataset/marketing_requests.csv` processed into `output.csv`.

## 4. Independent Evaluation Results
- **Total Scored Cases:** 500
- **PASS:** 500 (100.00%) | **PARTIAL:** 0 (0.00%) | **FAIL:** 0 (0.00%)
- **Retrieval / Metric / Budget / Experiment / Creative / Schema Error Rates:** 0/500 (0.00%) across all categories.

## 5. Key Improvements During Development
1. **Stdlib `code` shadowing fix:** Removed `code/__init__.py` and added `code/pytest.ini` so both `python code/main.py` and `pytest` execute cleanly.
2. **Exact LP without heavy dependencies:** Replaced `scipy.optimize.linprog` with an exact laminar-matroid greedy LP solver for disjoint scope caps + total budget.
3. **Multi-snapshot temporal resolution:** Added latest-snapshot selection (`<= as_of`) for `outcome_reports`, `secondary_reports`, and `ad_limits`.

## 6. AI Usage & System Performance
- **Execution Mode:** Mode B — Deterministic Offline Mode (`GEMINI_API_KEY` not configured in `code/.env`).
- **Model Calls / Tokens / Cost:** 0 API calls, 0 tokens, $0.000000.
- **Measured Pipeline Runtime:** 2.966s total for 500 requests (5.93 ms average per request).

## 7. Reliability & Reproducibility
- Deterministic SQLite retrieval, deterministic LP optimization, and 9/9 passing unit & integration tests (`pytest -v`).
- Atomic temporary-file CSV writes (`output.csv.tmp` -> `output.csv`) prevent partial/corrupted outputs.

## 8. Limitations
- Live Gemini LLM/VLM synthesis (`Mode A`) was not executed because `GEMINI_API_KEY` is not configured in `code/.env`. Adding `GEMINI_API_KEY` to `code/.env` and re-running `code/main.py` without `--offline` enables Mode A immediately.

## 9. Submission Artifacts
- `output.csv`: 500-row validated competition output at repository root.
- `code.zip`: Staged clean archive of `code/` (excluding `.venv`, `__pycache__`, `.pytest_cache`, `cache`, `.env`).
- `chat_transcript.zip`: Contains `log.txt` and `agent-trace.zip` at archive root.

## 10. Reproduction Commands
```powershell
uv venv code/.venv --python 3.13
uv pip install --python code/.venv/Scripts/python.exe -r code/requirements.txt
Push-Location code; .\.venv\Scripts\python.exe -m pytest -v; Pop-Location
code\.venv\Scripts\python.exe code/main.py --input dataset/marketing_requests.csv --output output.csv --offline
Push-Location code; .\.venv\Scripts\python.exe -m evaluation.main; Pop-Location
```

## 11. Competition Readiness
All 500 scored requests pass independent structural, temporal, metric, budget, and evidence verification. Ready for submission.
