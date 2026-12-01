"""Sinkronisasi tabel ``fields`` lokal dari AVM ``field-list``.

Tabel ``fields`` adalah cermin lokal untuk kelola lapangan. Di production ia
tinggal di database utama sehingga dipakai ``GET /fields``, ``GET /schedule``
dan perhitungan ketersediaan. Di sandbox ia berada di database terpisah
(``AYO_AVM_DB_PATH``) agar data lapangan venue uji tidak mencampur database
produksi; jadwal/ketersediaan tetap membaca database utama.

Sinkronisasi ini memperbarui kolom manajemen (harga, status, gambar, dsb.) dari
AYO tanpa menghapus data lama.

Kolom jadwal (``open_time``/``close_time``) tidak ditimpa di sini: nilai itu
dikelola oleh sinkronisasi kalender (``app/sync.py``). Untuk baris baru, nilai
buka/tutup diisi dari ``field-list`` bila tersedia, atau default 00:00/23:59
sampai sinkronisasi kalender berikutnya melengkapinya.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from typing import Any, Iterable

from .ayo_avm import AvmClient
from .ayo_client import AyoError

logger = logging.getLogger("ayo.fields_sync")

DEFAULT_OPEN = "00:00"
DEFAULT_CLOSE = "23:59"

_INSERT_SQL = """
INSERT INTO fields
    (tenant_id, field_id, name, sport, session_duration, open_time, close_time,
     updated_at, description, base_price, strike_price, is_active, field_type,
     field_mat_type, sport_ids, image_id, managed_at)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
"""

_UPDATE_SQL = """
UPDATE fields SET
    name = ?,
    sport = COALESCE(?, sport),
    session_duration = ?,
    description = ?,
    base_price = ?,
    strike_price = ?,
    is_active = ?,
    field_type = ?,
    field_mat_type = ?,
    sport_ids = ?,
    image_id = ?,
    managed_at = ?,
    updated_at = ?
