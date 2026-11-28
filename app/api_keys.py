"""Kunci API per-tenant (Langkah 2a): hash, simpan, dan resolusi ke tenant.

Kunci API dibuat acak berentropi tinggi (bukan password pilihan pengguna),
sehingga penyimpanan cukup SHA-256: tidak mungkin dibalik dan brute force tidak
layak. Prefix kunci disimpan agar pencarian terindeks, lalu hash dibandingkan
dengan waktu konstan. **Kunci mentah hanya dikembalikan sekali saat dibuat**;
database hanya menyimpan hash.

Modul ini belum dipasang ke ``require_api_key`` (itu bagian runtime multi-tenant
yang ditahan sesuai keputusan Langkah 3b).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass

KEY_PREFIX_LEN = 12
KEY_BYTES = 32
KEY_PREFIX = "ayo_"


@dataclass(frozen=True)
class ApiKeyInfo:
    """Metadata kunci (tanpa kunci mentah)."""

    id: int
    tenant_id: int
    key_prefix: str
    label: str
    created_at: str
    last_used_at: str | None
    revoked_at: str | None


def hash_key(raw: str) -> str:
    """Hash SHA-256 (hex) dari kunci mentah."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_key() -> str:
    """Buat kunci API baru berentropi tinggi."""
    return KEY_PREFIX + secrets.token_urlsafe(KEY_BYTES)


def _info(row: sqlite3.Row) -> ApiKeyInfo:
    return ApiKeyInfo(
        id=int(row["id"]),
        tenant_id=int(row["tenant_id"]),
        key_prefix=str(row["key_prefix"]),
        label=str(row["label"]),
        created_at=str(row["created_at"]),
        last_used_at=row["last_used_at"],
        revoked_at=row["revoked_at"],
    )


def create_api_key(
    conn: sqlite3.Connection,
    tenant_id: int,
    *,
    now: str,
    label: str = "",
    raw_key: str | None = None,
) -> tuple[str, ApiKeyInfo]:
    """Simpan kunci baru untuk satu tenant; kembalikan ``(kunci_mentah, info)``.

    ``raw_key`` hanya dipakai pada test; produksi memakai :func:`generate_key`.
    """
    raw = raw_key or generate_key()
    prefix = raw[:KEY_PREFIX_LEN]
    key_hash = hash_key(raw)
    with conn:
        cursor = conn.execute(
            "INSERT INTO tenant_api_keys "
            "(tenant_id, key_prefix, key_hash, label, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (tenant_id, prefix, key_hash, label, now),
        )
        row = conn.execute(
            "SELECT * FROM tenant_api_keys WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    assert row is not None
    return raw, _info(row)


def resolve_api_key(conn: sqlite3.Connection, raw: str | None) -> int | None:
    """Petakan kunci mentah ke ``tenant_id``; ``None`` bila tidak cocok/dicabut."""
    if not raw:
        return None
    prefix = raw[:KEY_PREFIX_LEN]
    key_hash = hash_key(raw)
    rows = conn.execute(
        "SELECT tenant_id, key_hash FROM tenant_api_keys "
        "WHERE key_prefix = ? AND revoked_at IS NULL",
        (prefix,),
    ).fetchall()
    matched: int | None = None
    for row in rows:
        if hmac.compare_digest(key_hash, str(row["key_hash"])):
            matched = int(row["tenant_id"])
    return matched


def touch_api_key(conn: sqlite3.Connection, raw: str, now: str) -> None:
    """Catat waktu pakai terakhir (dipanggil terpisah agar GET tetap murah)."""
    with conn:
        conn.execute(
            "UPDATE tenant_api_keys SET last_used_at = ? WHERE key_hash = ?",
            (now, hash_key(raw)),
        )


def revoke_api_key(conn: sqlite3.Connection, raw: str, now: str) -> bool:
    """Cabut kunci (tidak menghapus baris), kembalikan apakah ada yang berubah."""
    with conn:
        cursor = conn.execute(
            "UPDATE tenant_api_keys SET revoked_at = ? "
            "WHERE key_hash = ? AND revoked_at IS NULL",
            (now, hash_key(raw)),
        )
    return cursor.rowcount > 0


def list_api_keys(conn: sqlite3.Connection, tenant_id: int) -> list[ApiKeyInfo]:
    """Daftar metadata kunci milik satu tenant (tanpa kunci mentah)."""
    rows = conn.execute(
        "SELECT * FROM tenant_api_keys WHERE tenant_id = ? ORDER BY id",
        (tenant_id,),
    ).fetchall()
    return [_info(row) for row in rows]