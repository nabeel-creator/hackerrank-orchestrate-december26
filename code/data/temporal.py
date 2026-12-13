"""Temporal cutoff filtering to prevent data leakage past as_of."""

from datetime import date
from typing import Optional

from models.evidence import (
    ABTestRow,
    AdLimit,
    DeliveryRecord,
    OutcomeReport,
    SecondaryReport,
    VideoSegmentMetric,
)


def parse_iso_date(value: Optional[str]) -> Optional[date]:
    """Parse an ISO YYYY-MM-DD date string, returning None if empty."""
    if not value:
        return None
    return date.fromisoformat(value.strip())


def is_on_or_before(date_str: Optional[str], as_of: str) -> bool:
    """Return True if date_str is non-empty and <= as_of."""
    d = parse_iso_date(date_str)
    cutoff = parse_iso_date(as_of)
    if d is None or cutoff is None:
        return False
    return d <= cutoff


def filter_deliveries_as_of(
    deliveries: list[DeliveryRecord], as_of: str
) -> list[DeliveryRecord]:
    """Exclude deliveries whose delivery_date is after as_of."""
    return [d for d in deliveries if is_on_or_before(d.delivery_date, as_of)]


def select_latest_outcome_reports(
    reports: list[OutcomeReport], as_of: str
) -> dict[tuple[str, str], OutcomeReport]:
    """Select the latest outcome report per (delivery_id, event) with reported_on <= as_of."""
    latest: dict[tuple[str, str], OutcomeReport] = {}
    for rep in reports:
        if not is_on_or_before(rep.reported_on, as_of):
            continue
        key = (rep.delivery_id, rep.event)
        prev = latest.get(key)
        if prev is None or (rep.reported_on, rep.report_id) > (prev.reported_on, prev.report_id):
            latest[key] = rep
    return latest


def select_latest_secondary_reports(
    reports: list[SecondaryReport], as_of: str
) -> dict[tuple[str, str], SecondaryReport]:
    """Select the latest secondary report per (delivery_id, metric) with reported_on <= as_of."""
    latest: dict[tuple[str, str], SecondaryReport] = {}
    for rep in reports:
        if not is_on_or_before(rep.reported_on, as_of):
            continue
        key = (rep.delivery_id, rep.metric)
        prev = latest.get(key)
        if prev is None or (rep.reported_on, rep.report_id) > (prev.reported_on, prev.report_id):
            latest[key] = rep
    return latest


def select_latest_ad_limits(
    limits: list[AdLimit], as_of: str
) -> dict[tuple[str, str], AdLimit]:
    """Select the latest effective ad limit per (scope_id, ad_id) as of as_of."""
    latest: dict[tuple[str, str], AdLimit] = {}
    for lim in limits:
        if not (is_on_or_before(lim.effective_on, as_of) and is_on_or_before(lim.reported_on, as_of)):
            continue
        key = (lim.scope_id, lim.ad_id)
        prev = latest.get(key)
        if prev is None or (lim.effective_on, lim.reported_on, lim.limit_id) > (
            prev.effective_on,
            prev.reported_on,
            prev.limit_id,
        ):
            latest[key] = lim
    return latest


def filter_ab_tests_as_of(rows: list[ABTestRow], as_of: str) -> list[ABTestRow]:
    """Keep only A/B test rows reported on or before as_of."""
    return [r for r in rows if is_on_or_before(r.reported_on, as_of)]


def filter_video_segments_as_of(
    rows: list[VideoSegmentMetric], as_of: str
) -> list[VideoSegmentMetric]:
    """Keep only video segment rows reported on or before as_of."""
    return [r for r in rows if is_on_or_before(r.reported_on, as_of)]
