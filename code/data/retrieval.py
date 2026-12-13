"""Deterministic SQLite and campaign brief retrieval."""

import re
from pathlib import Path
from typing import Optional

from data.database import DatabasePool
from data.temporal import (
    filter_ab_tests_as_of,
    filter_deliveries_as_of,
    filter_video_segments_as_of,
)
from models.evidence import (
    ABTestRow,
    AdLimit,
    AdRecord,
    CampaignBrief,
    CaseScope,
    DeliveryRecord,
    OutcomeReport,
    SecondaryReport,
    VideoSegmentMetric,
)


def _placeholders(n: int) -> str:
    return ",".join("?" for _ in range(n))


def _parse_money(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"(?:USD|\$)\s*([0-9]+(?:\.[0-9]+)?)", text.replace(",", ""))
    return float(m.group(1)) if m else None


class EvidenceRetriever:
    """Retrieves campaign briefs and SQLite evidence with strict parameterization and caching."""

    def __init__(self, db_pool: DatabasePool, dataset_dir: Path) -> None:
        self.db = db_pool
        self.dataset_dir = Path(dataset_dir)
        self._briefs_cache: dict[str, CampaignBrief] = {}
        self._briefs_loaded = False

    def _load_all_briefs(self) -> None:
        if self._briefs_loaded:
            return
        briefs_dir = self.dataset_dir / "campaign_briefs"
        if briefs_dir.exists():
            for path in sorted(briefs_dir.glob("*.md")):
                raw = path.read_text(encoding="utf-8")
                cid_match = re.search(r"Campaign ID\*\*\s*`([^`]+)`", raw)
                if not cid_match:
                    continue
                cid = cid_match.group(1).strip()
                title_match = re.search(r"^#\s+(.+)$", raw, re.MULTILINE)
                title = title_match.group(1).strip() if title_match else path.stem
                summary_match = re.search(
                    r"## What the campaign is about\s+(.*?)(?=\n## |\Z)", raw, re.DOTALL
                )
                primary_match = re.search(r"\*\*Primary metric\*\*\s*(.+)", raw)
                outcome_match = re.search(r"\*\*Qualifying outcome\*\*\s*(.+)", raw)
                total_bud_match = re.search(r"\*\*Total budget\*\*\s*(.+)", raw)
                test_allow_match = re.search(r"\*\*Testing allowance\*\*\s*(.+)", raw)
                deadline_match = re.search(r"\*\*Decision deadline\*\*\s*(.+)", raw)

                self._briefs_cache[cid] = CampaignBrief(
                    campaign_id=cid,
                    title=title,
                    summary=summary_match.group(1).strip() if summary_match else "",
                    primary_metric_text=primary_match.group(1).strip() if primary_match else "",
                    qualifying_outcome_text=outcome_match.group(1).strip() if outcome_match else "",
                    total_budget_usd=_parse_money(total_bud_match.group(1)) if total_bud_match else None,
                    testing_allowance_usd=_parse_money(test_allow_match.group(1)) if test_allow_match else None,
                    decision_deadline_text=deadline_match.group(1).strip() if deadline_match else None,
                    raw_markdown=raw,
                )
        self._briefs_loaded = True

    def get_campaign_brief(self, campaign_id: str) -> Optional[CampaignBrief]:
        """Return parsed CampaignBrief for campaign_id, if present."""
        self._load_all_briefs()
        return self._briefs_cache.get(campaign_id)

    def get_case_scopes(self, case_id: str) -> list[CaseScope]:
        """Retrieve all scopes belonging to case_id."""
        rows = self.db.query(
            "case_scopes",
            "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
            (case_id,),
        )
        return [CaseScope(**r) for r in rows]

    def get_campaign_ads(self, campaign_id: str) -> list[AdRecord]:
        """Retrieve all ads (campaign and peer) linked to campaign_id."""
        rows = self.db.query(
            "ads",
            "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id",
            (campaign_id,),
        )
        return [AdRecord(**r) for r in rows]

    def get_deliveries_for_scopes(self, scope_ids: list[str], as_of: str) -> list[DeliveryRecord]:
        """Retrieve deliveries for scope_ids with delivery_date <= as_of."""
        if not scope_ids:
            return []
        sql = (
            f"SELECT * FROM delivery_report WHERE scope_id IN ({_placeholders(len(scope_ids))}) "
            "ORDER BY delivery_id"
        )
        rows = self.db.query("delivery_report", sql, tuple(scope_ids))
        return filter_deliveries_as_of([DeliveryRecord(**r) for r in rows], as_of)

    def get_peer_scopes_and_deliveries(
        self, peer_ad_ids: list[str], as_of: str
    ) -> tuple[list[CaseScope], list[DeliveryRecord]]:
        """Retrieve peer deliveries (by peer_ad_ids) and their corresponding null-case scopes."""
        if not peer_ad_ids:
            return [], []
        sql = (
            f"SELECT * FROM delivery_report WHERE ad_id IN ({_placeholders(len(peer_ad_ids))}) "
            "ORDER BY delivery_id"
        )
        rows = self.db.query("delivery_report", sql, tuple(peer_ad_ids))
        deliveries = filter_deliveries_as_of([DeliveryRecord(**r) for r in rows], as_of)
        scope_ids = sorted({d.scope_id for d in deliveries})
        if not scope_ids:
            return [], []
        scope_sql = (
            f"SELECT * FROM case_scopes WHERE scope_id IN ({_placeholders(len(scope_ids))}) "
            "AND case_id IS NULL ORDER BY scope_id"
        )
        scope_rows = self.db.query("case_scopes", scope_sql, tuple(scope_ids))
        scopes = [CaseScope(**r) for r in scope_rows]
        peer_scope_id_set = {s.scope_id for s in scopes}
        deliveries = [d for d in deliveries if d.scope_id in peer_scope_id_set]
        return scopes, deliveries

    def get_outcome_reports(self, delivery_ids: list[str]) -> list[OutcomeReport]:
        """Retrieve all outcome_reports rows for delivery_ids (temporal filtering done downstream)."""
        if not delivery_ids:
            return []
        sql = (
            f"SELECT * FROM outcome_reports WHERE delivery_id IN ({_placeholders(len(delivery_ids))}) "
            "ORDER BY report_id"
        )
        rows = self.db.query("outcome_reports", sql, tuple(delivery_ids))
        return [OutcomeReport(**r) for r in rows]

    def get_secondary_reports(self, delivery_ids: list[str]) -> list[SecondaryReport]:
        """Retrieve all secondary_reports rows for delivery_ids (temporal filtering done downstream)."""
        if not delivery_ids:
            return []
        sql = (
            f"SELECT * FROM secondary_reports WHERE delivery_id IN ({_placeholders(len(delivery_ids))}) "
            "ORDER BY report_id"
        )
        rows = self.db.query("secondary_reports", sql, tuple(delivery_ids))
        return [SecondaryReport(**r) for r in rows]

    def get_ad_limits(self, scope_ids: list[str]) -> list[AdLimit]:
        """Retrieve all ad_limits rows for scope_ids (temporal filtering done downstream)."""
        if not scope_ids:
            return []
        sql = (
            f"SELECT * FROM ad_limits WHERE scope_id IN ({_placeholders(len(scope_ids))}) "
            "ORDER BY limit_id"
        )
        rows = self.db.query("ad_limits", sql, tuple(scope_ids))
        return [AdLimit(**r) for r in rows]

    def get_ab_tests_for_deliveries(
        self, delivery_ids: list[str], as_of: str
    ) -> list[ABTestRow]:
        """Retrieve all arms of any A/B test touching delivery_ids, filtered by reported_on <= as_of."""
        if not delivery_ids:
            return []
        sql = (
            f"SELECT DISTINCT comparison_id FROM ab_tests "
            f"WHERE delivery_id IN ({_placeholders(len(delivery_ids))})"
        )
        comp_rows = self.db.query("ab_tests", sql, tuple(delivery_ids))
        comp_ids = [r["comparison_id"] for r in comp_rows]
        if not comp_ids:
            return []
        full_sql = (
            f"SELECT * FROM ab_tests WHERE comparison_id IN ({_placeholders(len(comp_ids))}) "
            "ORDER BY comparison_id, arm_id, delivery_id"
        )
        rows = self.db.query("ab_tests", full_sql, tuple(comp_ids))
        return filter_ab_tests_as_of([ABTestRow(**r) for r in rows], as_of)

    def get_deliveries_by_ids(self, delivery_ids: list[str], as_of: str) -> list[DeliveryRecord]:
        """Retrieve specific delivery records by delivery_id with delivery_date <= as_of."""
        if not delivery_ids:
            return []
        sql = (
            f"SELECT * FROM delivery_report WHERE delivery_id IN ({_placeholders(len(delivery_ids))}) "
            "ORDER BY delivery_id"
        )
        rows = self.db.query("delivery_report", sql, tuple(delivery_ids))
        return filter_deliveries_as_of([DeliveryRecord(**r) for r in rows], as_of)

    def get_video_segments(self, delivery_ids: list[str], as_of: str) -> list[VideoSegmentMetric]:
        """Retrieve video segment metrics for delivery_ids with reported_on <= as_of."""
        if not delivery_ids:
            return []
        sql = (
            f"SELECT * FROM video_segment_metrics "
            f"WHERE delivery_id IN ({_placeholders(len(delivery_ids))}) "
            "ORDER BY delivery_id, segment_start_ms"
        )
        rows = self.db.query("video_segment_metrics", sql, tuple(delivery_ids))
        return filter_video_segments_as_of([VideoSegmentMetric(**r) for r in rows], as_of)
