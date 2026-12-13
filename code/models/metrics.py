"""Metrics, performance aggregation, and A/B experiment analysis models."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

from models.evidence import AdLimit, CaseScope


MetricStatus = Literal["confirmed", "pending", "unavailable", "partial_window", "projected"]


class PrimaryMetricValue(BaseModel):
    """Calculated primary metric for an ad-scope combination."""

    name: str
    value: Optional[float] = None
    unit: str
    status: MetricStatus


class SecondaryMetricValue(BaseModel):
    """Calculated secondary metric and limit check."""

    name: str
    value: Optional[float] = None
    unit: str
    status: MetricStatus
    operator: Literal["<=", ">="]
    limit: float
    meets_limit: Optional[bool] = None
    numerator: Optional[int] = None
    denominator: Optional[int] = None
    window_days: Optional[int] = None
    settles_on: Optional[str] = None


class VariantScopePerformance(BaseModel):
    """Aggregated deterministic performance for a single (ad_id, scope_id) pair."""

    ad_id: str
    scope: CaseScope
    delivery_ids: list[str] = Field(default_factory=list)
    delivery_dates: list[str] = Field(default_factory=list)
    impressions: int = 0
    clicks: int = 0
    spend_usd: float = 0.0
    qualifying_outcomes: Optional[int] = None
    outcome_status: MetricStatus = "unavailable"
    outcome_settles_on: Optional[str] = None
    primary: PrimaryMetricValue
    secondary: SecondaryMetricValue
    ad_limit: Optional[AdLimit] = None
    effective_max_spend_usd: Optional[float] = None
    net_value_usd: Optional[float] = None
    net_value_per_spend: Optional[float] = None
    outcomes_per_spend: Optional[float] = None
    eligible_for_allocation: bool = False
    exclusion_reason: Optional[str] = None
    source_ids: list[str] = Field(default_factory=list)


class ArmMetrics(BaseModel):
    """Aggregated metrics for one arm of a completed A/B test."""

    arm_id: str
    delivery_ids: list[str] = Field(default_factory=list)
    ad_ids: list[str] = Field(default_factory=list)
    scope_ids: list[str] = Field(default_factory=list)
    spend_usd: float = 0.0
    qualifying_outcomes: Optional[int] = None
    primary_value: Optional[float] = None
    primary_status: MetricStatus = "unavailable"
    secondary_value: Optional[float] = None
    secondary_numerator: Optional[int] = None
    secondary_denominator: Optional[int] = None
    secondary_status: MetricStatus = "unavailable"
    meets_limit: Optional[bool] = None
    changed_element: str = ""
    held_fixed: str = ""
    assignment_method: str = ""


class AnalyzedABTest(BaseModel):
    """Deterministic analysis of a completed A/B comparison."""

    comparison_id: str
    reported_on: str
    arms: list[ArmMetrics]
    varied: list[str]
    held_fixed: list[str]
    confounded: bool = False
    finding: str
    source_ids: list[str] = Field(default_factory=list)
