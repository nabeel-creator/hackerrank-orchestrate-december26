# Final Decision-Quality Audit — Pre-Submission

> **Audit Scope:** Strictly read-only audit of `code/optimization/budget_optimizer.py`, `code/analytics/metric_engine.py`, `code/evaluation/main.py`, `code/creative/inspector.py`, and all 500 existing rows in `output.csv`. No submission artifacts (`output.csv`, `code.zip`, `chat_transcript.zip`, `evaluation/evaluation.md`, `evaluation/usage_report.md`) were modified.

---

## 1. Optimizer Mathematical Formulation

Let $\mathcal{E} \subseteq \mathcal{A} \times \mathcal{S}$ be the set of **allocation-eligible** $(a, s)$ pairs, where:
- $s \in \mathcal{S}$ has `eligible == 1`,
- `(a, s)` has `secondary.status == "confirmed"` and `secondary.meets_limit is True`,
- `(a, s)` has `primary.status == "confirmed"` and `primary.value is not None`,
- `ad_limit` (latest with `effective_on <= as_of` and `reported_on <= as_of`) does not set `max_spend_usd <= 0` or `remaining_capacity <= 0`,
- efficiency score $w_{a,s} > 0$.

Decision variables: $x_{a,s} \in \mathbb{R}_{\ge 0}$ (USD allocated to ad $a$ in scope $s$).

$$\max_{x} \sum_{(a,s) \in \mathcal{E}} w_{a,s} \, x_{a,s}$$

subject to:
1. **Total budget:** $\sum_{(a,s) \in \mathcal{E}} x_{a,s} \le B$ (`request.budget_usd`)
2. **Scope caps:** $\sum_{a : (a,s) \in \mathcal{E}} x_{a,s} \le C_s$ for each $s \in \mathcal{S}$ with `scope.max_spend_usd` $= C_s$
3. **Ad-scope upper bounds:** $0 \le x_{a,s} \le u_{a,s} = \min(B, C_s, L_{a,s})$, where $L_{a,s}$ is `ad_limit.max_spend_usd` (if present).

### Objective Translation ($w_{a,s}$)
- **`cost_per_outcome` (418/500 cases):** $w_{a,s} = \frac{1}{\text{CPA}_{a,s}} = \frac{\text{qualifying\_outcomes}_{a,s}}{\text{spend}_{a,s}}$ (expected confirmed outcomes per USD).
- **`max_confirmed_outcomes` (30/500 cases):** $w_{a,s} = \frac{\text{qualifying\_outcomes}_{a,s}}{\text{spend}_{a,s}}$.
- **`net_value` (52/500 cases):** $w_{a,s} = \frac{\text{qualifying\_outcomes}_{a,s} \cdot v_{a,s} - \text{spend}_{a,s}}{\text{spend}_{a,s}}$, where $v_{a,s}$ is unit net contribution. Only candidates with $w_{a,s} > 0$ are admitted.

---

## 2. Proof & Limitations of Optimality

- **Exactness under the linear model:** Each variable $x_{a,s}$ appears in **at most one** scope constraint ($\sum_{a} x_{a,s} \le C_s$) and **one** global budget constraint ($\sum x_{a,s} \le B$). This forms a **laminar family** (polymatroid) of constraints. By polymatroid greedy optimality, sorting $(a,s) \in \mathcal{E}$ in descending order of $w_{a,s}$ and allocating $\min(u_{a,s}, C_s - \text{used}_s, B - \text{used}_{\text{total}})$ yields the **exact global LP optimum**.
- **Dataset check on `ad_limits`:** In `dataset/ad_limits.sqlite`, 0 rows have `remaining_capacity IS NOT NULL AND max_spend_usd IS NULL`, 18 rows have both (`ad-limit_01` has `max_spend_usd=55.0, remaining_capacity=12`; the other 17 have `max_spend_usd=0.0, remaining_capacity=0`). Thus `remaining_capacity` does not introduce unmodeled integer-unit bottlenecks.
- **Modeling Limitations:**
  1. **Constant marginal return:** Assumes historical $\text{CPA}$ / outcomes-per-dollar remains constant up to $u_{a,s}$ (no diminishing-returns curve is modeled).
  2. **Point-estimate optimization:** Uncertainty/confidence intervals are not penalized in $w_{a,s}$ (though empirical audit found **0** cases in the 500 outputs where a low-sample variant $\le 3$ outcomes beat a $\ge 10$-outcome variant).

---

## 3. Objective Alignment by Campaign Type

- **`cost_per_outcome` (418 cases) & `max_confirmed_outcomes` (30 cases):** Fully aligned; both maximize expected confirmed outcomes per USD under secondary limits.
- **`net_value` (52 cases):** **Partial alignment gap discovered.**
  - **42/52 cases** either had `outcome_value_usd` in the CSV or per-ad contribution in `question` and were allocated properly.
  - **10/52 cases** (`case_59`, `case_145`, `case_245`, `case_282`, `case_291`, `case_343`, `case_346`, `case_470`, `case_518`, `case_626`) have `outcome_value_usd = ""` in `marketing_requests.csv` and store their signed per-order contribution inside `ad_limits.reason` (e.g., `case_59` `ad-limit_737`: *"Contribution is $9.20 per qualifying order, after merchandise and fulfillment costs and before the per-order incentive"*). Because `metric_engine.py` only checked `request.outcome_value_usd` and `question` text, all 10 cases marked `primary.status = "unavailable"` and left 100% of their budget unallocated.

---

## 4. Evaluator Independence Assessment (`code/evaluation/main.py`)

