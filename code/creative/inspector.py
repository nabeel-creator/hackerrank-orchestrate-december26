"""Creative asset inspector with content-hash caching and optional VLM analysis."""

import hashlib
import json
from pathlib import Path
from typing import Literal, Optional

from config.settings import Settings
from models.campaign import CreativeObservation
from models.evidence import AdRecord, VideoSegmentMetric


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class CreativeInspector:
    """Inspects ad copy, images, and videos with persistent content-hash caching."""

    def __init__(self, settings: Settings, usage_tracker=None) -> None:
        self.settings = settings
        self.usage_tracker = usage_tracker
        self.cache_file = settings.cache_dir / "creative_cache.json"
        self._cache: dict[str, dict] = {}
        self._load_cache()

    def _load_cache(self) -> None:
        if self.cache_file.exists():
            try:
                self._cache = json.loads(self.cache_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._cache = {}

    def _save_cache(self) -> None:
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        self.cache_file.write_text(
            json.dumps(self._cache, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def inspect_ad(
        self,
        ad: AdRecord,
        video_segments: Optional[list[VideoSegmentMetric]] = None,
        allow_vlm: bool = True,
    ) -> CreativeObservation:
        """Return a CreativeObservation for ad, using cache when content hash matches."""
        if not ad.media_path:
            return CreativeObservation(
                ad_id=ad.ad_id,
                media_path="",
                media_type="text_only",
                content_hash=hashlib.sha256((ad.ad_copy or "").encode("utf-8")).hexdigest()[:16],
                ad_copy=ad.ad_copy,
                cta=ad.cta,
                visual_summary="Text-only ad (no attached image or video).",
                key_elements=[k for k in [ad.cta] if k],
                observed_via="deterministic_text",
            )

        media_file = self.settings.dataset_dir / ad.media_path
        ext = Path(ad.media_path).suffix.lower()
        media_type: Literal["text_only", "image", "video"] = (
            "video" if ext == ".mp4" else "image"
        )

        if not media_file.exists():
            return CreativeObservation(
                ad_id=ad.ad_id,
                media_path=ad.media_path,
                media_type=media_type,
                content_hash="missing",
                ad_copy=ad.ad_copy,
                cta=ad.cta,
                visual_summary=f"Media file not found at {ad.media_path}.",
                observed_via="metadata_only",
            )

        content_hash = _sha256_file(media_file)[:16]
        cache_key = f"{ad.media_path}::{content_hash}"

        ts_notes = []
        if video_segments:
            for seg in video_segments:
                ts_notes.append(
                    f"{seg.segment_start_ms/1000:.1f}s-{seg.segment_end_ms/1000:.1f}s: "
                    f"playbacks {seg.playbacks_at_start}->{seg.playbacks_at_end}, cta_clicks={seg.cta_clicks}"
                )

        if cache_key in self._cache:
            cached = self._cache[cache_key]
            return CreativeObservation(
                ad_id=ad.ad_id,
                media_path=ad.media_path,
                media_type=media_type,
                content_hash=content_hash,
                ad_copy=ad.ad_copy,
                cta=ad.cta,
                visual_summary=cached.get("visual_summary", ""),
                key_elements=cached.get("key_elements", []),
                video_timestamps=ts_notes or cached.get("video_timestamps", []),
                observed_via="vlm_cached",
            )

        # If VLM is enabled and allowed for this request, call Gemini Vision on image/video
        if allow_vlm and self.settings.llm_enabled:
            vlm_result = self._run_gemini_vlm(media_file, media_type, ad)
            if vlm_result is not None:
                self._cache[cache_key] = vlm_result
                self._save_cache()
                return CreativeObservation(
                    ad_id=ad.ad_id,
                    media_path=ad.media_path,
                    media_type=media_type,
                    content_hash=content_hash,
                    ad_copy=ad.ad_copy,
                    cta=ad.cta,
                    visual_summary=vlm_result.get("visual_summary", ""),
                    key_elements=vlm_result.get("key_elements", []),
                    video_timestamps=ts_notes or vlm_result.get("video_timestamps", []),
                    observed_via="vlm_cached",
                )

        return CreativeObservation(
            ad_id=ad.ad_id,
            media_path=ad.media_path,
            media_type=media_type,
            content_hash=content_hash,
            ad_copy=ad.ad_copy,
            cta=ad.cta,
            visual_summary=f"{media_type.capitalize()} asset at {ad.media_path}.",
            key_elements=[k for k in [ad.cta] if k],
            video_timestamps=ts_notes,
            observed_via="metadata_only",
        )

    def _run_gemini_vlm(
        self, media_file: Path, media_type: str, ad: AdRecord
    ) -> Optional[dict]:
        """Inspect an image or video asset once using Gemini VLM and return structured observations."""
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.settings.effective_api_key)
            prompt = (
                f"Inspect this {media_type} ad creative for {ad.brand} (ad_id={ad.ad_id}). "
                "Describe only directly observed visual scenes, objects, text overlays, and if video, "
                "key timestamp ranges (MM:SS-MM:SS from 00:00). Return strict JSON with keys: "
                "visual_summary (string), key_elements (list of strings), video_timestamps (list of strings)."
            )
            data = media_file.read_bytes()
            mime = "video/mp4" if media_type == "video" else "image/jpeg"
            resp = client.models.generate_content(
                model=self.settings.gemini_vision_model,
                contents=[
                    types.Part.from_bytes(data=data, mime_type=mime),
                    prompt,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.0,
                ),
            )
            if self.usage_tracker and getattr(resp, "usage_metadata", None):
                um = resp.usage_metadata
                self.usage_tracker.record(
                    model=self.settings.gemini_vision_model,
                    input_tokens=getattr(um, "prompt_token_count", 0) or 0,
                    output_tokens=getattr(um, "candidates_token_count", 0) or 0,
                    purpose="vlm_creative",
                )
            return json.loads(resp.text)
        except Exception:
            return None
