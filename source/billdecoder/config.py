"""Settings loaded from the environment (and source/.env), plus the typed errors shown to users."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

SOURCE_DIR = Path(__file__).resolve().parent.parent
PLACEHOLDER_KEYS = {"", "your-api-key-here"}
SUPPORTED_PROVIDERS = {"gemini"}


class BillDecoderError(Exception):
    """Base error with a user-facing message and a suggested next step."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        return f"{self.message} {self.hint}".strip()


class MissingApiKey(BillDecoderError):
    pass


class ConfigError(BillDecoderError):
    pass


class UnreadableImage(BillDecoderError):
    pass


class ModelError(BillDecoderError):
    pass


class QuotaExceeded(BillDecoderError):
    pass


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}.", f"Fix {name} in source/.env.")


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    model_provider: str
    model_name: str
    fallback_model_name: str
    api_key: str
    cache_dir: Path
    enable_batch_ui: bool
    session_bill_limit: int
    session_question_limit: int
    max_upload_mb: int

    def require_api_key(self) -> str:
        if self.api_key in PLACEHOLDER_KEYS:
            raise MissingApiKey(
                "GEMINI_API_KEY is not set.",
                "Copy source/.env.example to source/.env and add your Google AI Studio key "
                "(or set it in the app's secrets when deployed).",
            )
        return self.api_key


def load_settings(env_file: Path | None = None) -> Settings:
    """Read settings; values already in the environment win over the .env file."""
    load_dotenv(env_file or SOURCE_DIR / ".env", override=False)

    provider = os.getenv("MODEL_PROVIDER", "gemini").strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ConfigError(
            f"MODEL_PROVIDER={provider!r} is not supported.",
            "Set MODEL_PROVIDER=gemini in source/.env.",
        )

    cache_dir = Path(os.getenv("CACHE_DIR", ".cache").strip() or ".cache")
    if not cache_dir.is_absolute():
        cache_dir = SOURCE_DIR / cache_dir

    return Settings(
        model_provider=provider,
        model_name=os.getenv("MODEL_NAME", "gemini-3.1-flash-lite").strip(),
        fallback_model_name=os.getenv("FALLBACK_MODEL_NAME", "").strip(),
        api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        cache_dir=cache_dir,
        enable_batch_ui=_bool_env("ENABLE_BATCH_UI", False),
        session_bill_limit=_int_env("SESSION_BILL_LIMIT", 5),
        session_question_limit=_int_env("SESSION_QUESTION_LIMIT", 20),
        max_upload_mb=_int_env("MAX_UPLOAD_MB", 5),
    )
