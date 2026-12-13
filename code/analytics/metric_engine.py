"""Deterministic metric calculation engine with temporal & denominator safety."""

from collections import defaultdict
from typing import Optional

from models.evidence import (
    AdLimit,
    AdRecord,
    CaseScope,
    DeliveryRecord,
    OutcomeReport,
    SecondaryReport,
)
from models.metrics import (
    MetricStatus,
    PrimaryMetricValue,
    SecondaryMetricValue,
    VariantScopePerformance,
)
from models.request import MarketingRequest, ParsedRequestOverrides


def evaluate_secondary_limit(
    value: Optional[float], operator: str, limit: float
) -> Optional[bool]:
    """Check whether a measured secondary metric value satisfies the client limit."""
    if value is None:
        return None
    if operator == "<=":
        return value <= limit
    if operator == ">=":
        return value >= limit
    raise ValueError(f"Unsupported secondary operator: {operator}")


def compute_variant_scope_performances(
    request: MarketingRequest,
    overrides: ParsedRequestOverrides,
    scopes: list[CaseScope],
    ads: list[AdRecord],
    deliveries: list[DeliveryRecord],
    latest_outcomes: dict[tuple[str, str], OutcomeReport],
    latest_secondary: dict[tuple[str, str], SecondaryReport],
    latest_limits: dict[tuple[str, str], AdLimit],
) -> list[VariantScopePerformance]:
    """Aggregate deliveries and reports per (ad_id, scope_id) and compute primary/secondary metrics."""
    scope_map = {s.scope_id: s for s in scopes}
    ad_map = {a.ad_id: a for a in ads}

    grouped: dict[tuple[str, str], list[DeliveryRecord]] = defaultdict(list)
    for d in deliveries:
        if d.scope_id in scope_map and d.ad_id in ad_map:
            grouped[(d.ad_id, d.scope_id)].append(d)

    results: list[VariantScopePerformance] = []
    for (ad_id, scope_id), delivs in sorted(grouped.items()):
        scope = scope_map[scope_id]
        delivs_sorted = sorted(delivs, key=lambda x: x.delivery_id)
        delivery_ids = [d.delivery_id for d in delivs_sorted]
        delivery_dates = sorted({d.delivery_date for d in delivs_sorted})
        impressions = sum(d.impressions for d in delivs_sorted)
        clicks = sum(d.clicks for d in delivs_sorted)
        spend_usd = round(sum(d.spend_usd for d in delivs_sorted), 2)

        source_ids: list[str] = [scope.scope_id] + delivery_ids

        # Aggregate primary outcomes for request.success_event
        outcome_reps = [
            latest_outcomes[(did, request.success_event)]
            for did in delivery_ids
            if (did, request.success_event) in latest_outcomes
        ]
        outcome_status: MetricStatus
        qualifying_outcomes: Optional[int] = None
        outcome_settles_on: Optional[str] = None

        if len(outcome_reps) == len(delivery_ids) and len(outcome_reps) > 0:
            if any(r.count is None for r in outcome_reps):
                outcome_status = "pending"
                settles = [r.settles_on for r in outcome_reps if r.settles_on]
                outcome_settles_on = max(settles) if settles else None
            else:
                outcome_status = "confirmed"
                qualifying_outcomes = sum(r.count for r in outcome_reps if r.count is not None)
            source_ids.extend(r.report_id for r in outcome_reps)
        elif len(outcome_reps) > 0:
            outcome_status = "partial_window"
            source_ids.extend(r.report_id for r in outcome_reps)
        else:
            outcome_status = "unavailable"

        # Aggregate secondary metric from pooled numerator & denominator
        sec_reps = [
            latest_secondary[(did, request.secondary_metric)]
            for did in delivery_ids
            if (did, request.secondary_metric) in latest_secondary
        ]
        sec_status: MetricStatus
        sec_value: Optional[float] = None
        sec_num: Optional[int] = None
        sec_den: Optional[int] = None
        sec_window: Optional[int] = None
        sec_settles_on: Optional[str] = None

        if len(sec_reps) == len(delivery_ids) and len(sec_reps) > 0:
            sec_window = max(r.window_days for r in sec_reps)
            if any(r.numerator is None or r.denominator is None for r in sec_reps):
                sec_status = "pending"
                settles = [r.settles_on for r in sec_reps if r.settles_on]
                sec_settles_on = max(settles) if settles else None
            else:
                sec_num = sum(r.numerator for r in sec_reps if r.numerator is not None)
                sec_den = sum(r.denominator for r in sec_reps if r.denominator is not None)
                if sec_den == 0:
                    sec_status = "unavailable"
                else:
                    sec_status = "confirmed"
                    sec_value = round(100.0 * sec_num / sec_den, 2)
            source_ids.extend(r.report_id for r in sec_reps)
        elif len(sec_reps) > 0:
            sec_status = "partial_window"
            source_ids.extend(r.report_id for r in sec_reps)
        else:
            sec_status = "unavailable"

        meets_limit = (
            evaluate_secondary_limit(sec_value, request.secondary_operator, request.secondary_limit_pct)
            if sec_status == "confirmed"
            else None
        )
        secondary_metric_obj = SecondaryMetricValue(
            name=request.secondary_metric,
            value=sec_value,
            unit="percent",
            status=sec_status,
            operator=request.secondary_operator,
            limit=request.secondary_limit_pct,
            meets_limit=meets_limit,
            numerator=sec_num,
            denominator=sec_den,
            window_days=sec_window,
            settles_on=sec_settles_on,
        )

        # Compute primary metric according to request.objective
        net_val: Optional[float] = None
        net_val_per_spend: Optional[float] = None
        outcomes_per_spend: Optional[float] = None

        if request.objective == "cost_per_outcome":
            if outcome_status == "confirmed" and qualifying_outcomes is not None and qualifying_outcomes > 0:
                p_val = round(spend_usd / qualifying_outcomes, 2)
                p_status: MetricStatus = "confirmed"
                outcomes_per_spend = qualifying_outcomes / spend_usd if spend_usd > 0 else None
            elif outcome_status == "pending":
                p_val, p_status = None, "pending"
            else:
                p_val, p_status = None, "unavailable"
            primary_obj = PrimaryMetricValue(
                name="cost_per_outcome", value=p_val, unit="USD", status=p_status
            )
        elif request.objective == "net_value":
            unit_contrib = overrides.per_ad_contribution_usd.get(ad_id)
            if unit_contrib is None and request.outcome_value_usd is not None:
                unit_contrib = request.outcome_value_usd - (request.incentive_cost_usd or 0.0)
            if outcome_status == "confirmed" and qualifying_outcomes is not None and unit_contrib is not None:
                net_val = round(qualifying_outcomes * unit_contrib - spend_usd, 2)
                p_val = net_val
                p_status = "confirmed"
                net_val_per_spend = net_val / spend_usd if spend_usd > 0 else None
                outcomes_per_spend = qualifying_outcomes / spend_usd if spend_usd > 0 else None
            elif outcome_status == "pending":
                p_val, p_status = None, "pending"
            else:
                p_val, p_status = None, "unavailable"
            primary_obj = PrimaryMetricValue(
                name="net_value", value=p_val, unit="USD", status=p_status
            )
        else:  # max_confirmed_outcomes
            if outcome_status == "confirmed" and qualifying_outcomes is not None:
                p_val = float(qualifying_outcomes)
                p_status = "confirmed"
                outcomes_per_spend = qualifying_outcomes / spend_usd if spend_usd > 0 else None
            elif outcome_status == "pending":
                p_val, p_status = None, "pending"
            else:
                p_val, p_status = None, "unavailable"
            primary_obj = PrimaryMetricValue(
                name="max_confirmed_outcomes", value=p_val, unit="outcomes", status=p_status
            )

        # Ad limit and allocation eligibility
        ad_limit = latest_limits.get((scope_id, ad_id))
        if ad_limit is not None:
            source_ids.append(ad_limit.limit_id)

        eligible_for_alloc = True
        exclusion_reason: Optional[str] = None
        effective_max_spend: Optional[float] = request.budget_usd

        if scope.eligible != 1:
            eligible_for_alloc = False
            exclusion_reason = f"Scope {scope_id} is ineligible (eligible={scope.eligible})."
        elif ad_limit is not None and ad_limit.max_spend_usd is not None and ad_limit.max_spend_usd <= 0:
            eligible_for_alloc = False
            exclusion_reason = f"Ad limit {ad_limit.limit_id} sets max_spend_usd=0: {ad_limit.reason}"
        elif ad_limit is not None and ad_limit.remaining_capacity is not None and ad_limit.remaining_capacity <= 0:
            eligible_for_alloc = False
            exclusion_reason = f"Ad limit {ad_limit.limit_id} has remaining_capacity=0: {ad_limit.reason}"
        elif secondary_metric_obj.status != "confirmed":
            eligible_for_alloc = False
            exclusion_reason = f"Secondary metric {request.secondary_metric} is {secondary_metric_obj.status}."
        elif secondary_metric_obj.meets_limit is not True:
            eligible_for_alloc = False
            exclusion_reason = (
                f"Secondary metric {secondary_metric_obj.value}% fails "
                f"{request.secondary_operator} {request.secondary_limit_pct}%."
            )
        elif primary_obj.status != "confirmed" or primary_obj.value is None:
            eligible_for_alloc = False
            exclusion_reason = f"Primary metric {primary_obj.name} is {primary_obj.status}."
        elif request.objective == "net_value" and (net_val_per_spend is None or net_val_per_spend <= 0):
            eligible_for_alloc = False
            exclusion_reason = "Net value per dollar of spend is non-positive."

        if eligible_for_alloc:
            caps = [request.budget_usd]
            if scope.max_spend_usd is not None:
                caps.append(scope.max_spend_usd)
            if ad_limit is not None and ad_limit.max_spend_usd is not None:
                caps.append(ad_limit.max_spend_usd)
            effective_max_spend = max(0.0, min(caps))
            if effective_max_spend <= 0:
                eligible_for_alloc = False
                exclusion_reason = "Effective spend cap is 0."
        else:
            effective_max_spend = 0.0

        results.append(
            VariantScopePerformance(
                ad_id=ad_id,
                scope=scope,
                delivery_ids=delivery_ids,
                delivery_dates=delivery_dates,
                impressions=impressions,
                clicks=clicks,
                spend_usd=spend_usd,
                qualifying_outcomes=qualifying_outcomes,
                outcome_status=outcome_status,
                outcome_settles_on=outcome_settles_on,
                primary=primary_obj,
                secondary=secondary_metric_obj,
                ad_limit=ad_limit,
                effective_max_spend_usd=effective_max_spend,
                net_value_usd=net_val,
                net_value_per_spend=net_val_per_spend,
                outcomes_per_spend=outcomes_per_spend,
                eligible_for_allocation=eligible_for_alloc,
                exclusion_reason=exclusion_reason,
                source_ids=sorted(set(source_ids)),
            )
        )

    return results
