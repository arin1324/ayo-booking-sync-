"""Konfigurasi payment link single: bawaan mati dan pengaman production."""

from __future__ import annotations

import pytest

from app.config import ConfigError, load_config, payment_banner

BASE_ENV = {"AYO_API_KEY": "z" * 32, "AYO_DB_PATH": "/tmp/x.db"}


def test_payment_write_disabled_by_default():
    cfg = load_config(BASE_ENV)
    assert cfg.payment_write_enabled is False
    assert cfg.payment_allow_production is False
    assert "MATI" in payment_banner(cfg)


def test_payment_write_uses_avm_host_and_token():
    cfg = load_config(
        {
            **BASE_ENV,
            "AYO_PAYMENT_WRITE_ENABLED": "true",
            "AYO_AVM_TOKEN_FILE": "/tmp/token-uji",
        }
    )
    assert cfg.payment_write_enabled is True
    assert cfg.avm_base_url == "https://beta-1.ayodev.xyz"
    assert cfg.avm_token_file == "/tmp/token-uji"
    assert "AKTIF" in payment_banner(cfg)


def test_payment_write_production_requires_allow_production():
    with pytest.raises(ConfigError):
        load_config(
            {
                **BASE_ENV,
                "AYO_ENV": "production",
                "AYO_PAYMENT_WRITE_ENABLED": "true",
            }
        )


def test_payment_write_production_allowed_with_explicit_approval():
    cfg = load_config(
        {
            **BASE_ENV,
            "AYO_ENV": "production",
            "AYO_PAYMENT_WRITE_ENABLED": "true",
            "AYO_PAYMENT_ALLOW_PRODUCTION": "true",
        }
    )
    assert cfg.payment_write_enabled is True
    assert cfg.payment_allow_production is True