WHERE tenant_id = ? AND field_id = ?
"""


def _as_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_opt_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _first_image_id(field: dict[str, Any]) -> int | None:
    images = field.get("images")
    if not isinstance(images, list):
        return None
    for item in images:
        if isinstance(item, dict):
            image_id = _as_opt_int(item.get("id"))
        else:
            image_id = _as_opt_int(item)
        if image_id is not None:
            return image_id
    return None


def _sport_ids(field: dict[str, Any]) -> list[Any] | None:
    """Ambil daftar ID olahraga dari ``sport_ids`` atau ``sports[].id``."""

    values = field.get("sport_ids")
    if isinstance(values, list):
        return [value for value in values if isinstance(value, (int, str))]
    sports = field.get("sports")
    if isinstance(sports, list):
        ids = [
            item.get("id")
            for item in sports
            if isinstance(item, dict) and item.get("id") is not None
        ]
        return ids or None
    return None


def _sport_ids_json(field: dict[str, Any]) -> str | None:
    values = _sport_ids(field)
    if values:
        return json.dumps(values)
    return None


def _desc_point(field: dict[str, Any], title: str) -> str | None:
    """Ambil ``content`` dari ``desc_points`` berdasarkan judul (mis. jenis lapangan)."""

    points = field.get("desc_points")
    if not isinstance(points, list):
        return None
    wanted = title.strip().lower()
    for item in points:
        if not isinstance(item, dict):
            continue
        if str(item.get("title") or "").strip().lower() != wanted:
            continue
        content = item.get("content")
        return str(content) if content not in (None, "") else None
    return None


def _sport_name(field: dict[str, Any]) -> str | None:
    value = field.get("sport_name") or field.get("sport")
    if value:
        return str(value)
    sports = field.get("sports")
    if isinstance(sports, list):
        for item in sports:
            if isinstance(item, dict) and item.get("name"):
                return str(item["name"])
    return None


def _active_flag(field: dict[str, Any]) -> int | None:
    raw = field.get("is_active")
    if isinstance(raw, bool):
        return 1 if raw else 0
    if raw is not None:
        return 1 if _as_int(raw, 0) else 0
    status = str(field.get("status") or "").strip().upper()
    if status:
        return 1 if status == "ACTIVE" else 0
    return None


def _hhmm(value: Any, default: str) -> str:
    if not value:
        return default
    text = str(value).strip()
    return text[:5] if len(text) >= 5 else text


def upsert_fields(
    conn: sqlite3.Connection,
    fields: Iterable[dict[str, Any]],
    *,
    ts: str,
    tenant_id: int,
) -> dict[str, int]:
    """Simpan hasil ``field-list`` ke tabel ``fields`` (upsert, satu transaksi)."""

    existing = {
        row[0]
        for row in conn.execute(
            "SELECT field_id FROM fields WHERE tenant_id = ?", (tenant_id,)
        )
    }
    created = 0
    updated = 0
    with conn:
        for field in fields:
            field_id = _as_opt_int(field.get("id"))
            if field_id is None:
                continue
            name = str(field.get("name") or f"Lapangan {field_id}")
            duration = _as_int(field.get("duration_per_session"), 60) or 60
            # AYO menyimpan jenis lapangan/alas di ``desc_points`` (bukan field
            # top-level). Utamakan field top-level bila ada (mis. input uji).
            field_type = field.get("field_type") or _desc_point(field, "Jenis lapangan")
            field_mat_type = field.get("field_mat_type") or _desc_point(
                field, "Jenis Alas"
            )
            sport_ids_json = _sport_ids_json(field)
            if field_id not in existing:
                conn.execute(
                    _INSERT_SQL,
                    (
                        tenant_id,
                        field_id,
                        name,
                        _sport_name(field),
                        duration,
                        _hhmm(field.get("start_time"), DEFAULT_OPEN),
                        _hhmm(field.get("end_time"), DEFAULT_CLOSE),
                        ts,
                        field.get("description"),
                        _as_opt_int(field.get("base_price")),
                        _as_opt_int(field.get("strike_price")),
                        _active_flag(field),
                        field_type,
                        field_mat_type,
                        sport_ids_json,
                        _first_image_id(field),
                        ts,
                    ),
                )
                created += 1
            else:
                conn.execute(
                    _UPDATE_SQL,
                    (
                        name,
                        _sport_name(field),
                        duration,
                        field.get("description"),
                        _as_opt_int(field.get("base_price")),
                        _as_opt_int(field.get("strike_price")),
                        _active_flag(field),
                        field_type,
                        field_mat_type,
                        sport_ids_json,
                        _first_image_id(field),
                        ts,
                        ts,
                        tenant_id,
                        field_id,
                    ),
                )
                updated += 1
    return {"created": created, "updated": updated, "total": created + updated}


def _upsert_locked(
    conn: sqlite3.Connection,
    fields: Iterable[dict[str, Any]],
    *,
    ts: str,
    tenant_id: int,
    lock: threading.Lock | None,
) -> dict[str, int]:
    if lock is None:
        return upsert_fields(conn, fields, ts=ts, tenant_id=tenant_id)
    with lock:
        return upsert_fields(conn, fields, ts=ts, tenant_id=tenant_id)


def sync_fields(
    conn: sqlite3.Connection,
    client: AvmClient,
    venue_id: int,
    *,
    ts: str,
    tenant_id: int,
    lock: threading.Lock | None = None,
) -> dict[str, int]:
    """Ambil ``field-list`` dari AVM lalu sinkronkan ke tabel lokal."""

    fields = client.fetch_field_list(venue_id)
    summary = _upsert_locked(
        conn, fields, ts=ts, tenant_id=tenant_id, lock=lock
    )
    logger.info(
        "fields sync venue=%s created=%s updated=%s",
        venue_id,
        summary["created"],
        summary["updated"],
    )
    return summary


def save_and_sync(
    conn: sqlite3.Connection,
    client: AvmClient,
    field: dict[str, Any],
    *,
    image: tuple[str, bytes, str] | None,
    venue_id: int,
    ts: str,
    tenant_id: int,
    is_create: bool,
    lock: threading.Lock | None = None,
) -> tuple[dict[str, Any], dict[str, int] | None, int | None]:
    """Simpan lapangan ke AVM lalu segarkan tabel lokal.

    Mengembalikan ``(respons_ayo, ringkasan_sync|None, field_id_baru|None)``.
    Bila penyegaran lokal gagal (mis. token habis setelah tulis sukses),
    penulisan tetap dianggap berhasil; ``ringkasan_sync`` bernilai ``None``.
    """

    # Untuk create, catat dulu ID yang sudah ada di AYO agar bisa menebak ID
    # lapangan baru setelah simpan (respons AVM tidak mengembalikan ID).
    before: set[int] | None = None
    if is_create:
        try:
            before = {
                int(item["id"])
                for item in client.fetch_field_list(venue_id)
                if item.get("id") is not None
            }
        except (AyoError, KeyError, TypeError, ValueError):
            before = None

    body = client.save_field(field, image=image)

    summary: dict[str, int] | None = None
    new_id: int | None = None
    try:
        remote = client.fetch_field_list(venue_id)
        summary = _upsert_locked(
            conn, remote, ts=ts, tenant_id=tenant_id, lock=lock
        )
        if before is not None:
            after = {
                int(item["id"])
                for item in remote
                if item.get("id") is not None
            }
            added = after - before
            if len(added) == 1:
                new_id = next(iter(added))
    except (AyoError, sqlite3.Error):
        # Tulis sudah sukses; kegagalan menyegarkan lokal tidak membatalkannya.
        logger.warning("fields refresh gagal setelah simpan (venue=%s)", venue_id)
        summary = None
    return body, summary, new_id