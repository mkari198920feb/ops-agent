from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field(default="claude-sonnet-4-20250514", alias="ANTHROPIC_MODEL")

    chroma_persist_dir: str = Field(
        default="~/.ops-agent/chroma", alias="CHROMA_PERSIST_DIR"
    )
    embed_model: str = Field(default="all-MiniLM-L6-v2", alias="EMBED_MODEL")
    max_context_chunks: int = Field(default=5, alias="MAX_CONTEXT_CHUNKS")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @property
    def chroma_dir(self) -> Path:
        return Path(self.chroma_persist_dir).expanduser().resolve()

    def validate_key(self) -> None:
        if not self.anthropic_api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Export it or add it to a .env file."
            )


# module-level singleton — import this everywhere
settings = Settings()
