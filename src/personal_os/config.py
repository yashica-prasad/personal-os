"""Application settings, overridable via environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DATA_DIR = Path.home() / ".personal-os"


@dataclass
class Settings:
    db_path: Path = field(
        default_factory=lambda: Path(
            os.environ.get("POS_DB_PATH", DEFAULT_DATA_DIR / "personal_os.db")
        )
    )
    model: str = field(default_factory=lambda: os.environ.get("POS_MODEL", "qwen3:8b"))
    ollama_host: str | None = field(default_factory=lambda: os.environ.get("OLLAMA_HOST"))
    # qwen3 is a thinking model; thinking is disabled by default for snappier CLI use.
    think: bool = field(
        default_factory=lambda: os.environ.get("POS_THINK", "").lower() in ("1", "true", "yes")
    )
    num_ctx: int = field(default_factory=lambda: int(os.environ.get("POS_NUM_CTX", "16384")))


def get_settings() -> Settings:
    return Settings()
