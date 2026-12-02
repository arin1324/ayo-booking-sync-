"""Konfigurasi AVM internal: pemisahan sandbox/production dan pengaman tulis."""

from __future__ import annotations

import pytest

from app.config import (
    AVM_HOSTS,
    AVM_TOKEN_FILES,
    AVM_VENUE_IDS,
    ConfigError,
    avm_banner,
    load_config,
)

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


def test_production_avm_uses_calendar_token_file():
    """Token AVM production = token kalender (dikonfirmasi pemilik 2026-12-01)."""

    cfg = load_config({**BASE_ENV, "AYO_ENV": "production"})
    assert cfg.avm_token_file == cfg.token_file == "/etc/ayo-sync/mobile_token"

    # Bila token kalender diarahkan ke berkas lain, AVM production ikut.
    cfg = load_config(
        {
            **BASE_ENV,
            "AYO_ENV": "production",
            "AYO_TOKEN_FILE": "/tmp/kalender.token",
        }
    )
    assert cfg.avm_token_file == "/tmp/kalender.token"

    # Sandbox tetap memakai berkas terpisah, bukan token kalender.
    sandbox = load_config({**BASE_ENV, "AYO_TOKEN_FILE": "/tmp/kalender.token"})
    assert sandbox.avm_token_file == AVM_TOKEN_FILES["sandbox"]
    assert sandbox.avm_token_file != sandbox.token_file


def test_avm_venue_follows_env_not_calendar_venue():
    """Venue AVM mengikuti AYO_ENV; venue kalender (AYO_VENUE_ID) tetap sendiri."""

    sandbox = load_config({**BASE_ENV, "AYO_VENUE_ID": "3749"})
    assert sandbox.venue_id == 3749  # kalender tetap production
    assert sandbox.avm_venue_id == AVM_VENUE_IDS["sandbox"] == 1330

    production = load_config(
        {**BASE_ENV, "AYO_ENV": "production", "AYO_VENUE_ID": "3749"}
    )
    assert production.avm_venue_id == AVM_VENUE_IDS["production"] == 3749


def test_avm_venue_can_be_overridden():
    cfg = load_config({**BASE_ENV, "AYO_AVM_VENUE_ID": "2001"})
    assert cfg.avm_venue_id == 2001
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AYO_AVM_VENUE_ID": "0"})


def test_user_id_follows_env_and_can_be_overridden():
    """user_id AVM diturunkan dari AYO_ENV; bisa ditimpa lewat AYO_USER_ID."""

    from app.config import USER_IDS

    sandbox = load_config(BASE_ENV)
    assert sandbox.user_id == USER_IDS["sandbox"] == 321105

    production = load_config({**BASE_ENV, "AYO_ENV": "production"})
    assert production.user_id == USER_IDS["production"] == 1506075

    assert load_config({**BASE_ENV, "AYO_USER_ID": "999"}).user_id == 999
    with pytest.raises(ConfigError):
        load_config({**BASE_ENV, "AYO_USER_ID": "-1"})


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


def test_db_path_follows_env_by_default():
    """Tanpa AYO_DB_PATH, database mengikuti AYO_ENV (sandbox vs production)."""

    base = {"AYO_API_KEY": "z" * 32}
    assert load_config(base).db_path == "/var/lib/ayo-sync/sandbox.db"
    assert (
        load_config({**base, "AYO_ENV": "production"}).db_path
        == "/var/lib/ayo-sync/bookings.db"
    )
    # Nilai eksplisit tetap menang.
    assert load_config({**base, "AYO_DB_PATH": "/tmp/lain.db"}).db_path == "/tmp/lain.db"


def test_avm_db_path_separated_in_sandbox_only():
    """Database lapangan terpisah di sandbox; production memakai database utama."""

    base = {"AYO_API_KEY": "z" * 32}

    # Sandbox: lapangan punya berkas sendiri, terpisah dari database utama.
    sandbox = load_config(base)
    assert sandbox.avm_db_path == "/var/lib/ayo-sync/avm-sandbox.db"
    assert sandbox.avm_db_path != sandbox.db_path

    # Kasus pemilik: CRM memakai bookings.db tetapi AYO_ENV tetap sandbox.
    mixed = load_config({**base, "AYO_DB_PATH": "/var/lib/ayo-sync/bookings.db"})
    assert mixed.db_path == "/var/lib/ayo-sync/bookings.db"
    assert mixed.avm_db_path == "/var/lib/ayo-sync/avm-sandbox.db"

    # Production: lapangan memakai database utama (dibutuhkan jadwal).
    production = load_config({**base, "AYO_ENV": "production"})
    assert production.avm_db_path == production.db_path == "/var/lib/ayo-sync/bookings.db"

    # Boleh ditimpa eksplisit di mana pun.
    custom = load_config({**base, "AYO_AVM_DB_PATH": "/tmp/lapangan.db"})
    assert custom.avm_db_path == "/tmp/lapangan.db"


def test_serve_and_production_db_defaults():
    """Mode sandbox: serve=sandbox.db, sync produksi=bookings.db (terpisah)."""

    base = {"AYO_API_KEY": "z" * 32}

    sandbox = load_config(base)
    assert sandbox.serve_db_path == "/var/lib/ayo-sync/sandbox.db"
    assert sandbox.production_db_path == "/var/lib/ayo-sync/bookings.db"
    assert (
        sandbox.sandbox_calendar_base_url
        == "https://beta-1.ayodev.xyz/api/v2/venue_booking/path"
    )

    # Meski AYO_DB_PATH diarahkan ke produksi, DB serve sandbox tetap terpisah.
    mixed = load_config({**base, "AYO_DB_PATH": "/var/lib/ayo-sync/bookings.db"})
    assert mixed.serve_db_path == "/var/lib/ayo-sync/sandbox.db"
    assert mixed.production_db_path == "/var/lib/ayo-sync/bookings.db"

    # Production: serve = sync = database utama.
    production = load_config({**base, "AYO_ENV": "production"})
    assert (
        production.serve_db_path
        == production.production_db_path
        == production.db_path
        == "/var/lib/ayo-sync/bookings.db"
    )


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