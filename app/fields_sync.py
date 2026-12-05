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
from typing import Any, Iterable, Mapping

from .ayo_avm import AvmClient, AvmError
from .ayo_client import AyoError

logger = logging.getLogger("ayo.fields_sync")

DEFAULT_OPEN = "00:00"
DEFAULT_CLOSE = "23:59"

_INSERT_SQL = """
INSERT INTO fields
    (tenant_id, field_id, name, sport, session_duration, open_time, close_time,
     updated_at, description, base_price, strike_price, specific_prices,
     holiday_prices, special_notes, is_active, is_duplicate, is_web, field_type,
     field_mat_type, sport_ids, image_id, images, image_ids, managed_at)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
"""

_UPDATE_SQL = """
UPDATE fields SET
    name = ?,
    sport = COALESCE(?, sport),
    session_duration = ?,
    description = COALESCE(?, description),
    base_price = COALESCE(?, base_price),
    strike_price = COALESCE(?, strike_price),
    specific_prices = COALESCE(?, specific_prices),
    holiday_prices = COALESCE(?, holiday_prices),
    special_notes = COALESCE(?, special_notes),
    is_active = COALESCE(?, is_active),
    is_duplicate = COALESCE(?, is_duplicate),
    is_web = COALESCE(?, is_web),
    field_type = COALESCE(?, field_type),
    field_mat_type = COALESCE(?, field_mat_type),
    sport_ids = COALESCE(?, sport_ids),
    image_id = COALESCE(?, image_id),
    images = COALESCE(?, images),
    image_ids = COALESCE(?, image_ids),
    deleted_at = NULL,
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


def _as_opt_flag(value: Any) -> int | None:
    """Normalisasi boolean AVM (``true``/``1``/``"true"``) ke 0/1."""
    if isinstance(value, bool):
        return 1 if value else 0
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return 1
    if text in ("0", "false", "no", "off"):
        return 0
    return None


def _json_text(value: Any) -> str | None:
    """Simpan list/dict sebagai JSON ringkas; string JSON dinormalisasi."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except ValueError:
            return None
        value = parsed
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return None


_SPECIFIC_DAYS = (
    "Senin",
    "Selasa",
    "Rabu",
    "Kamis",
    "Jum'at",
    "Sabtu",
    "Minggu",
)


def normalize_specific_prices(value: Any) -> list[dict[str, Any]]:
    """Ubah bentuk baca AVM (``day_slot``) menjadi bentuk tulis Dashboard.

    Detail AVM mengembalikan ``day_slot`` sebagai string JSON, bukan
    ``special_price_slots``. Bentuk tulis yang dipakai ``venue-field`` adalah
    ``days[]``/``special_price_slots[]``. Fungsi ini menormalkan agar cache
    lokal selalu berisi bentuk tulis.
    """

    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if not isinstance(value, list):
        return []
    result: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        copy = dict(item)
        day_slot = copy.pop("day_slot", None)
        copy.pop("day_slot_before", None)
        if day_slot is None:
            # Sudah bentuk tulis; biarkan apa adanya.
            result.append(copy)
            continue
        slots = None
        if isinstance(day_slot, str):
            try:
                slots = json.loads(day_slot)
            except ValueError:
                slots = None
        if isinstance(slots, list):
            copy["special_price_slots"] = slots
        copy.setdefault(
            "days",
            [
                {"day": day, "session_type": "unavailable", "time_slots": []}
                for day in _SPECIFIC_DAYS
            ],
        )
        result.append(copy)
    return result


def _image_ids(field: dict[str, Any]) -> list[int]:
    """ID gambar berurutan; utamakan ``image_ids``, lalu ``images[].priority``."""

    raw = field.get("image_ids")
    if isinstance(raw, list):
        ids = [_as_opt_int(value) for value in raw]
        return [value for value in ids if value is not None]
    images = field.get("images")
    if not isinstance(images, list):
        return []
    indexed: list[tuple[int, int]] = []
    for index, item in enumerate(images):
        if isinstance(item, dict):
            image_id = _as_opt_int(item.get("id"))
            priority = _as_opt_int(item.get("priority"))
        else:
            image_id = _as_opt_int(item)
            priority = None
        if image_id is None:
            continue
        indexed.append((priority if priority is not None else index, image_id))
    indexed.sort(key=lambda pair: pair[0])
    return [image_id for _, image_id in indexed]


