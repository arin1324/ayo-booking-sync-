"""Konfigurasi per-tenant (kesiapan SaaS, Langkah 2a).

Sampai Langkah 1, konfigurasi venue hanya dibaca dari satu environment
(``/etc/ayo-sync/env``). Modul ini menambahkan pembacaan dari tabel ``tenants``
sehingga menambah venue tidak lagi memerlukan perubahan env/kode.

Cakupan Langkah 2a **hanya** menerjemahkan baris ``tenants`` (data non-rahasia)
menjadi :class:`~app.config.Config`. Kredensial rahasia per-tenant
(``mobile_token``, ``private_key``, ...) belum dibaca di sini; itu bagian
Langkah 2b agar keputusan enkripsi/master key diambil lebih dulu.

Nilai yang belum ada di baris tenant (mis. kolom kosong) jatuh kembali ke
``Config`` dasar (env). Dengan begitu venue pemilik (tenant 1) berperilaku
persis sama seperti sebelumnya.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace
from typing import Any

from .config import Config, ConfigError


@dataclass(frozen=True)
class TenantRecord:
    """Baris ``tenants`` yang sudah divalidasi (tanpa rahasia)."""

    tenant_id: int
    slug: str
    name: str
    venue_id: int
    venue_code: str
    timezone: str
    field_ids: tuple[int, ...]
    window_days: int
    active: bool


def _parse_field_ids(raw: Any) -> tuple[int, ...]:
    """Ubah ``"10479,10480"`` menjadi ``(10479, 10480)``; toleran nilai kosong."""
    if raw is None:
        return ()
    text = str(raw).strip()
    if not text:
        return ()
    values: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            values.append(int(part))
        except ValueError:
            raise ConfigError(
                f"tenants.field_ids berisi nilai bukan bilangan: {part!r}"
            ) from None
    return tuple(values)


def _row_to_record(row: sqlite3.Row) -> TenantRecord:
    return TenantRecord(
        tenant_id=int(row["tenant_id"]),
        slug=str(row["slug"] or ""),
        name=str(row["name"] or ""),
        venue_id=int(row["venue_id"] or 0),
        venue_code=str(row["venue_code"] or ""),
        timezone=str(row["timezone"] or ""),
        field_ids=_parse_field_ids(row["field_ids"]),
        window_days=int(row["window_days"] or 0),
        active=bool(row["active"]),
    )


def get_tenant(conn: sqlite3.Connection, tenant_id: int) -> TenantRecord | None:
    """Ambil satu tenant; ``None`` bila tidak ada."""
    row = conn.execute(
        "SELECT * FROM tenants WHERE tenant_id = ?", (tenant_id,)
    ).fetchone()
    if row is None:
        return None
    return _row_to_record(row)


def list_active_tenants(conn: sqlite3.Connection) -> list[TenantRecord]:
    """Semua tenant aktif, urut ``tenant_id`` (stabil untuk penjadwalan)."""
    rows = conn.execute(
        "SELECT * FROM tenants WHERE active = 1 ORDER BY tenant_id"
    ).fetchall()
    return [_row_to_record(row) for row in rows]


def build_tenant_config(base: Config, rec: TenantRecord) -> Config:
    """Turunkan :class:`Config` untuk satu tenant dari ``base`` + baris tenant.

    Hanya kolom venue yang ditimpa; sisanya (``db_path``, ``api_key``, batas
    laju, timeout, berkas token) tetap dari ``base``. Kolom tenant yang kosong
    (belum diisi) **tidak** menimpa ``base`` supaya layanan tidak rusak karena
    data setengah jadi.
    """
    overrides: dict[str, Any] = {"tenant_id": rec.tenant_id}
    if rec.field_ids:
        overrides["field_ids"] = rec.field_ids
    if rec.venue_id > 0:
        overrides["venue_id"] = rec.venue_id
    if rec.venue_code:
        overrides["venue_code"] = rec.venue_code
    if rec.timezone:
        overrides["tz"] = rec.timezone
    if rec.window_days > 0:
        overrides["window_days"] = rec.window_days
    return replace(base, **overrides)
