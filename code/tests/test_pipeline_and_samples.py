"""End-to-end integration tests including creative cache and sample validation."""

from config.settings import Settings
from creative.inspector import CreativeInspector
from models.evidence import AdRecord
from validation.sample_validator import validate_sample_set


def test_creative_cache_returns_deterministic_text():
    settings = Settings(offline_mode=True)
    inspector = CreativeInspector(settings)
    ad = AdRecord(
        ad_id="ad_text", campaign_id="c1", ad_copy="Order now", cta="Shop Now",
        media_path="", ad_source="campaign", brand="Test"
    )
    obs = inspector.inspect_ad(ad, allow_vlm=False)
    assert obs.media_type == "text_only"
    assert obs.observed_via == "deterministic_text"


def test_all_37_sample_cases_pass_validation():
    res = validate_sample_set(offline=True)
    assert res["total"] == 37
    assert res["failed"] == 0, f"Sample failures: {res['failures']}"
    assert res["passed"] == 37
