"""Application settings, read from environment variables and an optional `.env` file.

Anything that can carry a credential is a `SecretStr`, so it never appears in reprs or logs.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL_DB = "priorauth:priorauth@127.0.0.1:5433"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    app_env: Literal["local", "ci"] = "local"

    # Database
    database_url: SecretStr = SecretStr(f"postgresql+psycopg://{_LOCAL_DB}/priorauth")
    test_database_url: SecretStr = SecretStr(f"postgresql+psycopg://{_LOCAL_DB}/priorauth_test")
    checkpoint_db_url: SecretStr = SecretStr(
        f"postgresql://{_LOCAL_DB}/priorauth?options=-csearch_path%3Dlanggraph"
    )

    # Storage and API
    storage_dir: Path = Path("./data")
    api_base_url: str = "http://127.0.0.1:8000"

    # Extraction
    execution_mode: Literal["demo", "llm"] = "demo"
    llm_provider: Literal["anthropic"] = "anthropic"
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_cache_mode: Literal["off", "read", "read_write"] = "read_write"
    llm_cache_dir: Path = Path("./.cache/llm")
    llm_max_calls_per_run: int = Field(default=4, ge=1)
    llm_max_tokens: int = Field(default=16_000, ge=1, le=21_000)  # non-streaming SDK limit
    llm_timeout_s: float = Field(default=300.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0)  # SDK retries per call (plan §5.8)
    llm_max_chars_per_call: int = Field(default=60_000, ge=1_000)  # FR-12 split budget
    llm_refusal_fallback: bool = True  # server-side refusal fallback (plan §5.5)
    anthropic_api_key: SecretStr | None = None
    fixtures_dir: Path = Path("./fixtures/cases")  # demo mode: bundled sample cases

    # Limits
    max_files_per_case: int = Field(default=10, ge=1)
    max_file_mb: int = Field(default=10, ge=1)
    max_pdf_pages_per_run: int = Field(default=50, ge=1)
    max_chars_per_run: int = Field(default=60_000, ge=1)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_document_text: bool = False
    langsmith_tracing: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
