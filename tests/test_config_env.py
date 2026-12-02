"""Konfigurasi AYO_ENV dan berkas .env (kerangka sandbox/production)."""

from __future__ import annotations

import pytest

from app.config import (
    OPENAPI_HOSTS,
    ConfigError,
    load_config,
    mode_banner,
    read_env_files,
)

BASE_ENV = {"AYO_API_KEY": "z" * 32, "AYO_DB_PATH": "/tmp/x.db"}
SECRET_ENV_KEYS = (
    "AYO_ENV",
    "AYO_VENUE_CODE",
    "AYO_PRIVATE_KEY",
    "AYO_API_TOKEN",
    "AYO_BASE_URL",
    "AYO_CALENDAR_BASE_URL",
    "AYO_DB_PATH",
    "AYO_API_KEY",
)


def test_default_env_is_sandbox():
    cfg = load_config(BASE_ENV)
    assert cfg.env == "sandbox"
    assert cfg.openapi_base_url == OPENAPI_HOSTS["sandbox"]


def test_production_selects_prod_host():
    cfg = load_config({**BASE_ENV, "AYO_ENV": "production"})
    assert cfg.env == "production"
    assert cfg.openapi_base_url == OPENAPI_HOSTS["production"]


def test_invalid_env_rejected():
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AYO_ENV": "staging"})


def test_openapi_base_url_can_be_overridden():
    cfg = load_config({**BASE_ENV, "AYO_BASE_URL": "https://contoh.test/api/"})
    assert cfg.openapi_base_url == "https://contoh.test/api"


def test_calendar_base_url_default_unchanged():
    cfg = load_config(BASE_ENV)
    assert cfg.base_url.startswith("https://api-new.ayo.co.id")


def test_api_rate_limit_default_supports_many_dashboard_users():
    """Bawaan 600/menit agar puluhan pengguna tidak saling kena 429."""
    cfg = load_config(BASE_ENV)
    assert cfg.api_rate_limit == 600
    assert cfg.api_rate_window == 60
    assert load_config({**BASE_ENV, "API_RATE_LIMIT": "120"}).api_rate_limit == 120


def test_calendar_base_url_legacy_fallback():
    """AYO_BASE_URL lama (endpoint kalender) tetap dihormati; Open API tetap default."""
    legacy = "https://kalender.test/api/v2/venue_booking/path"
    cfg = load_config({**BASE_ENV, "AYO_BASE_URL": legacy})
    assert cfg.base_url == legacy
    assert cfg.openapi_base_url == OPENAPI_HOSTS["sandbox"]


def test_calendar_base_url_explicit_key():
    cfg = load_config({**BASE_ENV, "AYO_CALENDAR_BASE_URL": "https://kal2.test/x"})
    assert cfg.base_url == "https://kal2.test/x"


def test_openapi_credentials_optional_and_read():
    cfg = load_config(BASE_ENV)
    assert (cfg.venue_code, cfg.private_key, cfg.api_token) == ("", "", "")
    cfg2 = load_config(
        {
            **BASE_ENV,
            "AYO_VENUE_CODE": "ABCDEFGHIJ",
            "AYO_PRIVATE_KEY": "pk",
            "AYO_API_TOKEN": "tok",
        }
    )
    assert cfg2.venue_code == "ABCDEFGHIJ"
    assert cfg2.private_key == "pk"
    assert cfg2.api_token == "tok"


def test_write_enabled_defaults_false_and_can_be_enabled():
    """Endpoint tulis mati secara bawaan; harus diaktifkan eksplisit."""
    assert load_config(BASE_ENV).write_enabled is False
    assert (
        load_config({**BASE_ENV, "AYO_WRITE_ENABLED": "true"}).write_enabled
        is True
    )
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AYO_WRITE_ENABLED": "mungkin"})


