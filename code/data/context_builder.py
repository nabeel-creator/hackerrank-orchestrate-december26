"""Builds compact, temporally filtered CampaignContext bundles."""

from collections import defaultdict
from typing import Optional

from analytics.experiment_analysis import analyze_ab_tests
from analytics.metric_engine import compute_variant_scope_performances
from creative.inspector import CreativeInspector
from data.request_parser import parse_request_overrides
from data.retrieval import EvidenceRetriever
from data.temporal import (
    select_latest_ad_limits,
    select_latest_outcome_reports,
    select_latest_secondary_reports,
)
from models.campaign import CampaignContext
from models.evidence import DeliveryRecord
from models.request import MarketingRequest


class ContextBuilder:
    """Assembles deterministic CampaignContext for a single MarketingRequest."""

    def __init__(
        self,
        retriever: EvidenceRetriever,
        creative_inspector: Optional[CreativeInspector] = None,
    ) -> None:
        self.retriever = retriever
        self.creative_inspector = creative_inspector

    def build(self, request: MarketingRequest) -> CampaignContext:
        """Retrieve, filter by as_of, and aggregate all evidence for request."""
        overrides = parse_request_overrides(request)
        brief = self.retriever.get_campaign_brief(request.campaign_id)
        scopes = self.retriever.get_case_scopes(request.case_id)
        eligible_scopes = [s for s in scopes if s.eligible == 1]
        ineligible_scopes = [s for s in scopes if s.eligible != 1]

        all_ads = self.retriever.get_campaign_ads(request.campaign_id)
        campaign_ads = [a for a in all_ads if a.ad_source == "campaign"]
        peer_ads = [a for a in all_ads if a.ad_source == "peer"]

        scope_ids = [s.scope_id for s in scopes]
        deliveries = self.retriever.get_deliveries_for_scopes(scope_ids, request.as_of)

        # Peer benchmark scopes & deliveries (kept separate from campaign deliveries)
        peer_scopes, peer_deliveries = self.retriever.get_peer_scopes_and_deliveries(
            [a.ad_id for a in peer_ads], request.as_of
        )

        # Also fetch any deliveries referenced by A/B tests touching our deliveries
        ab_rows = self.retriever.get_ab_tests_for_deliveries(
            [d.delivery_id for d in deliveries], request.as_of
        )
        ab_delivery_ids = sorted({r.delivery_id for r in ab_rows})
        known_d_ids = {d.delivery_id for d in deliveries}
        missing_ab_d_ids = [did for did in ab_delivery_ids if did not in known_d_ids]
        extra_ab_deliveries = self.retriever.get_deliveries_by_ids(missing_ab_d_ids, request.as_of)

        all_relevant_deliveries = deliveries + extra_ab_deliveries + peer_deliveries
        all_d_ids = sorted({d.delivery_id for d in all_relevant_deliveries})

        raw_outcomes = self.retriever.get_outcome_reports(all_d_ids)
        raw_secondary = self.retriever.get_secondary_reports(all_d_ids)
        raw_limits = self.retriever.get_ad_limits(scope_ids)

        latest_outcomes = select_latest_outcome_reports(raw_outcomes, request.as_of)
        latest_secondary = select_latest_secondary_reports(raw_secondary, request.as_of)
        latest_limits = select_latest_ad_limits(raw_limits, request.as_of)

        performances = compute_variant_scope_performances(
            request=request,
            overrides=overrides,
            scopes=scopes,
            ads=campaign_ads,
            deliveries=deliveries,
            latest_outcomes=latest_outcomes,
            latest_secondary=latest_secondary,
            latest_limits=latest_limits,
        )

        peer_performances = (
            compute_variant_scope_performances(
                request=request,
                overrides=overrides,
                scopes=peer_scopes,
                ads=peer_ads,
                deliveries=peer_deliveries,
                latest_outcomes=latest_outcomes,
                latest_secondary=latest_secondary,
                latest_limits={},
            )
            if peer_deliveries
            else []
        )

        deliveries_by_id: dict[str, DeliveryRecord] = {
            d.delivery_id: d for d in (deliveries + extra_ab_deliveries)
        }
        ab_tests = analyze_ab_tests(
            request=request,
            overrides=overrides,
            ab_rows=ab_rows,
            deliveries_by_id=deliveries_by_id,
            latest_outcomes=latest_outcomes,
            latest_secondary=latest_secondary,
        )

        # Video segments for relevant deliveries
        vid_segs = self.retriever.get_video_segments(
            [d.delivery_id for d in deliveries], request.as_of
        )
        segs_by_ad: dict[str, list] = defaultdict(list)
        for seg in vid_segs:
            d = deliveries_by_id.get(seg.delivery_id)
            if d:
                segs_by_ad[d.ad_id].append(seg)

        # Creative inspection (only for ads appearing in deliveries or peer deliveries if mentioned)
        creative_obs = {}
        if self.creative_inspector is not None:
            active_ad_ids = {p.ad_id for p in performances} | {
                d.ad_id for d in extra_ab_deliveries
            }
            if overrides.mentions_peer:
                active_ad_ids |= {a.ad_id for a in peer_ads}
            for ad in all_ads:
                if ad.ad_id in active_ad_ids:
                    creative_obs[ad.ad_id] = self.creative_inspector.inspect_ad(
                        ad,
                        video_segments=segs_by_ad.get(ad.ad_id),
                        allow_vlm=overrides.mentions_creative,
                    )

        return CampaignContext(
            request=request,
            overrides=overrides,
            brief=brief,
            eligible_scopes=eligible_scopes,
            ineligible_scopes=ineligible_scopes,
            campaign_ads=campaign_ads,
            peer_ads=peer_ads,
            performances=performances,
            peer_performances=peer_performances,
            ab_tests=ab_tests,
            video_segments=dict(segs_by_ad),
            creative_observations=creative_obs,
        )