### What IS Independently Verified
- Direct read-only SQLite queries across all 8 databases with `as_of` cutoff enforcement.
- Independent recomputation of **secondary** metric numerators, denominators, rates, `status`, and `meets_limit`.
- Independent verification of `scope.eligible == 1`, `scope.max_spend_usd`, `ad_limits.max_spend_usd`, budget reconciliation (`sum(alloc) + unalloc == budget`), and `source_id` existence/cutoff.
- Output schema, JSON array parsing, and 500-case ID coverage.

### Where Independence Is Incomplete (Shared Blind Spots)
1. **Primary metric & optimality not recomputed:** `evaluation/main.py` checks `decision_metrics_json` secondary metrics and checks that allocations are *feasible*, but does **not** recompute `primary.value` (`cost_per_outcome`, `net_value`, `max_confirmed_outcomes`) or verify that the allocation is optimal / non-zero when an eligible profitable option exists. That is why the 10 `net_value` cases above scored `PASS` in `evaluation/evaluation.md`.
2. **Test-cost / deadline fields in `comparisons_json`:** `evaluation/main.py` checks `comparison_id` validity for `analyzed` tests, but does not independently verify `estimated_cost_usd` or `fits_deadline` on `proposed` tests.
3. **Creative claims:** Checks `ad_variant_id` existence in `ads.sqlite`, not visual accuracy of `creative_recommendations_json`.

---

## 5. Creative Intelligence Limitations (Offline Mode)

- **Determinable from metadata:** `ad_copy`, `cta`, `media_path`, `media_type` (`text_only` / `image` / `video`), and SHA-256 `content_hash`.
- **Determinable from `video_segment_metrics.sqlite`:** Exact timestamp ranges (`segment_start_ms`–`segment_end_ms`), playback retention (`playbacks_at_start` → `playbacks_at_end`), and segment `cta_clicks`.
- **Unavailable without live VLM (`GEMINI_API_KEY`):** Actual visual scene composition, objects, on-screen text overlays, and visual differences between image/video variants. In offline mode, `CreativeInspector` honestly sets `observed_via="metadata_only"` and does not fabricate visual details.

---

## 6. Targeted Stress Test Results (Read-Only)

All 8 stress-test scenarios executed cleanly in-memory:
1. **Zero & tiny budgets (`$0.0`, `$0.5`, `$1.0`):** `alloc = 0.0, 0.5, 1.0`; `unalloc = 0.0` (exact reconciliation).
2. **Conflicting caps (`scope=100`, `ad_limit=40`, `budget=200`):** `alloc = 40.0`, `unalloc = 160.0` (tighter cap enforced).
3. **Pending outcome (`count=None`):** `status = "pending"`, `alloc = 0.0` (not treated as 0).
4. **Multiple snapshots (`reported_on` `<=` vs `>` `as_of`):** Selected `o1` (`reported_on <= as_of`), ignored future `o2`.
5. **Boundary `effective_on > as_of` (`reported_on <= as_of`):** Selected `l1` (`effective_on=2026-06-10`), ignored `l2` (`effective_on=2026-06-11`).
6. **Ineligible high-performing variant (`eligible=0` with 5x better CPA):** Excluded; allocated only to `s_ok`.
7. **Secondary `>=` operator at exact boundary (`90.0% >= 90.0%`):** `meets_limit = True`.
8. **Negative `net_value` (`-$30` on `$50` spend):** Excluded; `alloc = 0.0`, `unalloc = 100.0`.

---

## 7. Cases With Potential Decision-Quality Weaknesses

- **Critical (10 cases):** `case_59`, `case_145`, `case_245`, `case_282`, `case_291`, `case_343`, `case_346`, `case_470`, `case_518`, `case_626` — all `net_value` requests where signed per-order contribution is stated in `ad_limits.reason` rather than `marketing_requests.csv` or `question`. Currently output `allocations_json = []` instead of booking the positive-contribution placement.
- **Zero-allocation justified (1 case):** `case_429` (`cost_per_outcome`, `$140` budget) — legitimately unallocated because no eligible candidate has confirmed passing primary/secondary metrics by `as_of`.
- **Full / Partial allocations (489 cases):** 369 full-budget allocations, 120 partial allocations (leaving unallocated balance due to scope/`ad_limit` caps).

---

## 8. Prioritized Findings Summary

- **Critical:**
  1. `metric_engine.py` does not parse signed per-order contribution terms from `ad_limits.reason` (affects **10/500** `net_value` cases).
  2. `evaluation/main.py` does not recompute `primary.value` or check allocation optimality/non-triviality, allowing those 10 under-allocated cases to pass.
- **Moderate:**
  3. Creative & comparison synthesis ran in deterministic offline mode (`creative_recs=273`, `proposed_tests=97`) without live Gemini VLM/LLM visual scene inspection.
  4. `evaluation/main.py` does not independently verify `estimated_cost_usd` / `fits_deadline` on `proposed` comparisons.
- **Low:**
  5. Optimizer assumes constant marginal return up to spend caps (no diminishing-returns curve in dataset).

---

## 9. Final Honest Assessment of Competition Readiness

- **Structural, temporal, and constraint safety:** **Very strong (500/500)** — zero schema errors, zero future-data leakage, zero cap/eligibility violations, and 37/37 exact matches on the sample set.
- **Economic optimality:** **490/500 strong; 10/500 `net_value` cases leave profitable budget unallocated** due to missing `ad_limits.reason` contribution parsing. Fixing that single parser gap (and updating `evaluation/main.py` to recompute `primary.value`) would meaningfully improve competition score on those 10 cases.

**Audit complete. Awaiting your approval before making any code fixes or regenerating submission artifacts.**
