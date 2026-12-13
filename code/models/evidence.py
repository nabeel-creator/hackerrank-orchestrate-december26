"""Evidence record Pydantic models matching the competition SQLite schemas and briefs."""

from typing import Literal, Optional
from pydantic import BaseModel


class CampaignBrief(BaseModel):
    """Parsed campaign brief from dataset/campaign_briefs/*.md."""

    campaign_id: str
    title: str
    summary: str
    primary_metric_text: str
    qualifying_outcome_text: str
    total_budget_usd: Optional[float] = None
    testing_allowance_usd: Optional[float] = None
    decision_deadline_text: Optional[str] = None
    raw_markdown: str


class CaseScope(BaseModel):
    """Row from case_scopes.sqlite."""

    scope_id: str
    case_id: Optional[str] = None
    country: str
    region: Optional[str] = None
    audience: str
    platform: str
    channel: str
    device: Optional[str] = None
    os: Optional[str] = None
    language: Optional[str] = None
    age_band: Optional[str] = None
    eligible: Optional[int] = None
    max_spend_usd: Optional[float] = None


class AdRecord(BaseModel):
    """Row from ads.sqlite."""

    ad_id: str
    campaign_id: str
    ad_copy: Optional[str] = None
    cta: Optional[str] = None
    media_path: str = ""
    ad_source: Literal["campaign", "peer"]
    brand: str


class AdLimit(BaseModel):
    """Row from ad_limits.sqlite."""

    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: Optional[float] = None
    remaining_capacity: Optional[int] = None
    effective_on: str
    reported_on: str
    reason: str


class DeliveryRecord(BaseModel):
    """Row from delivery_report.sqlite."""

    delivery_id: str
    scope_id: str
    delivery_date: str
    impressions: int
    clicks: int
    interactions: Optional[int] = None
    video_starts: Optional[int] = None
    spend_usd: float
    ad_id: str


class OutcomeReport(BaseModel):
    """Row from outcome_reports.sqlite."""

    report_id: str
    delivery_id: str
    event: str
    stage: Literal["funnel", "outcome"]
    count: Optional[int] = None
    reported_on: str
    settles_on: Optional[str] = None
    measurement_definition: Optional[str] = None


class SecondaryReport(BaseModel):
    """Row from secondary_reports.sqlite."""

    report_id: str
    delivery_id: str
    metric: str
    numerator: Optional[int] = None
    denominator: Optional[int] = None
    window_days: int
    reported_on: str
    settles_on: Optional[str] = None


class ABTestRow(BaseModel):
    """Row from ab_tests.sqlite."""

    comparison_id: str
    arm_id: str
    delivery_id: str
    assignment_method: str
    changed_element: str
    held_fixed: str
    reported_on: str


class VideoSegmentMetric(BaseModel):
    """Row from video_segment_metrics.sqlite."""

    segment_report_id: str
    delivery_id: str
    segment_start_ms: int
    segment_end_ms: int
    playbacks_at_start: int
    playbacks_at_end: int
    cta_clicks: Optional[int] = None
    reported_on: str
