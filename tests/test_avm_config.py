"""Konfigurasi AVM internal: pemisahan sandbox/production dan pengaman tulis."""

from __future__ import annotations

import pytest

from app.config import AVM_HOSTS, AVM_TOKEN_FILES, ConfigError, avm_banner, load_config

BASE_ENV = {"AYO_API_KEY": "z" * 32, "AYO_DB_PATH": "/tmp/x.db"}


def test_avm_defaults_to_sandbox_host_and_token_file():
    cfg = load_config(BASE_ENV)
    assert cfg.env == "sandbox"
    assert cfg.avm_base_url == AVM_HOSTS["sandbox"]
    assert cfg.avm_token_file == AVM_TOKEN_FILES["sandbox"]
    assert cfg.avm_write_enabled is False


def test_avm_follows_production_env():
    cfg = load_config({**BASE_ENV, "AYO_ENV": "production"})
    assert cfg.avm_base_url == AVM_HOSTS["production"]
    assert cfg.avm_token_file == AVM_TOKEN_FILES["production"]


def test_avm_host_can_be_overridden():
    cfg = load_config({**BASE_ENV, "AYO_AVM_BASE_URL": "https://contoh.test/"})
    assert cfg.avm_base_url == "https://contoh.test"


def test_sandbox_write_can_be_enabled():
    cfg = load_config({**BASE_ENV, "AVM_WRITE_ENABLED": "true"})
    assert cfg.avm_write_enabled is True


def test_production_write_requires_double_lock():
    with pytest.raises(ConfigError):
        load_config(
            {
                **BASE_ENV,
                "AYO_ENV": "production",
                "AVM_WRITE_ENABLED": "true",
            }
        )
    cfg = load_config(
        {
            **BASE_ENV,
            "AYO_ENV": "production",
            "AVM_WRITE_ENABLED": "true",
            "AVM_ALLOW_PRODUCTION": "true",
        }
    )
    assert cfg.avm_write_enabled is True
    assert cfg.avm_allow_production is True


def test_avm_write_rejects_invalid_bool():
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AVM_WRITE_ENABLED": "mungkin"})


def test_avm_banner_mati_and_aktif_without_secret():
    cfg_off = load_config(BASE_ENV)
    assert "MATI" in avm_banner(cfg_off)

    cfg_on = load_config(
        {
            **BASE_ENV,
            "AVM_WRITE_ENABLED": "true",
            "AYO_AVM_TOKEN_FILE": "/etc/ayo-sync/avm.sandbox",
        }
    )
    banner = avm_banner(cfg_on)
    assert "AKTIF" in banner
    assert AVM_HOSTS["sandbox"] in banner
    assert "/etc/ayo-sync/avm.sandbox" in banner
    # Banner tidak boleh memuat isi token (hanya path berkas).
    assert "TOKEN-" not in banner