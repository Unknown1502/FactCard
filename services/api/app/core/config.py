"""Centralised configuration. All model/runtime settings live here (and only here)."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- application ---
    database_url: str = "sqlite:///./factcard.db"
    frontend_origin: str = "http://localhost:3000"
    app_mode: Literal["live", "snapshot"] = "live"
    log_level: str = "INFO"

    # --- local AI runtime (Equal Access: open-weight model, local Ollama only) ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b-instruct"
    ollama_timeout_seconds: int = 1800  # total wall-clock budget for one generation (CPU inference is slow)
    ollama_connect_timeout_seconds: int = 10
    ollama_num_ctx: int = 8192
    ollama_num_predict: int = 2500
    ollama_max_concurrent: int = 1          # model calls in flight across the whole process (CPU boxes: keep at 1)
    ollama_max_retries: int = 3             # extra attempts after a transient runtime / memory error
    ollama_retry_base_seconds: float = 15.0  # backoff = base * 2^n, capped
    ollama_retry_max_seconds: float = 120.0
    ollama_temperature: float = 0.0
    ollama_seed: int = 7

    # --- collection ---
    fetch_timeout_seconds: float = 15.0
    fetch_max_bytes: int = 2_000_000
    fetch_max_redirects: int = 4
    fetch_respect_robots: bool = True
    fetch_min_interval_seconds: float = 1.0
    fetch_user_agent: str = "FactCardBot/0.1 (+public-page evidence collector; honours robots.txt)"
    allowed_ports: tuple[int, ...] = (80, 443, 8080, 8443)

    # --- limits ---
    max_competitors: int = 3
    max_urls_per_competitor: int = 5
    max_upload_bytes: int = 1_000_000
    max_paste_chars: int = 200_000
    max_request_body_bytes: int = 3_000_000
    chunk_target_chars: int = 1500
    analysis_max_chars_per_call: int = 5500
    analysis_max_chars_per_run: int = 30_000
    outdated_after_days: int = 540
    min_quote_chars: int = 12

    # --- pipeline ---
    worker_threads: int = 2
    review_heartbeat_cap_seconds: int = 60

    fixtures_dir: str = Field(default="")  # empty = auto-detect repository `fixtures/`


@lru_cache
def get_settings() -> Settings:
    return Settings()
