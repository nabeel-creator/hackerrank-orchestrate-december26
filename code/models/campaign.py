"""Creative inspection and campaign context Pydantic models."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

from models.evidence import AdRecord, CampaignBrief, CaseScope, VideoSegmentMetric
from models.metrics import AnalyzedABTest, VariantScopePerformance
from models.request import MarketingRequest, ParsedRequestOverrides


class CreativeObservation(BaseModel):
    """Cached creative inspection result for an ad asset."""

    ad_id: str
    media_path: str
    media_type: Literal["text_only", "image", "video"]
    content_hash: str
    ad_copy: Optional[str] = None
    cta: Optional[str] = None
    visual_summary: str = ""
    key_elements: list[str] = Field(default_factory=list)
    video_timestamps: list[str] = Field(default_factory=list)
    observed_via: Literal["deterministic_text", "vlm_cached", "metadata_only"] = "metadata_only"


class CampaignContext(BaseModel):
    """Compact, traceable context bundle for a single marketing request."""

    request: MarketingRequest
    overrides: ParsedRequestOverrides
    brief: Optional[CampaignBrief] = None
    eligible_scopes: list[CaseScope] = Field(default_factory=list)
    ineligible_scopes: list[CaseScope] = Field(default_factory=list)
    campaign_ads: list[AdRecord] = Field(default_factory=list)
    peer_ads: list[AdRecord] = Field(default_factory=list)
    performances: list[VariantScopePerformance] = Field(default_factory=list)
    peer_performances: list[VariantScopePerformance] = Field(default_factory=list)
    ab_tests: list[AnalyzedABTest] = Field(default_factory=list)
    video_segments: dict[str, list[VideoSegmentMetric]] = Field(default_factory=dict)
    creative_observations: dict[str, CreativeObservation] = Field(default_factory=dict)