def test_webhook_defaults_disabled():
    cfg = load_config(BASE_ENV)
    assert cfg.webhook_enabled is False
    assert cfg.webhook_auth == "signature"
    assert cfg.webhook_secret == ""
    assert cfg.webhook_max_body_bytes == 65536
    assert cfg.webhook_rate_limit == 120


def test_webhook_enabled_requires_strong_url_safe_secret():
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AYO_WEBHOOK_ENABLED": "true"})
    with pytest.raises(ConfigError):
        load_config(
            {
                **BASE_ENV,
                "AYO_WEBHOOK_ENABLED": "true",
                "AYO_WEBHOOK_SECRET": "pendek",
            }
        )
    with pytest.raises(ConfigError):
        load_config(
            {
                **BASE_ENV,
                "AYO_WEBHOOK_ENABLED": "true",
                "AYO_WEBHOOK_SECRET": "x" * 31 + "+",
            }
        )
    cfg = load_config(
        {
            **BASE_ENV,
            "AYO_WEBHOOK_ENABLED": "true",
            "AYO_WEBHOOK_SECRET": "x" * 32,
        }
    )
    assert cfg.webhook_enabled is True


def test_webhook_invalid_auth_mode_rejected():
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AYO_WEBHOOK_AUTH": "basic"})


def test_mode_banner_shows_mode():
    cfg = load_config({**BASE_ENV, "AYO_ENV": "production"})
    assert "PRODUCTION" in mode_banner(cfg)


def _clear_secret_env(monkeypatch):
    for key in SECRET_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_active_env_file_wins_over_template(tmp_path, monkeypatch):
    """``.env`` (berkas aktif) menang atas template ``.env.<AYO_ENV>``."""
    _clear_secret_env(monkeypatch)
    (tmp_path / ".env").write_text(
        "AYO_ENV=production\nAYO_VENUE_CODE=FROMDOTENV\n", encoding="utf-8"
    )
    (tmp_path / ".env.production").write_text(
        "AYO_VENUE_CODE=FROMPROD\n", encoding="utf-8"
    )
    merged = read_env_files(tmp_path)
    assert merged["AYO_ENV"] == "production"
    assert merged["AYO_VENUE_CODE"] == "FROMDOTENV"


def test_template_fills_keys_missing_from_active_file(tmp_path, monkeypatch):
    """Template hanya mengisi key yang tidak ada di ``.env``."""
    _clear_secret_env(monkeypatch)
    (tmp_path / ".env").write_text("AYO_ENV=production\n", encoding="utf-8")
    (tmp_path / ".env.production").write_text(
        "AYO_VENUE_CODE=FROMPROD\nAYO_PRIVATE_KEY=FROMPRODKEY\n", encoding="utf-8"
    )
    merged = read_env_files(tmp_path)
    assert merged["AYO_VENUE_CODE"] == "FROMPROD"
    assert merged["AYO_PRIVATE_KEY"] == "FROMPRODKEY"


def test_real_environment_wins_over_files(tmp_path, monkeypatch):
    _clear_secret_env(monkeypatch)
    (tmp_path / ".env").write_text("AYO_VENUE_CODE=FROMFILE\n", encoding="utf-8")
    monkeypatch.setenv("AYO_VENUE_CODE", "FROMENV")
    assert read_env_files(tmp_path)["AYO_VENUE_CODE"] == "FROMENV"


def test_load_config_from_env_files(tmp_path, monkeypatch):
    _clear_secret_env(monkeypatch)
    (tmp_path / ".env").write_text(
        "AYO_ENV=production\nAYO_VENUE_CODE=ABCDEFGHIJ\n"
        "AYO_PRIVATE_KEY=pk\nAYO_API_TOKEN=tok\n",
        encoding="utf-8",
    )
    cfg = load_config(require_api_key=False, load_env_files=True, env_files_dir=tmp_path)
    assert cfg.env == "production"
    assert cfg.venue_code == "ABCDEFGHIJ"
    assert cfg.api_token == "tok"
    assert cfg.openapi_base_url == OPENAPI_HOSTS["production"]
