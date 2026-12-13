"""LLM synthesis engine with Pydantic validation, bounded retries, and deterministic fallback."""

import json
import time
from typing import Optional
from pydantic import BaseModel, Field

from agent.usage_tracker import UsageTracker
from config.settings import Settings
from models.allocation import OptimizationResult
from models.campaign import CampaignContext
from models.output import (
    CampaignPlanOutput,
    ComparisonItem,
    CreativeRecommendationItem,
    DecisionMetricItem,
    DecisionMetricPrimary,
    DecisionMetricSecondary,
    EvidenceRefItem,
    ScopeRef,
)


class SynthesisPayload(BaseModel):
    """Structured fields synthesized by the LLM (never overrides allocations or metrics)."""

    creative_recommendations: list[CreativeRecommendationItem] = Field(default_factory=list)
    comparisons: list[ComparisonItem] = Field(default_factory=list)
    evidence_refs: list[EvidenceRefItem] = Field(default_factory=list)
    rationale: str


def build_decision_metrics(context: CampaignContext) -> list[DecisionMetricItem]:
    """Deterministically convert VariantScopePerformance list into DecisionMetricItem list."""
    items: list[DecisionMetricItem] = []
    # Include eligible scopes first; also include ineligible scopes only if no eligible scopes exist
    perfs = [p for p in context.performances if p.scope.eligible == 1]
    if not perfs:
        perfs = list(context.performances)

    for p in perfs:
        items.append(
            DecisionMetricItem(
                ad_variant_id=p.ad_id,
                scope=ScopeRef(scope_id=p.scope.scope_id),
                spend_usd=p.spend_usd,
                qualifying_outcomes=p.qualifying_outcomes,
                primary=DecisionMetricPrimary(
                    name=p.primary.name,
                    value=p.primary.value,
                    unit=p.primary.unit,
                    status=p.primary.status,
                ),
                secondary=DecisionMetricSecondary(
                    name=p.secondary.name,
                    value=p.secondary.value,
                    unit=p.secondary.unit,
                    status=p.secondary.status,
                    operator=p.secondary.operator,
                    limit=p.secondary.limit,
                    meets_limit=p.secondary.meets_limit,
                ),
            )
        )
    return items


def collect_valid_source_ids(context: CampaignContext) -> set[str]:
    """Return the exact set of real source IDs present in context."""
    valid = {context.request.case_id, context.request.campaign_id}
    for s in context.eligible_scopes + context.ineligible_scopes:
        valid.add(s.scope_id)
    for a in context.campaign_ads + context.peer_ads:
        valid.add(a.ad_id)
    for p in context.performances + context.peer_performances:
        valid.update(p.source_ids)
    for ab in context.ab_tests:
        valid.update(ab.source_ids)
    for segs in context.video_segments.values():
        for seg in segs:
            valid.add(seg.segment_report_id)
    return valid


def deterministic_synthesis(
    context: CampaignContext, opt_result: OptimizationResult
) -> SynthesisPayload:
    """Grounded deterministic synthesis used offline or as fallback."""
    comparisons: list[ComparisonItem] = []
    for ab in context.ab_tests:
        comparisons.append(
            ComparisonItem(
                status="analyzed",
                comparison_id=ab.comparison_id,
                arms=[a.arm_id for a in ab.arms],
                varied=ab.varied or ["variant creative"],
                held_fixed=ab.held_fixed or ["audience", "placement"],
                finding=ab.finding,
            )
        )

    if context.overrides.mentions_proposed_test or any(ab.confounded for ab in context.ab_tests):
        est_cost = context.overrides.test_total_cost_usd
        avail = opt_result.unallocated_budget_usd if est_cost is not None else None
        fits_budget = (avail >= est_cost) if (est_cost is not None and avail is not None) else None
        comparisons.append(
            ComparisonItem(
                status="proposed",
                comparison_id=None,
                arms=["current control", "isolated treatment variant"],
                varied=["single target creative or copy element"],
                held_fixed=["eligible audience", "placement", "CTA", "spend per arm"],
                decision_rule=(
                    f"Switch if primary {context.request.objective} improves and "
                    f"{context.request.secondary_metric} stays {context.request.secondary_operator} "
                    f"{context.request.secondary_limit_pct}% after results settle."
                ),
                estimated_cost_usd=est_cost,
                available_for_test_usd=avail,
                fits_budget=fits_budget,
            )
        )

    creative_recs: list[CreativeRecommendationItem] = []
    if context.overrides.mentions_creative and opt_result.allocations:
        top_ad_id = opt_result.allocations[0].ad_variant_id
        obs = context.creative_observations.get(top_ad_id)
        segs = context.video_segments.get(top_ad_id, [])
        ref = None
        if segs:
            best_seg = max(segs, key=lambda s: s.cta_clicks or 0)
            ref = f"{best_seg.segment_start_ms/1000:.1f}s-{best_seg.segment_end_ms/1000:.1f}s"
        elif obs and obs.ad_copy:
            ref = obs.ad_copy[:120]
        creative_recs.append(
            CreativeRecommendationItem(
                ad_variant_id=top_ad_id,
                element="video opening" if segs else "ad creative",
                proposed_change="Test an opening or copy variation grounded in the highest-engagement segment while holding audience and offer fixed.",
                reference=ref,
                source_id=top_ad_id,
            )
        )

    evidence_refs: list[EvidenceRefItem] = [
        EvidenceRefItem(
            source_id=context.request.case_id,
            detail=f"Objective {context.request.objective}, budget ${context.request.budget_usd}, as_of {context.request.as_of}.",
        )
    ]
    seen = {context.request.case_id}
    for p in context.performances:
        for sid in p.source_ids:
            if sid not in seen:
                seen.add(sid)
                evidence_refs.append(
                    EvidenceRefItem(
                        source_id=sid,
                        detail=f"Evidence record for {p.ad_id} in {p.scope.scope_id}.",
                    )
                )
    for ab in context.ab_tests:
        if ab.comparison_id not in seen:
            seen.add(ab.comparison_id)
            evidence_refs.append(
                EvidenceRefItem(source_id=ab.comparison_id, detail=ab.finding[:180])
            )

    if opt_result.allocations:
        alloc_desc = ", ".join(
            f"${a.allocation_usd:g} to {a.ad_variant_id} in {a.scope.scope_id}"
            for a in opt_result.allocations
        )
        rationale = (
            f"Allocated {alloc_desc}, leaving ${opt_result.unallocated_budget_usd:g} unallocated "
            f"under eligible scope/ad caps and {context.request.secondary_metric} "
            f"{context.request.secondary_operator} {context.request.secondary_limit_pct}%."
        )
    else:
        rationale = (
            f"Hold ${opt_result.unallocated_budget_usd:g} unallocated as of {context.request.as_of}: "
            "no eligible ad-scope combination has confirmed passing primary and secondary metrics."
        )

    return SynthesisPayload(
        creative_recommendations=creative_recs,
        comparisons=comparisons,
        evidence_refs=evidence_refs[:30],
        rationale=rationale,
    )


