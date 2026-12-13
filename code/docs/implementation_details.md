# Implementation Details

## 1. Module Responsibilities
- `config/settings.py`: Pydantic-settings configuration loading `code/.env` (`GEMINI_API_KEY`, model names, `OFFLINE_MODE`).
- `models/`: Strict Pydantic contracts for `MarketingRequest`, SQLite evidence rows, `VariantScopePerformance`, `CampaignContext`, `OptimizationResult`, and `CampaignPlanOutput` (matching `dataset/output_json.md`).
- `data/database.py`: Read-only SQLite connection pool (`?mode=ro`) reusing connections across requests.
- `data/temporal.py`: `as_of` cutoff enforcement (`delivery_date <= as_of`, `reported_on <= as_of`, `effective_on <= as_of`) and latest-snapshot selection for multi-snapshot tables (`outcome_reports`, `secondary_reports`, `ad_limits`).
- `data/retrieval.py`: Parameterized SQLite queries and cached markdown brief parser (`dataset/campaign_briefs/*.md`).
- `data/request_parser.py`: Deterministic extraction of question-embedded overrides (per-ad contribution USD, test arm costs/fees, test deadlines, creative/test/peer flags).
- `analytics/metric_engine.py`: Pooled numerator/denominator metric calculations, zero-denominator safety, pending vs. confirmed status handling, and allocation eligibility rules.
- `analytics/experiment_analysis.py`: Aggregates multi-delivery A/B arms, checks secondary limits per arm, and detects multi-factor confounding.
- `optimization/budget_optimizer.py`: Exact constrained LP solver for disjoint scope caps + total budget + per-(ad, scope) caps.
- `creative/inspector.py`: Content-hash cached creative inspection (`creative_cache.json`) separating deterministic metadata/video segment metrics from optional Gemini VLM calls.
- `agent/synthesis.py` & `agent/pipeline.py`: Combines deterministic allocations/metrics with LLM-synthesized rationale, creative recommendations, comparisons, and verified `evidence_refs`.

## 2. Optimization Method & Limitations
Because every `(ad_id, scope_id)` variable belongs to at most one `scope_id` and all variables share one global `budget_usd` constraint, the constraint matrix forms a laminar family (polymatroid). Sorting eligible candidates by descending efficiency per USD (`1/CPA`, `net_value/spend`, or `outcomes/spend`) and greedily allocating up to `min(ad_scope_cap, remaining_scope_cap, remaining_budget)` achieves the exact global LP optimum without external solver overhead.
*Limitation:* Assumes constant marginal return up to the spend cap (no diminishing-returns curve is provided in the dataset).
