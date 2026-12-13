"""Request and parsed override Pydantic models."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


ObjectiveType = Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
OperatorType = Literal["<=", ">="]


class MarketingRequest(BaseModel):
    """A single row from marketing_requests.csv or sample_marketing_requests.csv."""

    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: Optional[str] = None
    budget_usd: float = Field(ge=0)
    objective: ObjectiveType
    success_event: str
    outcome_value_usd: Optional[float] = None
    incentive_cost_usd: Optional[float] = None
    secondary_metric: str
    secondary_operator: OperatorType
    secondary_limit_pct: float


class ParsedRequestOverrides(BaseModel):
    """Deterministic/structured parameters extracted from the request question text."""

    per_ad_contribution_usd: dict[str, float] = Field(default_factory=dict)
    test_arm_cost_usd: Optional[float] = None
    test_one_time_fee_usd: float = 0.0
    test_total_cost_usd: Optional[float] = None
    test_deadline: Optional[str] = None
    test_days_needed: Optional[int] = None
    mentions_creative: bool = False
    mentions_new_creative: bool = False
    mentions_proposed_test: bool = False
    mentions_peer: bool = False
    mentions_forecast: bool = False
    target_scopes_mentioned: list[str] = Field(default_factory=list)
