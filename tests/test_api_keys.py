"""Kunci API per-tenant (Langkah 2a): hash, resolusi, pencabutan, isolasi."""

from __future__ import annotations

import hashlib

from app import api_keys

TS = "2026-11-28T00:00:00Z"


def test_create_and_resolve(conn):
    raw, info = api_keys.create_api_key(conn, 1, now=TS, label="dash")

    assert raw.startswith(api_keys.KEY_PREFIX)
    assert info.tenant_id == 1
    assert info.key_prefix == raw[: api_keys.KEY_PREFIX_LEN]
    assert info.label == "dash"
    assert info.revoked_at is None
    assert api_keys.resolve_api_key(conn, raw) == 1


def test_unknown_and_empty_key(conn):
    assert api_keys.resolve_api_key(conn, None) is None
    assert api_keys.resolve_api_key(conn, "ayo_tidak_ada") is None


def test_isolated_between_tenants(conn):
    raw_one, _ = api_keys.create_api_key(conn, 1, now=TS)
    raw_two, _ = api_keys.create_api_key(conn, 2, now=TS)

    assert api_keys.resolve_api_key(conn, raw_one) == 1
    assert api_keys.resolve_api_key(conn, raw_two) == 2
    assert api_keys.resolve_api_key(conn, raw_one + "x") is None


def test_revoke(conn):
    raw, _ = api_keys.create_api_key(conn, 1, now=TS)

    assert api_keys.revoke_api_key(conn, raw, TS) is True
    assert api_keys.resolve_api_key(conn, raw) is None
    # Mencabut dua kali tidak mengubah apa-apa lagi.
    assert api_keys.revoke_api_key(conn, raw, TS) is False


def test_raw_key_never_stored(conn):
    raw, _ = api_keys.create_api_key(conn, 1, now=TS)
    rows = conn.execute("SELECT * FROM tenant_api_keys").fetchall()

    assert len(rows) == 1
    row = rows[0]
    assert row["key_hash"] == hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert raw not in str(tuple(row))
    # Prefix memang disimpan (hanya potongan awal, bukan kunci utuh).
    assert row["key_prefix"] == raw[: api_keys.KEY_PREFIX_LEN]


def test_list_is_per_tenant_and_hides_raw(conn):
    api_keys.create_api_key(conn, 1, now=TS, label="a")
    api_keys.create_api_key(conn, 1, now=TS, label="b")
    api_keys.create_api_key(conn, 2, now=TS, label="c")

    items = api_keys.list_api_keys(conn, 1)
    assert [item.label for item in items] == ["a", "b"]
    assert all(item.tenant_id == 1 for item in items)


def test_touch_updates_last_used(conn):
    raw, _ = api_keys.create_api_key(conn, 1, now=TS)
    api_keys.touch_api_key(conn, raw, "2026-11-28T01:00:00Z")
    items = api_keys.list_api_keys(conn, 1)
    assert items[0].last_used_at == "2026-11-28T01:00:00Z"