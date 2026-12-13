"""Application settings and configuration for the Campaign Intelligence Agent."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = REPO_ROOT / "dataset"


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or code/.env."""

    model_config = SettingsConfigDict(
        env_file=str(CODE_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    google_api_key: str = ""
    gemini_text_model: str = "gemini-2.5-flash"
    gemini_vision_model: str = "gemini-2.5-flash"
    offline_mode: bool = False

    dataset_dir: Path = DATASET_DIR
    cache_dir: Path = CODE_ROOT / "cache"
    prompts_dir: Path = CODE_ROOT / "config" / "prompts"
    log_dir: Path = CODE_ROOT / "logs"

    max_llm_retries: int = 2
    llm_timeout_seconds: float = 45.0

    @property
    def effective_api_key(self) -> str:
        """Return the configured Gemini/Google API key if available."""
        return (self.gemini_api_key or self.google_api_key).strip()

    @property
    def llm_enabled(self) -> bool:
        """Return True when LLM calls are enabled and an API key is present."""
        return not self.offline_mode and bool(self.effective_api_key)


def get_settings() -> Settings:
    """Instantiate Settings."""
    return Settings()
