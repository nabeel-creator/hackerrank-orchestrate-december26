# Data Flow

```text
MarketingRequest (CSV row)
   │
   ▼
request_parser.py ──► ParsedRequestOverrides (per-ad values, test pricing, flags)
   │
   ▼
retrieval.py + temporal.py (as_of cutoff)
   ├── campaign_briefs/*.md ──► CampaignBrief
   ├── case_scopes.sqlite   ──► eligible & ineligible scopes (+ peer scopes)
   ├── ads.sqlite           ──► campaign ads vs. peer ads
   ├── delivery_report.sqlite (delivery_date <= as_of)
   ├── outcome_reports.sqlite (latest reported_on <= as_of)
   ├── secondary_reports.sqlite (latest reported_on <= as_of)
   ├── ad_limits.sqlite     (latest effective_on & reported_on <= as_of)
   ├── ab_tests.sqlite      (reported_on <= as_of)
   └── video_segment_metrics.sqlite (reported_on <= as_of)
   │
   ▼
metric_engine.py + experiment_analysis.py + creative/inspector.py
   │
   ▼
CampaignContext ──► budget_optimizer.py ──► OptimizationResult (allocations + unallocated)
   │                                              │
   └──────────────────────┬───────────────────────┘
                          ▼
               agent/synthesis.py (LLM + Pydantic + deterministic fallback)
                          │
                          ▼
               CampaignPlanOutput ──► output.csv
```
