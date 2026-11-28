"""Kesiapan SaaS Langkah 2a: konfigurasi per-tenant dari tabel ``tenants``.

Mengunci janji "menambah venue tidak perlu ubah env/kode": baris ``tenants``
dapat diterjemahkan menjadi ``Config`` lengkap, dan venue pemilik (tenant 1)
tetap berperilaku seperti konfigurasi env.
"""

from __future__ import annotations

import pytest

from app import db
from app.config import ConfigError
from app.tenant_config import (
    build_tenant_config,
    get_tenant,
    list_active_tenants,
)

TS = "2026-11-28T00:00:00Z"


def _seed_tenant(conn, tenant_id: int, **overrides) -> None:
    values = dict(
        tenant_id=tenant_id,
        slug=f"venue-{tenant_id}",
        name=f"Venue {tenant_id}",
        venue_id=3749 + tenant_id,
        venue_code=f"CODE{tenant_id}",
        timezone="Asia/Makassar",
        field_ids=f"1047{tenant_id}",
        window_days=30,
    )
    values.update(overrides)
    db.ensure_tenant(conn, ts=TS, **values)


def test_get_tenant_roundtrip(conn):
    _seed_tenant(conn, 1)
    rec = get_tenant(conn, 1)
    assert rec is not None
    assert rec.tenant_id == 1
    assert rec.venue_id == 3750
    assert rec.venue_code == "CODE1"
    assert rec.field_ids == (10471,)
    assert rec.timezone == "Asia/Makassar"
    assert rec.window_days == 30
    assert rec.active is True


def test_get_tenant_missing_returns_none(conn):
    assert get_tenant(conn, 999) is None


def test_list_active_tenants_excludes_inactive_and_is_ordered(conn):
    _seed_tenant(conn, 2)
    _seed_tenant(conn, 1)
    with conn:
        conn.execute("UPDATE tenants SET active = 0 WHERE tenant_id = 2")
    ids = [rec.tenant_id for rec in list_active_tenants(conn)]
    assert ids == [1]


def test_build_tenant_config_overrides_venue_fields(conn, make_config):
    base = make_config()
    _seed_tenant(
        conn,
        2,
        venue_id=4800,
        venue_code="VENUE2",
        timezone="Asia/Jakarta",
        field_ids="20001, 20002",
        window_days=14,
    )
    rec = get_tenant(conn, 2)
    assert rec is not None

    cfg = build_tenant_config(base, rec)

    assert cfg.tenant_id == 2
    assert cfg.venue_id == 4800
    assert cfg.venue_code == "VENUE2"
    assert cfg.tz == "Asia/Jakarta"
    assert cfg.field_ids == (20001, 20002)
    assert cfg.window_days == 14
    # Nilai non-venue tetap dari base.
    assert cfg.db_path == base.db_path
    assert cfg.api_key == base.api_key
    assert cfg.token_file == base.token_file
    assert cfg.base_url == base.base_url


def test_build_tenant_config_falls_back_when_empty(conn, make_config):
    base = make_config(field_ids=(10479, 10480), venue_id=3749, window_days=30)
    _seed_tenant(
        conn,
        1,
        venue_id=0,
        venue_code="",
        timezone="",
        field_ids="",
        window_days=0,
    )
    rec = get_tenant(conn, 1)
    assert rec is not None

    cfg = build_tenant_config(base, rec)

    assert cfg.tenant_id == 1
    # Kolom tenant yang kosong tidak menimpa base.
    assert cfg.field_ids == (10479, 10480)
    assert cfg.venue_id == 3749
    assert cfg.tz == base.tz
    assert cfg.window_days == 30


def test_parse_field_ids_rejects_non_number(conn):
    _seed_tenant(conn, 1, field_ids="10479,abc")
    with pytest.raises(ConfigError):
        get_tenant(conn, 1)
