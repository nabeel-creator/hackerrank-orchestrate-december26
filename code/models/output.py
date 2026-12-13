"""Competition output schema Pydantic models matching dataset/output_json.md."""

import json
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator

from models.metrics import MetricStatus


class ScopeRef(BaseModel):
    """Scope reference object."""

    scope_id: str


class AllocationItem(BaseModel):
    """One funded placement in allocations_json."""

    ad_variant_id: str
    scope: ScopeRef
    allocation_usd: float = Field(ge=0)


class DecisionMetricPrimary(BaseModel):
    """Primary metric block inside decision_metrics_json."""

    name: str
    value: Optional[float] = None
    unit: str
    status: MetricStatus


class DecisionMetricSecondary(BaseModel):
    """Secondary metric block inside decision_metrics_json."""

    name: str
    value: Optional[float] = None
    unit: str
    status: MetricStatus
    operator: Literal["<=", ">="]
    limit: float
    meets_limit: Optional[bool] = None


class DecisionMetricItem(BaseModel):
    """One ad-scope metric entry in decision_metrics_json."""

    ad_variant_id: str
    scope: ScopeRef
    spend_usd: Optional[float] = None
    qualifying_outcomes: Optional[int] = None
    primary: DecisionMetricPrimary
    secondary: DecisionMetricSecondary


class CreativeRecommendationItem(BaseModel):
    """One entry in creative_recommendations_json."""

    ad_variant_id: Optional[str] = None
    element: str
    proposed_change: str
    reference: Optional[str] = None
    reason: Optional[str] = None
    source_id: Optional[str] = None


class ComparisonItem(BaseModel):
    """One entry in comparisons_json (analyzed or proposed)."""

    status: Literal["analyzed", "proposed"]
    comparison_id: Optional[str] = None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]
    finding: Optional[str] = None
    decision_rule: Optional[str] = None
    estimated_cost_usd: Optional[float] = None
    available_for_test_usd: Optional[float] = None
    fits_budget: Optional[bool] = None
    fits_deadline: Optional[bool] = None


class EvidenceRefItem(BaseModel):
    """One citation in evidence_refs_json."""

    source_id: str
    detail: str


class CampaignPlanOutput(BaseModel):
    """Complete output record for one marketing request."""

    case_id: str
    allocations: list[AllocationItem] = Field(default_factory=list)
    unallocated_budget_usd: float = Field(ge=0)
    decision_metrics: list[DecisionMetricItem] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendationItem] = Field(default_factory=list)
    comparisons: list[ComparisonItem] = Field(default_factory=list)
    evidence_refs: list[EvidenceRefItem] = Field(default_factory=list)
    rationale: str

    @model_validator(mode="after")
    def validate_non_empty_rationale(self) -> "CampaignPlanOutput":
        if not self.rationale.strip():
            raise ValueError("rationale must be non-empty")
        return self

    def to_csv_row(self) -> dict[str, Any]:
        """Serialize to compact single-line JSON strings for output.csv."""
        def dumps_compact(items: list[BaseModel]) -> str:
            payload = [item.model_dump(exclude_none=False) for item in items]
            return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)

        # Keep clean formatting for numbers (int if whole, else rounded float)
        unalloc = (
            int(self.unallocated_budget_usd)
            if float(self.unallocated_budget_usd).is_integer()
            else round(self.unallocated_budget_usd, 2)
        )
        return {
            "case_id": self.case_id,
            "allocations_json": dumps_compact(self.allocations),
            "unallocated_budget_usd": unalloc,
            "decision_metrics_json": dumps_compact(self.decision_metrics),
            "creative_recommendations_json": dumps_compact(self.creative_recommendations),
            "comparisons_json": dumps_compact(self.comparisons),
            "evidence_refs_json": dumps_compact(self.evidence_refs),
            "rationale": self.rationale.strip(),
        }
