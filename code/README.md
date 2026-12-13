# Campaign Intelligence Agent (`code/`)

Deterministic-first hybrid AI agent for the HackerRank Orchestrate December 2026 challenge (*Are the Campaigns Working?*).

## Setup

```bash
uv venv code/.venv --python 3.13
uv pip install --python code/.venv/Scripts/python.exe -r code/requirements.txt
```

Copy `code/.env.example` to `code/.env` and set `GEMINI_API_KEY` (optional: pass `--offline` to run deterministic-only mode without API calls).

## Run Commands

- **Single case (debug):**
  ```bash
  code/.venv/Scripts/python.exe code/main.py --input dataset/sample_marketing_requests.csv --output code/cache/debug.csv --case-id case_01 --offline
  ```
- **Validate all 37 sample cases:**
  ```bash
  Push-Location code; .\.venv\Scripts\python.exe -m validation.sample_validator; Pop-Location
  ```
- **Run full unit & integration test suite:**
  ```bash
  Push-Location code; .\.venv\Scripts\python.exe -m pytest -v; Pop-Location
  ```
- **Full scored run (Step 3):**
  ```bash
  code/.venv/Scripts/python.exe code/main.py --input dataset/marketing_requests.csv --output output.csv
  ```

## Architecture Summary

- **Deterministic Retrieval & Temporal Cutoff (`data/`):** Parameterized read-only SQLite queries across all 8 databases, filtering `delivery_date`, `reported_on`, and `effective_on <= as_of` and selecting the latest snapshot per `(delivery_id, event/metric)` and `(scope_id, ad_id)`.
- **Metric Engine & A/B Analysis (`analytics/`):** Recomputes primary (`cost_per_outcome`, `net_value`, `max_confirmed_outcomes`) and secondary metrics from pooled numerators/denominators, distinguishing `confirmed`, `pending`, `unavailable`, and `partial_window` states.
- **Constrained Budget Optimizer (`optimization/`):** Exact laminar-matroid greedy LP solver maximizing objective efficiency per USD under `budget_usd`, `scope.max_spend_usd`, and `ad_limits.max_spend_usd` while leaving unsupported spend in `unallocated_budget_usd`.
- **Creative Inspector (`creative/`):** SHA-256 content-hash cached inspection of ad copy, CTAs, images, and videos (`video_segment_metrics` + optional Gemini VLM).
- **Synthesis (`agent/`):** Gemini structured JSON synthesis validated by Pydantic (`SynthesisPayload`) with deterministic fallback, strict `source_id` grounding, and real API token/cost tracking (`UsageTracker`).
