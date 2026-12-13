"""Tests for metric calculation, zero denominators, pending data, and budget optimizer."""

from analytics.metric_engine import compute_variant_scope_performances
from models.evidence import (
    AdLimit,
    AdRecord,
    CaseScope,
    DeliveryRecord,
    OutcomeReport,
    SecondaryReport,
)
from models.request import MarketingRequest, ParsedRequestOverrides
from optimization.budget_optimizer import optimize_budget


def _make_req(**kwargs) -> MarketingRequest:
    defaults = dict(
        case_id="c_test",
        campaign_id="camp_test",
        question="test",
        as_of="2026-06-05",
        budget_usd=150.0,
        objective="cost_per_outcome",
        success_event="order",
        secondary_metric="return_rate",
        secondary_operator="<=",
        secondary_limit_pct=10.0,
    )
    defaults.update(kwargs)
    return MarketingRequest(**defaults)


def test_zero_denominator_and_pending_not_treated_as_zero():
    req = _make_req()
    scopes = [
        CaseScope(
            scope_id="sc1", case_id="c_test", country="US", audience="all",
            platform="Facebook", channel="feed", eligible=1, max_spend_usd=100.0
        )
    ]
    ads = [
        AdRecord(ad_id="ad_1", campaign_id="camp_test", ad_source="campaign", brand="B"),
        AdRecord(ad_id="ad_2", campaign_id="camp_test", ad_source="campaign", brand="B"),
    ]
    delivs = [
        DeliveryRecord(
            delivery_id="d1", scope_id="sc1", delivery_date="2026-06-01",
            impressions=1000, clicks=50, spend_usd=50.0, ad_id="ad_1"
        ),
        DeliveryRecord(
            delivery_id="d2", scope_id="sc1", delivery_date="2026-06-01",
            impressions=1000, clicks=50, spend_usd=50.0, ad_id="ad_2"
        ),
    ]
    outcomes = {
        ("d1", "order"): OutcomeReport(
            report_id="o1", delivery_id="d1", event="order", stage="outcome", count=10, reported_on="2026-06-03"
        ),
        ("d2", "order"): OutcomeReport(
            report_id="o2", delivery_id="d2", event="order", stage="outcome", count=10, reported_on="2026-06-03"
        ),
    }
    secondary = {
        ("d1", "return_rate"): SecondaryReport(
            report_id="s1", delivery_id="d1", metric="return_rate",
            numerator=0, denominator=0, window_days=7, reported_on="2026-06-04"
        ),
        ("d2", "return_rate"): SecondaryReport(
            report_id="s2", delivery_id="d2", metric="return_rate",
            numerator=None, denominator=10, window_days=7, reported_on="2026-06-04", settles_on="2026-06-07"
        ),
    }

    perfs = compute_variant_scope_performances(
        req, ParsedRequestOverrides(), scopes, ads, delivs, outcomes, secondary, {}
    )
    by_ad = {p.ad_id: p for p in perfs}
    assert by_ad["ad_1"].secondary.status == "unavailable"
    assert by_ad["ad_1"].secondary.value is None
    assert by_ad["ad_1"].eligible_for_allocation is False

    assert by_ad["ad_2"].secondary.status == "pending"
    assert by_ad["ad_2"].secondary.meets_limit is None
    assert by_ad["ad_2"].eligible_for_allocation is False

    opt = optimize_budget(req, perfs)
    assert opt.allocations == []
    assert opt.unallocated_budget_usd == 150.0


def test_optimizer_respects_scope_and_ad_caps_and_leaves_unallocated():
    req = _make_req(budget_usd=180.0)
    scopes = [
        CaseScope(
            scope_id="sc_bos", case_id="c_test", country="US", audience="all",
            platform="Facebook", channel="feed", eligible=1, max_spend_usd=72.0
        ),
        CaseScope(
            scope_id="sc_sea", case_id="c_test", country="US", audience="all",
            platform="Facebook", channel="feed", eligible=1, max_spend_usd=110.0
        ),
    ]
    ads = [
        AdRecord(ad_id="ad_12", campaign_id="camp_test", ad_source="campaign", brand="B"),
        AdRecord(ad_id="ad_13", campaign_id="camp_test", ad_source="campaign", brand="B"),
    ]
    delivs = [
        DeliveryRecord(
            delivery_id="d1", scope_id="sc_bos", delivery_date="2026-05-26",
            impressions=1000, clicks=50, spend_usd=72.0, ad_id="ad_12"
        ),
        DeliveryRecord(
            delivery_id="d2", scope_id="sc_sea", delivery_date="2026-05-27",
            impressions=1000, clicks=50, spend_usd=90.0, ad_id="ad_13"
        ),
    ]
    outcomes = {
        ("d1", "order"): OutcomeReport(
            report_id="o1", delivery_id="d1", event="order", stage="outcome", count=8, reported_on="2026-05-29"
        ),
        ("d2", "order"): OutcomeReport(
            report_id="o2", delivery_id="d2", event="order", stage="outcome", count=15, reported_on="2026-05-30"
        ),
    }
    secondary = {
        ("d1", "return_rate"): SecondaryReport(
            report_id="s1", delivery_id="d1", metric="return_rate",
            numerator=1, denominator=25, window_days=7, reported_on="2026-06-03"
        ),
        ("d2", "return_rate"): SecondaryReport(
            report_id="s2", delivery_id="d2", metric="return_rate",
            numerator=1, denominator=30, window_days=7, reported_on="2026-06-04"
        ),
    }
    limits = {
        ("sc_bos", "ad_12"): AdLimit(
            limit_id="lim1", scope_id="sc_bos", ad_id="ad_12",
            max_spend_usd=55.0, effective_on="2026-06-05", reported_on="2026-06-05", reason="cap"
        )
    }

    perfs = compute_variant_scope_performances(
        req, ParsedRequestOverrides(), scopes, ads, delivs, outcomes, secondary, limits
    )
    opt = optimize_budget(req, perfs)
    alloc_map = {(a.ad_variant_id, a.scope.scope_id): a.allocation_usd for a in opt.allocations}
    assert alloc_map == {("ad_13", "sc_sea"): 110.0, ("ad_12", "sc_bos"): 55.0}
    assert opt.unallocated_budget_usd == 15.0
