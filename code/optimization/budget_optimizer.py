"""Deterministic constrained budget optimizer under scope, ad, and metric constraints."""

from collections import defaultdict

from models.allocation import OptimizationCandidateLog, OptimizationResult
from models.metrics import VariantScopePerformance
from models.output import AllocationItem, ScopeRef
from models.request import MarketingRequest


def _candidate_efficiency_score(
    perf: VariantScopePerformance, request: MarketingRequest
) -> float:
    """Return positive efficiency score per USD spent (higher is better)."""
    if request.objective == "net_value":
        return float(perf.net_value_per_spend or 0.0)
    if request.objective == "cost_per_outcome":
        if perf.primary.value and perf.primary.value > 0:
            return 1.0 / float(perf.primary.value)
        return float(perf.outcomes_per_spend or 0.0)
    return float(perf.outcomes_per_spend or 0.0)


def optimize_budget(
    request: MarketingRequest, performances: list[VariantScopePerformance]
) -> OptimizationResult:
    """Solve constrained linear budget allocation across eligible (ad_id, scope_id) pairs.

    Because scope constraints are disjoint (each (ad_id, scope_id) belongs to one scope_id)
    and all variables share one total budget cap, sorting by descending efficiency per USD
    and greedily allocating up to min(ad_scope_cap, remaining_scope_cap, remaining_budget)
    is mathematically optimal for the underlying linear program.
    """
    candidate_logs: list[OptimizationCandidateLog] = []
    scored_eligible: list[tuple[float, VariantScopePerformance]] = []

    for p in performances:
        if p.eligible_for_allocation and (p.effective_max_spend_usd or 0.0) > 0:
            score = _candidate_efficiency_score(p, request)
            if score > 0:
                scored_eligible.append((score, p))
                candidate_logs.append(
                    OptimizationCandidateLog(
                        ad_id=p.ad_id,
                        scope_id=p.scope.scope_id,
                        eligible=True,
                        score=round(score, 6),
                        max_spend_usd=p.effective_max_spend_usd,
                    )
                )
            else:
                candidate_logs.append(
                    OptimizationCandidateLog(
                        ad_id=p.ad_id,
                        scope_id=p.scope.scope_id,
                        eligible=False,
                        exclusion_reason="Non-positive efficiency score.",
                    )
                )
        else:
            candidate_logs.append(
                OptimizationCandidateLog(
                    ad_id=p.ad_id,
                    scope_id=p.scope.scope_id,
                    eligible=False,
                    exclusion_reason=p.exclusion_reason,
                )
            )

    if not scored_eligible or request.budget_usd <= 0:
        return OptimizationResult(
            allocations=[],
            allocated_total_usd=0.0,
            unallocated_budget_usd=round(request.budget_usd, 2),
            candidate_logs=candidate_logs,
            notes=["No eligible positive-efficiency candidates or zero budget."],
        )

    # Deterministic sort: highest efficiency first, tie-break by lower spend/ad_id/scope_id
    scored_eligible.sort(
        key=lambda item: (-item[0], item[1].scope.scope_id, item[1].ad_id)
    )

    remaining_budget = float(request.budget_usd)
    scope_used: dict[str, float] = defaultdict(float)
    allocations: list[AllocationItem] = []
    log_by_key = {(lg.ad_id, lg.scope_id): lg for lg in candidate_logs if lg.eligible}

    for _, p in scored_eligible:
        if remaining_budget <= 1e-9:
            break
        sid = p.scope.scope_id
        ad_cap = float(p.effective_max_spend_usd or 0.0)
        scope_rem = (
            float(p.scope.max_spend_usd) - scope_used[sid]
            if p.scope.max_spend_usd is not None
            else remaining_budget
        )
        amt = round(max(0.0, min(ad_cap, scope_rem, remaining_budget)), 2)
        if amt > 0.01:
            if float(amt).is_integer():
                amt = float(int(amt))
            allocations.append(
                AllocationItem(
                    ad_variant_id=p.ad_id,
                    scope=ScopeRef(scope_id=sid),
                    allocation_usd=amt,
                )
            )
            scope_used[sid] = round(scope_used[sid] + amt, 2)
            remaining_budget = round(remaining_budget - amt, 2)
            if (p.ad_id, sid) in log_by_key:
                log_by_key[(p.ad_id, sid)].allocated_usd = amt

    allocations.sort(key=lambda a: (-a.allocation_usd, a.scope.scope_id, a.ad_variant_id))
    allocated_total = round(sum(a.allocation_usd for a in allocations), 2)
    unallocated = round(max(0.0, request.budget_usd - allocated_total), 2)

    return OptimizationResult(
        allocations=allocations,
        allocated_total_usd=allocated_total,
        unallocated_budget_usd=unallocated,
        candidate_logs=candidate_logs,
        notes=["Solved via exact laminar-matroid greedy LP under budget, scope, and ad_limit caps."],
    )