def _first_image_id(field: dict[str, Any]) -> int | None:
    ids = _image_ids(field)
    return ids[0] if ids else None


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
            raw_specific = field.get("specific_prices")
            specific_prices_json = (
                _json_text(normalize_specific_prices(raw_specific))
                if raw_specific is not None
                else None
            )
            holiday_prices_json = _json_text(field.get("holiday_prices"))
            image_ids = _image_ids(field)
            images_json = _json_text(field.get("images"))
            image_ids_json = (
                _json_text(image_ids)
                if "images" in field or "image_ids" in field
                else None
            )
            special_notes = field.get("special_notes")
            if special_notes is not None:
                special_notes = str(special_notes)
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
                        specific_prices_json,
                        holiday_prices_json,
                        special_notes,
                        _active_flag(field),
                        _as_opt_int(field.get("is_duplicate")),
                        _as_opt_flag(field.get("is_web")),
                        field_type,
                        field_mat_type,
                        sport_ids_json,
                        _first_image_id(field),
                        images_json,
                        image_ids_json,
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
                        specific_prices_json,
                        holiday_prices_json,
                        special_notes,
                        _active_flag(field),
                        _as_opt_int(field.get("is_duplicate")),
                        _as_opt_flag(field.get("is_web")),
                        field_type,
                        field_mat_type,
                        sport_ids_json,
                        _first_image_id(field),
                        images_json,
                        image_ids_json,
                        ts,
                        ts,
                        tenant_id,
                        field_id,
                    ),
                )
                updated += 1
    return {"created": created, "updated": updated, "total": created + updated}


def remember_field_extras(
    conn: sqlite3.Connection,
    field_id: int,
    extras: Mapping[str, Any],
    *,
    tenant_id: int,
    ts: str,
    lock: threading.Lock | None = None,
) -> int:
    """Simpan nilai yang tidak selalu dikembalikan ``field-list``.

    ``field-list`` tidak memuat ``specific_prices``/``holiday_prices``, sehingga
    nilai yang dikirim dashboard harus diingat lokal agar update berikutnya tidak
    mengosongkannya. Hanya kunci yang ada di ``extras`` yang diubah.
    """

    values: list[tuple[str, Any]] = []
    if "specific_prices" in extras:
        values.append(("specific_prices", _json_text(extras["specific_prices"])))
    if "holiday_prices" in extras:
        values.append(("holiday_prices", _json_text(extras["holiday_prices"])))
    if "special_notes" in extras:
        notes = extras["special_notes"]
        values.append(("special_notes", None if notes is None else str(notes)))
    if "is_duplicate" in extras:
        values.append(("is_duplicate", _as_opt_int(extras["is_duplicate"])))
    if "is_web" in extras:
        values.append(("is_web", _as_opt_flag(extras["is_web"])))
    if "images" in extras:
        values.append(("images", _json_text(extras["images"])))
    if "image_ids" in extras:
        values.append(("image_ids", _json_text(extras["image_ids"])))

    # Nilai None tidak menimpa data lama; gunakan [] / "" untuk mengosongkan.
    values = [(column, value) for column, value in values if value is not None]
    if not values:
        return 0

    assignments = ", ".join(f"{column} = ?" for column, _ in values)
    params: list[Any] = [value for _, value in values]
    params.extend([ts, tenant_id, field_id])
    sql = (
        f"UPDATE fields SET {assignments}, updated_at = ? "
        "WHERE tenant_id = ? AND field_id = ?"
    )
    if lock is None:
        with conn:
            return conn.execute(sql, params).rowcount
    with lock:
        with conn:
            return conn.execute(sql, params).rowcount


