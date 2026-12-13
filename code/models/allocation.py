"""Structured output models for the deterministic budget optimizer."""

from typing import Optional
from pydantic import BaseModel, Field

from models.output import AllocationItem


class OptimizationCandidateLog(BaseModel):
    """Audit trail for a single (ad_id, scope_id) candidate considered by the optimizer."""

    ad_id: str
    scope_id: str
    eligible: bool
    exclusion_reason: Optional[str] = None
    score: Optional[float] = None
    max_spend_usd: Optional[float] = None
    allocated_usd: float = 0.0


class OptimizationResult(BaseModel):
    """Structured result returned by the deterministic budget optimizer."""

    allocations: list[AllocationItem] = Field(default_factory=list)
    allocated_total_usd: float = 0.0
    unallocated_budget_usd: float = 0.0
    candidate_logs: list[OptimizationCandidateLog] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
