import pytest

from billdecoder.config import ConfigError, MissingApiKey, load_settings

ENV_VARS = [
    "MODEL_PROVIDER", "MODEL_NAME", "FALLBACK_MODEL_NAME", "GEMINI_API_KEY", "CACHE_DIR",
    "ENABLE_BATCH_UI", "SESSION_BILL_LIMIT", "SESSION_QUESTION_LIMIT", "MAX_UPLOAD_MB",
]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    # An empty .env so the developer's real source/.env is never read.
    env_file = tmp_path / ".env"
    env_file.write_text("")
    return env_file


def test_missing_key_raises_readable_error(clean_env):
    settings = load_settings(clean_env)
    with pytest.raises(MissingApiKey) as exc:
        settings.require_api_key()
    assert "GEMINI_API_KEY is not set" in exc.value.message
    assert ".env" in exc.value.hint


def test_placeholder_key_counts_as_missing(clean_env, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "your-api-key-here")
    with pytest.raises(MissingApiKey):
        load_settings(clean_env).require_api_key()


def test_defaults_and_overrides(clean_env, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "abc")
    monkeypatch.setenv("ENABLE_BATCH_UI", "true")
    monkeypatch.setenv("SESSION_QUESTION_LIMIT", "7")
    settings = load_settings(clean_env)
    assert settings.require_api_key() == "abc"
    assert settings.enable_batch_ui is True
    assert settings.session_question_limit == 7
    assert settings.max_upload_mb == 5
    assert settings.cache_dir.is_absolute()


def test_bad_number_is_config_error(clean_env, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "five")
    with pytest.raises(ConfigError):
        load_settings(clean_env)


def test_unsupported_provider(clean_env, monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    with pytest.raises(ConfigError):
        load_settings(clean_env)