def mark_missing_fields_deleted(
    conn: sqlite3.Connection,
    seen_ids: Iterable[Any],
    *,
    tenant_id: int,
    ts: str,
    lock: threading.Lock | None = None,
) -> int:
    """Tandai lapangan lokal yang tidak ada lagi di ``field-list`` AVM.

    Daftar kosong dianggap mencurigakan (bisa respons rusak/venue kosong);
    lapangan lokal **tidak** ditandai agar data tidak hilang massal.
    """

    seen = {value for value in (_as_opt_int(item) for item in seen_ids) if value is not None}
    if not seen:
        logger.warning("field-list kosong; lapangan lokal tidak ditandai hilang")
        return 0
    placeholders = ",".join("?" for _ in seen)
    sql = (
        "UPDATE fields SET deleted_at = ?, is_active = 0, updated_at = ? "
        "WHERE tenant_id = ? AND deleted_at IS NULL "
        f"AND field_id NOT IN ({placeholders})"
    )
    params: list[Any] = [ts, ts, tenant_id, *seen]
    if lock is None:
        with conn:
            return conn.execute(sql, params).rowcount
    with lock:
        with conn:
            return conn.execute(sql, params).rowcount


def mark_field_deleted(
    conn: sqlite3.Connection,
    field_id: int,
    *,
    tenant_id: int,
    ts: str,
    lock: threading.Lock | None = None,
) -> int:
    """Tandai lapangan terhapus lokal setelah AVM mengonfirmasi hapus."""

    sql = (
        "UPDATE fields SET deleted_at = ?, is_active = 0, updated_at = ? "
        "WHERE tenant_id = ? AND field_id = ?"
    )
    params = (ts, ts, tenant_id, field_id)
    if lock is None:
        with conn:
            return conn.execute(sql, params).rowcount
    with lock:
        with conn:
            return conn.execute(sql, params).rowcount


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


def sync_field_detail(
    conn: sqlite3.Connection,
    client: AvmClient,
    venue_id: int,
    field_id: int,
    *,
    ts: str,
    tenant_id: int,
    lock: threading.Lock | None = None,
) -> dict[str, int]:
    """Ambil detail satu lapangan (termasuk ``specific_prices``) dan simpan."""

    detail = client.fetch_field_detail(venue_id, field_id)
    if _as_opt_int(detail.get("id")) != field_id:
        raise AvmError("field_id_mismatch")
    return _upsert_locked(conn, [detail], ts=ts, tenant_id=tenant_id, lock=lock)


def sync_fields(
    conn: sqlite3.Connection,
    client: AvmClient,
    venue_id: int,
    *,
    ts: str,
    tenant_id: int,
    lock: threading.Lock | None = None,
    with_detail: bool = False,
) -> dict[str, int]:
    """Ambil ``field-list`` dari AVM lalu sinkronkan ke tabel lokal.

    ``with_detail=True`` juga mengambil detail tiap lapangan agar
    ``specific_prices`` (yang tidak ada di ``field-list``) ikut tersimpan.
    Kegagalan detail tidak membatalkan hasil daftar; jumlahnya dilaporkan.
    """

    fields = client.fetch_field_list(venue_id)
    summary = _upsert_locked(
        conn, fields, ts=ts, tenant_id=tenant_id, lock=lock
    )
    if with_detail:
        detail_ok = 0
        detail_failed = 0
        for item in fields:
            field_id = _as_opt_int(item.get("id"))
            if field_id is None:
                continue
            try:
                sync_field_detail(
                    conn,
                    client,
                    venue_id,
                    field_id,
                    ts=ts,
                    tenant_id=tenant_id,
                    lock=lock,
                )
                detail_ok += 1
            except (AyoError, KeyError, TypeError, ValueError):
                detail_failed += 1
                logger.warning("fields detail gagal field_id=%s", field_id)
        summary["detail_ok"] = detail_ok
        summary["detail_failed"] = detail_failed
    summary["deleted"] = mark_missing_fields_deleted(
        conn,
        (item.get("id") for item in fields),
        tenant_id=tenant_id,
        ts=ts,
        lock=lock,
    )
    logger.info(
        "fields sync venue=%s created=%s updated=%s deleted=%s "
        "detail_ok=%s detail_failed=%s",
        venue_id,
        summary["created"],
        summary["updated"],
        summary["deleted"],
        summary.get("detail_ok"),
        summary.get("detail_failed"),
    )
    return summary


def save_and_sync(
    conn: sqlite3.Connection,
    client: AvmClient,
    field: dict[str, Any],
    *,
    image: tuple[str, bytes, str] | None = None,
    images: list[tuple[str, bytes, str]] | None = None,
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

    uploads = list(images or [])
    if image is not None:
        uploads.insert(0, image)
    body = client.save_field(field, images=uploads)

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