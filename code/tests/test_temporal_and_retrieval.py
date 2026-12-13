"""Tests for temporal cutoff filtering and SQLite retrieval."""

from config.settings import DATASET_DIR
from data.database import DatabasePool
from data.retrieval import EvidenceRetriever
from data.temporal import (
    filter_deliveries_as_of,
    is_on_or_before,
    select_latest_ad_limits,
    select_latest_outcome_reports,
    select_latest_secondary_reports,
)
from models.evidence import AdLimit, DeliveryRecord, OutcomeReport, SecondaryReport


def test_is_on_or_before_boundaries():
    assert is_on_or_before("2026-06-05", "2026-06-05") is True
    assert is_on_or_before("2026-06-04", "2026-06-05") is True
    assert is_on_or_before("2026-06-06", "2026-06-05") is False
    assert is_on_or_before(None, "2026-06-05") is False
    assert is_on_or_before("", "2026-06-05") is False


def test_select_latest_outcome_reports_respects_cutoff():
    reports = [
        OutcomeReport(
            report_id="r1",
            delivery_id="d1",
            event="purchase",
            stage="outcome",
            count=None,
            reported_on="2026-06-01",
            settles_on="2026-06-05",
        ),
        OutcomeReport(
            report_id="r2",
            delivery_id="d1",
            event="purchase",
            stage="outcome",
            count=12,
            reported_on="2026-06-05",
        ),
        OutcomeReport(
            report_id="r3",
            delivery_id="d1",
            event="purchase",
            stage="outcome",
            count=15,
            reported_on="2026-06-06",
        ),
    ]
    at_04 = select_latest_outcome_reports(reports, "2026-06-04")
    assert at_04[("d1", "purchase")].report_id == "r1"
    assert at_04[("d1", "purchase")].count is None

    at_05 = select_latest_outcome_reports(reports, "2026-06-05")
    assert at_05[("d1", "purchase")].report_id == "r2"
    assert at_05[("d1", "purchase")].count == 12


def test_select_latest_secondary_and_ad_limits_cutoff():
    sec = [
        SecondaryReport(
            report_id="s1",
            delivery_id="d1",
            metric="uninstall_rate",
            numerator=1,
            denominator=20,
            window_days=7,
            reported_on="2026-06-03",
        ),
        SecondaryReport(
            report_id="s2",
            delivery_id="d1",
            metric="uninstall_rate",
            numerator=2,
            denominator=20,
            window_days=7,
            reported_on="2026-06-10",
        ),
    ]
    latest_sec = select_latest_secondary_reports(sec, "2026-06-05")
    assert latest_sec[("d1", "uninstall_rate")].report_id == "s1"

    limits = [
        AdLimit(
            limit_id="l1",
            scope_id="sc1",
            ad_id="ad_1",
            max_spend_usd=55.0,
            effective_on="2026-06-05",
            reported_on="2026-06-05",
            reason="initial",
        ),
        AdLimit(
            limit_id="l2",
            scope_id="sc1",
            ad_id="ad_1",
            max_spend_usd=100.0,
            effective_on="2026-06-08",
            reported_on="2026-06-05",
            reason="future effective",
        ),
    ]
    latest_lim = select_latest_ad_limits(limits, "2026-06-05")
    assert latest_lim[("sc1", "ad_1")].limit_id == "l1"


def test_filter_deliveries_as_of():
    delivs = [
        DeliveryRecord(
            delivery_id="d1", scope_id="sc1", delivery_date="2026-06-05",
            impressions=100, clicks=10, spend_usd=20.0, ad_id="ad_1"
        ),
        DeliveryRecord(
            delivery_id="d2", scope_id="sc1", delivery_date="2026-06-06",
            impressions=100, clicks=10, spend_usd=20.0, ad_id="ad_1"
        ),
    ]
    filtered = filter_deliveries_as_of(delivs, "2026-06-05")
    assert [d.delivery_id for d in filtered] == ["d1"]


def test_real_sqlite_retrieval_case_01():
    pool = DatabasePool(DATASET_DIR)
    try:
        ret = EvidenceRetriever(pool, DATASET_DIR)
        brief = ret.get_campaign_brief("campaign_03")
        assert brief is not None
        assert brief.campaign_id == "campaign_03"
        scopes = ret.get_case_scopes("case_01")
        assert len(scopes) >= 2
        ads = ret.get_campaign_ads("campaign_03")
        assert any(a.ad_id == "ad_12" for a in ads)
    finally:
        pool.close()
