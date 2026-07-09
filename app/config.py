"""Application configuration.

All runtime configuration is centralised here and sourced from environment variables
(or a local .env file) via pydantic-settings. Nothing secret is hard-coded in logic
modules — the LLM token and endpoint are injected through Settings.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """Typed, validated settings loaded once and injected as a dependency."""

    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="", extra="ignore", case_sensitive=False
    )

    # --- App ---
    app_name: str = "AI Loan Advisor Chatbot"
    app_version: str = "1.0.0"
    log_level: str = "INFO"

    # --- LLM wrapper ---
    llm_wrapper_url: str = Field(
        default="https://llm-wrapper-741152993481.asia-south1.run.app/llm/query"
    )
    # Never hard-code secrets in source. The token is supplied at runtime via the
    # LLM_API_TOKEN environment variable (see .env.example). Empty by default so a
    # missing token fails loudly rather than leaking a credential into the repo.
    llm_api_token: str = Field(default="")
    llm_timeout_seconds: int = 60
    llm_max_retries: int = 2

    # --- Domain data ---
    catalog_path: Path = BASE_DIR / "data" / "catalog.json"

    # --- Conversation ---
    history_window: int = 6  # how many recent turns to send to the LLM


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton (also the FastAPI dependency)."""
    return Settings()
