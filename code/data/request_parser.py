"""Deterministic parser for question-embedded parameters (per-ad values, test pricing, flags)."""

import re

from models.request import MarketingRequest, ParsedRequestOverrides


def parse_request_overrides(req: MarketingRequest) -> ParsedRequestOverrides:
    """Extract structured overrides and intent flags from req.question."""
    q = req.question
    q_lower = q.lower()

    # Extract per-ad contribution terms like "$22 per qualifying unit for ad_09 and $25 for ad_11"
    per_ad_contrib: dict[str, float] = {}
    for m in re.finditer(
        r"\$(\d+(?:\.\d+)?)\s*(?:per\s+[\w\s]+?)?for\s+(ad_\d+)", q, re.IGNORECASE
    ):
        per_ad_contrib[m.group(2)] = float(m.group(1))
    for m in re.finditer(
        r"(ad_\d+)\s*(?:is|at|has|earns|contributes)?\s*\$(\d+(?:\.\d+)?)", q, re.IGNORECASE
    ):
        per_ad_contrib.setdefault(m.group(1), float(m.group(2)))

    # Extract test arm pricing if mentioned (e.g. "$25 of media for each arm", "$25 per arm")
    test_arm_cost = None
    m_arm = re.search(
        r"\$(\d+(?:\.\d+)?)\s*(?:of\s+media\s+)?(?:for\s+each|per)\s+arm", q, re.IGNORECASE
    )
    if m_arm:
        test_arm_cost = float(m_arm.group(1))

    # Extract one-time test fee if mentioned
    test_fee = 0.0
    m_fee = re.search(
        r"\$(\d+(?:\.\d+)?)\s*(?:one[- ]time|setup|production|creative)\s*fee", q, re.IGNORECASE
    )
    if m_fee:
        test_fee = float(m_fee.group(1))

    test_total = (2.0 * test_arm_cost + test_fee) if test_arm_cost is not None else None

    # Extract test deadline if mentioned
    test_deadline = None
    m_dl = re.search(r"(?:by|before)\s+(\d{4}-\d{2}-\d{2})", q)
    if m_dl:
        test_deadline = m_dl.group(1)

    return ParsedRequestOverrides(
        per_ad_contribution_usd=per_ad_contrib,
        test_arm_cost_usd=test_arm_cost,
        test_one_time_fee_usd=test_fee,
        test_total_cost_usd=test_total,
        test_deadline=test_deadline,
        mentions_creative=bool(
            re.search(r"creative|timestamp|opening|video|image|copy|headline|cta|still|shot", q_lower)
        ),
        mentions_new_creative=bool(re.search(r"new\s+(?:ad|creative|brief|version|cut)", q_lower)),
        mentions_proposed_test=bool(
            re.search(r"propose|follow-up|future\s+test|what\s+to\s+test|a/b\s+test|draft\s+a\s+controlled\s+test|opening-shot\s+test", q_lower)
        ),
        mentions_peer=bool(re.search(r"peer|competitor", q_lower)),
        mentions_forecast=bool(re.search(r"forecast|projected|uncertainty|bound", q_lower)),
    )
