"""Deterministic analysis of completed A/B comparisons."""

from collections import defaultdict

from analytics.metric_engine import evaluate_secondary_limit
from models.evidence import ABTestRow, DeliveryRecord, OutcomeReport, SecondaryReport
from models.metrics import AnalyzedABTest, ArmMetrics, MetricStatus
from models.request import MarketingRequest, ParsedRequestOverrides


def analyze_ab_tests(
    request: MarketingRequest,
    overrides: ParsedRequestOverrides,
    ab_rows: list[ABTestRow],
    deliveries_by_id: dict[str, DeliveryRecord],
    latest_outcomes: dict[tuple[str, str], OutcomeReport],
    latest_secondary: dict[tuple[str, str], SecondaryReport],
) -> list[AnalyzedABTest]:
    """Analyze each completed A/B comparison_id present as of request.as_of."""
    by_comp: dict[str, list[ABTestRow]] = defaultdict(list)
    for row in ab_rows:
        by_comp[row.comparison_id].append(row)

    analyzed: list[AnalyzedABTest] = []
    for comp_id, rows in sorted(by_comp.items()):
        by_arm: dict[str, list[ABTestRow]] = defaultdict(list)
        for r in rows:
            by_arm[r.arm_id].append(r)

        arm_metrics_list: list[ArmMetrics] = []
        source_ids: list[str] = [comp_id]
        reported_on = max(r.reported_on for r in rows)

        for arm_id, arm_rows in sorted(by_arm.items()):
            d_ids = sorted({r.delivery_id for r in arm_rows})
            delivs = [deliveries_by_id[did] for did in d_ids if did in deliveries_by_id]
            ad_ids = sorted({d.ad_id for d in delivs})
            scope_ids = sorted({d.scope_id for d in delivs})
            spend = round(sum(d.spend_usd for d in delivs), 2)
            source_ids.extend(d_ids)

            out_reps = [
                latest_outcomes[(did, request.success_event)]
                for did in d_ids
                if (did, request.success_event) in latest_outcomes
            ]
            source_ids.extend(r.report_id for r in out_reps)

            q_out = None
            p_val = None
            p_status: MetricStatus = "unavailable"
            if len(out_reps) == len(d_ids) and out_reps:
                if any(r.count is None for r in out_reps):
                    p_status = "pending"
                else:
                    q_out = sum(r.count for r in out_reps if r.count is not None)
                    if request.objective == "cost_per_outcome":
                        if q_out > 0:
                            p_val = round(spend / q_out, 2)
                            p_status = "confirmed"
                    elif request.objective == "max_confirmed_outcomes":
                        p_val = float(q_out)
                        p_status = "confirmed"
                    elif request.objective == "net_value":
                        unit_c = None
                        if len(ad_ids) == 1:
                            unit_c = overrides.per_ad_contribution_usd.get(ad_ids[0])
                        if unit_c is None and request.outcome_value_usd is not None:
                            unit_c = request.outcome_value_usd - (request.incentive_cost_usd or 0.0)
                        if unit_c is not None:
                            p_val = round(q_out * unit_c - spend, 2)
                            p_status = "confirmed"

            sec_reps = [
                latest_secondary[(did, request.secondary_metric)]
                for did in d_ids
                if (did, request.secondary_metric) in latest_secondary
            ]
            source_ids.extend(r.report_id for r in sec_reps)

            sec_val = None
            sec_num = None
            sec_den = None
            sec_status: MetricStatus = "unavailable"
            if len(sec_reps) == len(d_ids) and sec_reps:
                if any(r.numerator is None or r.denominator is None for r in sec_reps):
                    sec_status = "pending"
                else:
                    sec_num = sum(r.numerator for r in sec_reps if r.numerator is not None)
                    sec_den = sum(r.denominator for r in sec_reps if r.denominator is not None)
                    if sec_den > 0:
                        sec_val = round(100.0 * sec_num / sec_den, 2)
                        sec_status = "confirmed"

            meets = (
                evaluate_secondary_limit(sec_val, request.secondary_operator, request.secondary_limit_pct)
                if sec_status == "confirmed"
                else None
            )

            arm_metrics_list.append(
                ArmMetrics(
                    arm_id=arm_id,
                    delivery_ids=d_ids,
                    ad_ids=ad_ids,
                    scope_ids=scope_ids,
                    spend_usd=spend,
                    qualifying_outcomes=q_out,
                    primary_value=p_val,
                    primary_status=p_status,
                    secondary_value=sec_val,
                    secondary_numerator=sec_num,
                    secondary_denominator=sec_den,
                    secondary_status=sec_status,
                    meets_limit=meets,
                    changed_element=arm_rows[0].changed_element,
                    held_fixed=arm_rows[0].held_fixed,
                    assignment_method=arm_rows[0].assignment_method,
                )
            )

        # Build concise summary of varied / held_fixed / finding
        varied_texts = [a.changed_element for a in arm_metrics_list if a.changed_element]
        held_texts = [a.held_fixed for a in arm_metrics_list if a.held_fixed]
        confounded = any("both " in v.lower() for v in varied_texts)

        arm_summaries = []
        for a in arm_metrics_list:
            p_str = (
                f"{a.primary_value} ({a.qualifying_outcomes} outcomes on ${a.spend_usd} spend)"
                if a.primary_status == "confirmed"
                else a.primary_status
            )
            s_str = (
                f"{a.secondary_value}% ({a.secondary_numerator}/{a.secondary_denominator}, meets_limit={a.meets_limit})"
                if a.secondary_status == "confirmed"
                else a.secondary_status
            )
            arm_summaries.append(f"{a.arm_id} ({','.join(a.ad_ids)}): primary={p_str}, secondary={s_str}")

        analyzed.append(
            AnalyzedABTest(
                comparison_id=comp_id,
                reported_on=reported_on,
                arms=arm_metrics_list,
                varied=varied_texts[:2],
                held_fixed=held_texts[:1],
                confounded=confounded,
                finding="; ".join(arm_summaries),
                source_ids=sorted(set(source_ids)),
            )
        )

    return analyzed