class SynthesisEngine:
    """Synthesizes structured recommendations via Gemini (with Pydantic validation & fallback)."""

    def __init__(self, settings: Settings, usage_tracker: UsageTracker) -> None:
        self.settings = settings
        self.usage_tracker = usage_tracker
        prompt_path = settings.prompts_dir / "synthesis_system.md"
        self.system_prompt = (
            prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""
        )

    def synthesize(
        self, context: CampaignContext, opt_result: OptimizationResult
    ) -> CampaignPlanOutput:
        """Build final validated CampaignPlanOutput."""
        decision_metrics = build_decision_metrics(context)
        valid_source_ids = collect_valid_source_ids(context)

        payload: Optional[SynthesisPayload] = None
        if self.settings.llm_enabled:
            payload = self._call_llm_with_retries(context, opt_result, decision_metrics, valid_source_ids)

        if payload is None:
            payload = deterministic_synthesis(context, opt_result)

        # Filter evidence_refs strictly to real source_ids in context
        filtered_refs = [
            ref for ref in payload.evidence_refs if ref.source_id in valid_source_ids
        ]
        if not filtered_refs:
            filtered_refs = [
                EvidenceRefItem(
                    source_id=context.request.case_id,
                    detail=f"Request {context.request.case_id} as_of {context.request.as_of}.",
                )
            ]

        return CampaignPlanOutput(
            case_id=context.request.case_id,
            allocations=opt_result.allocations,
            unallocated_budget_usd=opt_result.unallocated_budget_usd,
            decision_metrics=decision_metrics,
            creative_recommendations=payload.creative_recommendations,
            comparisons=payload.comparisons,
            evidence_refs=filtered_refs,
            rationale=payload.rationale,
        )

    def _call_llm_with_retries(
        self,
        context: CampaignContext,
        opt_result: OptimizationResult,
        decision_metrics: list[DecisionMetricItem],
        valid_source_ids: set[str],
    ) -> Optional[SynthesisPayload]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.settings.effective_api_key)
        compact_input = {
            "request": context.request.model_dump(),
            "overrides": context.overrides.model_dump(),
            "brief_summary": context.brief.summary if context.brief else "",
            "allocations": [a.model_dump() for a in opt_result.allocations],
            "unallocated_budget_usd": opt_result.unallocated_budget_usd,
            "decision_metrics": [m.model_dump() for m in decision_metrics],
            "excluded_candidates": [
                c.model_dump() for c in opt_result.candidate_logs if not c.eligible
            ],
            "ab_tests": [ab.model_dump() for ab in context.ab_tests],
            "creative_observations": {
                k: v.model_dump() for k, v in context.creative_observations.items()
            },
            "valid_source_ids": sorted(valid_source_ids),
        }
        user_msg = json.dumps(compact_input, ensure_ascii=False)

        for attempt in range(self.settings.max_llm_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = client.models.generate_content(
                    model=self.settings.gemini_text_model,
                    contents=user_msg,
                    config=types.GenerateContentConfig(
                        system_instruction=self.system_prompt,
                        response_mime_type="application/json",
                        response_schema=SynthesisPayload,
                        temperature=0.0,
                    ),
                )
                latency = time.perf_counter() - t0
                um = getattr(resp, "usage_metadata", None)
                self.usage_tracker.record(
                    model=self.settings.gemini_text_model,
                    input_tokens=getattr(um, "prompt_token_count", 0) or 0 if um else 0,
                    output_tokens=getattr(um, "candidates_token_count", 0) or 0 if um else 0,
                    purpose="synthesis",
                    latency_s=latency,
                    retries=attempt,
                )
                return SynthesisPayload.model_validate_json(resp.text)
            except Exception:
                self.usage_tracker.record_failure(self.settings.gemini_text_model)
        return None
