"""API baca (SPECS §7). FastAPI, tanpa dokumentasi otomatis, tanpa CORS.

Seluruh endpoint selain ``/health`` memerlukan header ``X-API-Key``.
Perbandingan kunci memakai ``hmac.compare_digest`` (waktu konstan).
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date as date_cls
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from anyio import to_thread as anyio_to_thread
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, clock, db
from .availability import AvailabilityService, minutes_to_hhmm, parse_hhmm
from .ayo_avm import (
    AvmAccessError,
    AvmAuthError,
    AvmClient,
    AvmError,
    AvmPayloadError,
)
from .ayo_client import AuthError, AyoClient, AyoError, FetchError, TokenFile
from .ayo_openapi import OpenApiClient
from .ayo_payment import MULTIPLE_LINK_TYPE, PaymentLinkClient, SINGLE_LINK_TYPE
from .ayo_customer import CustomerClient
from .config import AVM_VENUE_IDS, Config, USER_IDS
from .crm import register_crm_routes
from .field_payload import build_field_payload
from .fields_sync import (
    mark_field_deleted,
    normalize_specific_prices,
    remember_field_extras,
    save_and_sync,
    sync_field_detail,
    sync_fields,
)
from .operation_times import (
    get_operation_times as read_operation_times_cache,
    upsert_operation_times,
)
from .customer_signature import make_signer
from .customer_sync import customer_scheduler_loop
from .rate_limit import RateLimiter
from .sync import MAX_CONCURRENT_FETCHES, FetchCoordinator, scheduler_loop
from .webhook import install_access_log_redaction, register_webhook_routes

logger = logging.getLogger("ayo.api")

STALE_AFTER_SECONDS = 900  # 15 menit (SPECS §7.1)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def _parse_date(value: str, field: str) -> date_cls:
    try:
        return date_cls.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": f"Parameter '{field}' harus berformat YYYY-MM-DD.",
            },
        ) from None


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


_IMAGE_PART = re.compile(r"^images\[(\d*)\]$")
_MAX_FIELD_IMAGES = 10


async def _read_field_payload(
    request: Request,
) -> tuple[dict[str, Any], list[tuple[str, bytes, str]]]:
    """Baca input JSON atau multipart/form-data beserta file gambar (bila ada)."""

    content_type = (request.headers.get("content-type") or "").lower()
    if content_type.startswith("application/json"):
        try:
            data = await request.json()
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Body JSON tidak valid."},
            ) from None
        if not isinstance(data, dict):
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Body harus objek JSON."},
            )
        return data, []

    try:
        form = await request.form()
    except Exception:  # noqa: BLE001 - body rusak/tidak didukung
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_parameter", "message": "Body form tidak valid."},
        ) from None

    data: dict[str, Any] = {}
    uploads: list[tuple[int, tuple[str, bytes, str]]] = []
    for key, value in form.multi_items():
        if isinstance(value, UploadFile):
            order: int | None = None
            if key in ("image", "file"):
                order = 0
            elif key == "images":
                order = len(uploads)
            else:
                match = _IMAGE_PART.match(key)
                if match:
                    order = int(match.group(1)) if match.group(1) else len(uploads)
            if order is None:
                continue
            content = await value.read()
            uploads.append(
                (
                    order,
                    (
                        value.filename or "upload",
                        content,
                        value.content_type or "application/octet-stream",
                    ),
                )
            )
            continue
        if key in data:
            existing = data[key]
            data[key] = existing + [value] if isinstance(existing, list) else [existing, value]
        else:
            data[key] = value
    if len(uploads) > _MAX_FIELD_IMAGES:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "too_many_images",
                "message": f"Maksimal {_MAX_FIELD_IMAGES} gambar per lapangan.",
            },
        )
    uploads.sort(key=lambda item: item[0])
    return data, [upload for _, upload in uploads]


def _json_column(value: Any) -> Any:
    """Parse kolom JSON lokal; nilai kosong/rusak menjadi ``None``."""
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def _row_to_base(row: Any) -> dict[str, Any]:
    """Nilai dasar untuk update parsial dari baris lokal."""
    sport_ids: Any = None
    if row["sport_ids"]:
        try:
            sport_ids = json.loads(row["sport_ids"])
        except (TypeError, ValueError):
            sport_ids = None
    return {
        "name": row["name"],
        "description": row["description"],
        "sport_ids": sport_ids,
        "field_type": row["field_type"],
        "field_mat_type": row["field_mat_type"],
        "duration_per_session": row["session_duration"],
        "base_price": row["base_price"],
        "strike_price": row["strike_price"],
        "specific_prices": normalize_specific_prices(
            _json_column(row["specific_prices"])
        ),
        "holiday_prices": _json_column(row["holiday_prices"]),
        "special_notes": row["special_notes"],
        "is_duplicate": row["is_duplicate"],
        "is_web": row["is_web"],
        "is_active": row["is_active"],
        "image_id": row["image_id"],
        "images": _json_column(row["images"]),
        "image_ids": _json_column(row["image_ids"]),
    }


def _field_extras(
    data: dict[str, Any], field: dict[str, Any], *, is_create: bool
) -> dict[str, Any]:
    """Nilai yang perlu diingat lokal karena tidak selalu ada di ``field-list``."""
    extras: dict[str, Any] = {}
    if is_create or "specific_prices" in data:
        extras["specific_prices"] = field.get("specific_prices")
    if is_create or "special_notes" in data:
        extras["special_notes"] = field.get("special_notes")
    if is_create or "is_duplicate" in data:
        extras["is_duplicate"] = field.get("is_duplicate")
    if is_create or "is_web" in data:
        extras["is_web"] = field.get("is_web")
    if is_create or "image_ids" in data or "image_id" in data:
        extras["image_ids"] = field.get("image_ids")
    # Stub holiday_prices untuk update bukan data sebenarnya; hanya simpan bila
    # dashboard benar-benar mengirim daftar.
    if "holiday_prices" in data and field.get("holiday_prices"):
        extras["holiday_prices"] = field["holiday_prices"]
    return extras


def _image_full_url(path: Any, base: str) -> str | None:
    """Lengkapi path gambar AYO menjadi URL penuh.

    ``assets/...`` adalah aset bawaan aplikasi AYO (bukan file server), jadi
    tidak diberi URL. Path absolut (``http(s)://``) dibiarkan apa adanya.
    """
    if not base or not isinstance(path, str) or not path.strip():
        return None
    value = path.strip()
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("assets/"):
        return None
    return f"{base.rstrip('/')}/{value.lstrip('/')}"


def _apply_image_urls(
    images: Any, image_id: Any, base: str
) -> tuple[Any, str | None]:
    """Tambahkan ``url`` ke tiap gambar; kembalikan URL gambar utama."""
    if not isinstance(images, list):
        return images, None
    enriched: list[Any] = []
    for item in images:
        if not isinstance(item, dict):
            enriched.append(item)
            continue
        copy = dict(item)
        url = _image_full_url(
            item.get("image") or item.get("url") or item.get("path"), base
        )
        if url:
            copy["url"] = url
        enriched.append(copy)
    primary: str | None = None
    for item in enriched:
        if isinstance(item, dict) and item.get("url") and item.get("id") == image_id:
            primary = item["url"]
            break
    if primary is None:
        for item in enriched:
            if isinstance(item, dict) and item.get("url"):
                primary = item["url"]
                break
    return enriched, primary


def _field_detail_item(row: Any, image_base_url: str = "") -> dict[str, Any]:
    """Bentuk satu lapangan untuk ``GET /fields?detail=true`` dan detail."""
    images, image_url = _apply_image_urls(
        _json_column(row["images"]), row["image_id"], image_base_url
    )
    return {
        "field_id": row["field_id"],
        "name": row["name"],
        "sport": row["sport"],
        "session_duration": row["session_duration"],
        "open_time": row["open_time"],
        "close_time": row["close_time"],
        "description": row["description"],
        "base_price": row["base_price"],
        "strike_price": row["strike_price"],
        "specific_prices": normalize_specific_prices(
            _json_column(row["specific_prices"])
        ),
        "holiday_prices": _json_column(row["holiday_prices"]),
        "special_notes": row["special_notes"],
        "is_active": row["is_active"],
        "is_duplicate": row["is_duplicate"],
        "is_web": row["is_web"],
        "field_type": row["field_type"],
        "field_mat_type": row["field_mat_type"],
        "sport_ids": _json_column(row["sport_ids"]),
        "image_id": row["image_id"],
        "image_url": image_url,
        "images": images,
        "image_ids": _json_column(row["image_ids"]),
        "managed_at": row["managed_at"],
    }


def _save_field_blocking(
    cfg: Config,
    provider: Any,
    lock: threading.Lock,
    field: dict[str, Any],
    images: list[tuple[str, bytes, str]] | None,
    is_create: bool,
    extras: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, int] | None, int | None]:
    conn = provider.conn()
    client = AvmClient(
        base_url=cfg.avm_base_url,
        token_provider=TokenFile(cfg.avm_token_file).read,
        timeout=cfg.avm_write_timeout,
        user_id=cfg.user_id,
    )
    ts = clock.utc_iso()
    try:
        body, summary, new_id = save_and_sync(
            conn,
            client,
            field,
            images=images,
            venue_id=cfg.avm_venue_id,
            ts=ts,
            tenant_id=cfg.tenant_id,
            is_create=is_create,
            lock=lock,
        )
        target_id = new_id if is_create else field.get("field_id")
        if extras and target_id is not None:
            remember_field_extras(
                conn,
                int(target_id),
                extras,
                tenant_id=cfg.tenant_id,
                ts=ts,
                lock=lock,
            )
        return body, summary, new_id
    finally:
        client.close()


def _fetch_field_detail_blocking(
    cfg: Config,
    provider: Any,
    lock: threading.Lock,
    field_id: int,
) -> dict[str, int]:
    conn = provider.conn()
    client = AvmClient(
        base_url=cfg.avm_base_url,
        token_provider=TokenFile(cfg.avm_token_file).read,
        timeout=cfg.http_timeout,
        user_id=cfg.user_id,
    )
    try:
        return sync_field_detail(
            conn,
            client,
            cfg.avm_venue_id,
            field_id,
            ts=clock.utc_iso(),
            tenant_id=cfg.tenant_id,
            lock=lock,
        )
    finally:
        client.close()


def _fetch_operation_times_blocking(cfg: Config) -> dict[str, Any]:
    client = AvmClient(
        base_url=cfg.avm_base_url,
        token_provider=TokenFile(cfg.avm_token_file).read,
        timeout=cfg.http_timeout,
        user_id=cfg.user_id,
    )
    try:
        return client.fetch_operation_times(cfg.avm_venue_id)
    finally:
        client.close()


def _sync_operation_times_blocking(
    cfg: Config, provider: Any, lock: threading.Lock
) -> dict[str, Any]:
    """Ambil jadwal dari AVM lalu simpan ke cache lokal."""

    data = _fetch_operation_times_blocking(cfg)
    regular = data.get("regular") or []
    specific = data.get("specific") or []
    upsert_operation_times(
        provider.conn(),
        cfg.avm_venue_id,
        regular,
        specific,
        ts=clock.utc_iso(),
        tenant_id=cfg.tenant_id,
        lock=lock,
    )
    return {"regular": regular, "specific": specific}


def _save_operation_times_blocking(
    cfg: Config, payload: dict[str, Any]
) -> dict[str, Any]:
    client = AvmClient(
        base_url=cfg.avm_base_url,
        token_provider=TokenFile(cfg.avm_token_file).read,
        timeout=cfg.avm_write_timeout,
        user_id=cfg.user_id,
    )
    try:
        return client.save_operation_times(cfg.avm_venue_id, payload)
    finally:
        client.close()


async def _operation_times_refresh_loop(
    cfg: Config,
    provider: Any,
    lock: threading.Lock,
    stop_event: asyncio.Event,
    *,
    sem: asyncio.Semaphore,
    poll: int,
) -> None:
    """Segarkan cache jadwal operasional venue secara berkala.

    Satu request AYO per selang (``AYO_OPERATION_TIMES_POLL``), bukan per
    request API. Jalur ketersediaan cukup membaca cache di SQLite.
    """
    while not stop_event.is_set():
        try:
            async with sem:
                await db.run_blocking(
                    _sync_operation_times_blocking, cfg, provider, lock
                )
        except Exception as exc:  # noqa: BLE001 - loop tidak boleh mati
            logger.warning(
                "operation_times refresh gagal error=%s", type(exc).__name__
            )
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=max(60, poll))
            return
        except asyncio.TimeoutError:
            continue


_OPERATION_DAYS = (
    "Senin",
    "Selasa",
    "Rabu",
    "Kamis",
    "Jum'at",
    "Sabtu",
    "Minggu",
)
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _invalid_parameter(message: str) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "invalid_parameter", "message": message},
    )


def _validate_operation_times(
    payload: dict[str, Any]
) -> tuple[str, list[dict[str, Any]], list[int]]:
    """Validasi payload jadwal operasional venue (regular/specific)."""

    schedule_type = str(payload.get("type") or "regular").strip().lower()
    if schedule_type not in ("regular", "specific"):
        raise _invalid_parameter("Parameter 'type' harus 'regular' atau 'specific'.")

    raw_times = payload.get("operation_times")
    if not isinstance(raw_times, list) or not raw_times:
        raise _invalid_parameter("Parameter 'operation_times' wajib berupa array.")

    cleaned: list[dict[str, Any]] = []
    seen_days: set[str] = set()
    for item in raw_times:
        if not isinstance(item, dict):
            raise _invalid_parameter("Setiap operation_times harus objek.")
        day = str(item.get("day") or "").strip()
        if schedule_type == "regular" and day not in _OPERATION_DAYS:
            raise _invalid_parameter(f"Nama hari tidak dikenal: '{day}'.")
        if day in seen_days:
            raise _invalid_parameter(f"Hari '{day}' duplikat.")
        seen_days.add(day)
        is_open = item.get("is_open")
        if not isinstance(is_open, bool):
            raise _invalid_parameter(f"'is_open' hari {day} harus boolean.")
        raw_hours = item.get("hours") or []
        if not isinstance(raw_hours, list):
            raise _invalid_parameter(f"'hours' hari {day} harus array.")
        if is_open and not raw_hours:
            raise _invalid_parameter(f"Hari {day} terbuka tetapi tanpa jam.")
        hours: list[dict[str, Any]] = []
        for hour in raw_hours:
            if not isinstance(hour, dict):
                raise _invalid_parameter(f"Jam hari {day} harus objek.")
            open_time = str(hour.get("open") or "").strip()
            close_time = str(hour.get("close") or "").strip()
            if not _HHMM.match(open_time) or not _HHMM.match(close_time):
                raise _invalid_parameter(
                    f"Jam hari {day} harus format HH:MM (24 jam)."
                )
            if close_time <= open_time:
                raise _invalid_parameter(
                    f"Jam tutup hari {day} harus setelah jam buka."
                )
            entry: dict[str, Any] = {"open": open_time, "close": close_time}
            hour_id = hour.get("id")
            if hour_id not in (None, "", 0, "0"):
                number = _as_int(hour_id, None)
                if number is None:
                    raise _invalid_parameter(f"ID jam hari {day} tidak valid.")
                entry["id"] = number
            hours.append(entry)
        cleaned.append({"day": day, "is_open": is_open, "hours": hours})

    if schedule_type == "regular" and seen_days != set(_OPERATION_DAYS):
        missing = sorted(set(_OPERATION_DAYS) - seen_days)
        raise _invalid_parameter(
            "Jadwal regular harus memuat 7 hari; kurang: " + ", ".join(missing)
        )

    raw_deleted = payload.get("deleted_ids") or []
    if not isinstance(raw_deleted, list):
        raise _invalid_parameter("'deleted_ids' harus array.")
    deleted_ids: list[int] = []
    for value in raw_deleted:
        number = _as_int(value, None)
        if number is None:
            raise _invalid_parameter("'deleted_ids' harus berisi angka.")
        deleted_ids.append(number)
    return schedule_type, cleaned, deleted_ids


def _as_int(value: Any, default: int | None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _avm_error_detail(exc: Exception) -> str:
    """Detail error AVM yang aman untuk log (tanpa URL/token)."""

    safe = getattr(exc, "safe_message", "")
    return safe or str(exc) or type(exc).__name__


def _avm_http_error(exc: Exception) -> HTTPException:
    """Petakan error AVM ke respons API (kode snake_case, pesan Indonesia)."""
    if isinstance(exc, AvmAuthError):
        return HTTPException(
            status_code=502,
            detail={
                "code": "ayo_auth_failed",
                "message": "Token AYO ditolak atau kedaluwarsa.",
            },
        )
    if isinstance(exc, AvmAccessError):
        return HTTPException(
            status_code=403,
            detail={
                "code": "ayo_no_access",
                "message": "Akun AYO tidak punya akses ke venue ini.",
            },
        )
    if isinstance(exc, AvmPayloadError):
        message = exc.safe_message or "Permintaan ditolak AYO."
        lowered = message.lower()
        if "jadwal aktif" in lowered or "tidak dapat menghapus" in lowered:
            return HTTPException(
                status_code=409,
                detail={
                    "code": "field_has_active_schedule",
                    "message": message,
                },
            )
        return HTTPException(
            status_code=422,
            detail={"code": "ayo_rejected", "message": message},
        )
    if isinstance(exc, AvmError):
        return HTTPException(
            status_code=502,
            detail={
                "code": "ayo_unavailable",
                "message": "Gagal menghubungi AYO.",
            },
        )
    return HTTPException(
        status_code=503,
        detail={"code": "ayo_token_missing", "message": "Token AYO belum tersedia."},
    )


# --------------------------------------------------------------------------
# Penulisan booking lewat AYO Open API (create/cancel/replace)
# --------------------------------------------------------------------------

# Kunci rahasia yang tidak boleh tersimpan di kolom ``raw`` (respons AYO
# kadang memantulkan ``token``).
_SECRET_BODY_KEYS = frozenset({"token", "signature"})


def _without_secrets(value: Any) -> Any:
    """Buang ``token``/``signature`` dari respons sebelum disimpan (rekursif)."""
    if isinstance(value, dict):
        return {
            key: _without_secrets(child)
            for key, child in value.items()
            if key not in _SECRET_BODY_KEYS
        }
    if isinstance(value, list):
        return [_without_secrets(item) for item in value]
    return value


async def _read_json_object(request: Request) -> dict[str, Any]:
    """Baca body JSON sebagai objek; 422 bila bukan JSON/objek."""
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_parameter", "message": "Body JSON tidak valid."},
        ) from None
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_parameter", "message": "Body harus objek JSON."},
        )
    return data


def _require_booking_write(cfg: Config, payload: dict[str, Any]) -> None:
    """Pengaman berlapis untuk endpoint tulis booking."""
    if not cfg.write_enabled:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "write_disabled",
                "message": "Tulis booking dimatikan (AYO_WRITE_ENABLED=false).",
            },
        )
    if payload.get("confirm") is not True:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "confirm_required",
                "message": 'Sertakan "confirm": true untuk menulis booking.',
            },
        )
    if cfg.env == "production" and payload.get("confirm_production") is not True:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "confirm_production_required",
                "message": 'Mode production: sertakan "confirm_production": true.',
            },
        )
    if not cfg.api_token or not cfg.private_key:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ayo_not_configured",
                "message": "Kredensial Open API belum dikonfigurasi.",
            },
        )


def _booking_hhmm(value: Any) -> str | None:
    """Normalisasi ``"HH:MM"``/``"HH:MM:SS"`` menjadi ``"HH:MM"`` (None bila salah)."""
    minutes = parse_hhmm(value if isinstance(value, str) else None)
    return None if minutes is None else minutes_to_hhmm(minutes)


def _brief_value(value: Any, limit: int = 32) -> str:
    """Ringkas nilai yang ditolak untuk pesan error (tanpa rahasia, tanpa baris baru).

    Dipakai hanya untuk parameter waktu: membantu pemanggil melihat bentuk nilai
    yang dikirim (mis. ``'11.00'`` atau ``None``) tanpa mencatat isi permintaan.
    """
    if value is None:
        return "None"
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    if len(text) > limit:
        text = text[:limit] + "..."
    return text


def _validate_booking_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validasi body create/replace; kembalikan nilai yang sudah dinormalisasi."""
    field_id = payload.get("field_id")
    if not isinstance(field_id, int) or isinstance(field_id, bool):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": "Parameter 'field_id' harus bilangan bulat.",
            },
        )
    raw_date = payload.get("date")
    if not isinstance(raw_date, str) or not raw_date.strip():
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_parameter", "message": "Parameter 'date' wajib diisi."},
        )
    day = _parse_date(raw_date.strip(), "date")
    start = _booking_hhmm(payload.get("start_time"))
    if start is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": (
                    "Parameter 'start_time' harus berformat HH:MM. "
                    f"Diterima: '{_brief_value(payload.get('start_time'))}'."
                ),
            },
        )
    end = _booking_hhmm(payload.get("end_time"))
    if end is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": (
                    "Parameter 'end_time' harus berformat HH:MM. "
                    f"Diterima: '{_brief_value(payload.get('end_time'))}'."
                ),
            },
        )
    if parse_hhmm(end) <= parse_hhmm(start):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": "Parameter 'end_time' harus lebih besar dari 'start_time'.",
            },
        )
    total_price = payload.get("total_price")
    if (
        not isinstance(total_price, int)
        or isinstance(total_price, bool)
        or total_price < 0
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": "Parameter 'total_price' harus bilangan bulat >= 0.",
            },
        )
    user = payload.get("user")
    if not isinstance(user, dict) or not str(user.get("name") or "").strip():
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_parameter",
                "message": "Parameter 'user.name' wajib diisi.",
            },
        )
    clean_user: dict[str, str] = {"name": str(user.get("name")).strip()}
    for key in ("email", "phone"):
        value = user.get(key)
        if value is not None and str(value).strip():
            clean_user[key] = str(value).strip()
    order_ref_raw = payload.get("order_ref")
    order_ref: str | None = None
    if order_ref_raw is not None:
        if not isinstance(order_ref_raw, str) or not order_ref_raw.strip():
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'order_ref' harus teks.",
                },
            )
        order_ref = order_ref_raw.strip()
        if len(order_ref) > 120:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'order_ref' maksimal 120 karakter.",
                },
            )
    return {
        "field_id": field_id,
        "date": day.isoformat(),
        "start_time": start,
        "end_time": end,
        "total_price": total_price,
        "user": clean_user,
        "order_ref": order_ref,
    }


def _source_ref(payload: dict[str, Any]) -> str | None:
    """``source_ref`` dashboard (id pesanan) untuk anti-dobel; None bila kosong."""
    value = payload.get("source_ref")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _require_field(
    conns: tuple[sqlite3.Connection, ...], tenant_id: int, field_id: int
) -> None:
    """Pastikan ``field_id`` dikenal di salah satu database ``fields``.

    Database utama memuat lapangan kalender; database lapangan memuat hasil
    ``/fields/sync`` untuk lingkungan aktif. Di production keduanya sama,
    sehingga perilakunya tidak berubah. Di sandbox, lapangan venue uji hanya
    ada di database lapangan, jadi pengecekan harus mencakup keduanya.
    """
    for conn in conns:
        row = conn.execute(
            "SELECT 1 FROM fields WHERE tenant_id = ? AND field_id = ? "
            "AND deleted_at IS NULL",
            (tenant_id, field_id),
        ).fetchone()
        if row is not None:
            return
    raise HTTPException(
        status_code=404,
        detail={"code": "not_found", "message": "Lapangan tidak ditemukan."},
    )


def _field_session_duration(
    conns: tuple[sqlite3.Connection, ...], tenant_id: int, field_id: int
) -> int | None:
    """Durasi sesi lapangan (menit) dari DB fields, bila diketahui."""

    for conn in conns:
        row = conn.execute(
            "SELECT session_duration FROM fields WHERE tenant_id = ? "
            "AND field_id = ? AND deleted_at IS NULL",
            (tenant_id, field_id),
        ).fetchone()
        if row is not None:
            value = row["session_duration"]
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return value
    return None


def _field_connections(
    provider: db.Database, field_db: db.Database | None
) -> tuple[sqlite3.Connection, ...]:
    """Koneksi yang boleh memuat data lapangan (utama + lapangan bila beda)."""
    conn = provider.conn()
    if field_db is None or field_db is provider:
        return (conn,)
    return (conn, field_db.conn())


def _slot_conflict(
    conn: sqlite3.Connection,
    tenant_id: int,
    *,
    day: str,
    field_id: int,
    start: str,
    end: str,
    exclude_order_detail_id: int | None = None,
    free_statuses: tuple[str, ...] = (),
) -> bool:
    """True bila ada booking aktif yang tumpang tindih di lapangan/tanggal itu.

    ``substr(..., 1, 5)`` membuat perbandingan tetap benar meski baris lama
    menyimpan jam berformat ``HH:MM:SS``. Booking berstatus bebas (mis. batal)
    tidak dianggap menempati slot, sama seperti perhitungan ketersediaan.
    """
    sql = (
        "SELECT 1 FROM bookings WHERE tenant_id = ? AND booking_date = ? "
        "AND field_id = ? AND removed_at IS NULL "
        "AND substr(start_time, 1, 5) < ? AND substr(end_time, 1, 5) > ?"
    )
    params: list[Any] = [tenant_id, day, field_id, end, start]
    if free_statuses:
        placeholders = ",".join("?" * len(free_statuses))
        sql += f" AND UPPER(COALESCE(status, '')) NOT IN ({placeholders})"
        params.extend(free_statuses)
    if exclude_order_detail_id is not None:
        # Saat replace, booking yang sedang diganti dikecualikan (slot itu memang
        # akan dibatalkan lalu dipakai ulang, dan baris lokal belum tersegarkan).
        sql += " AND NOT (source = 'reservation' AND booking_id = ?)"
        params.append(exclude_order_detail_id)
    return conn.execute(sql, params).fetchone() is not None


def _data_of(body: dict[str, Any]) -> dict[str, Any]:
    data = body.get("data")
    return data if isinstance(data, dict) else {}


def _maybe_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _as_str(value: Any) -> str | None:
    return None if value is None else str(value)


def _create_result(values: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    data = _data_of(body)
    return {
        "saved": True,
        "action": "created",
        "order_detail_id": _maybe_int(data.get("order_detail_id")),
        "booking_id": _as_str(data.get("booking_id")),
        "field_id": values["field_id"],
        "date": values["date"],
        "start_time": values["start_time"],
        "end_time": values["end_time"],
        "status": _as_str(data.get("status")),
        "order_ref": values.get("order_ref"),
        "message": body.get("message"),
        "duplicate": False,
    }


def _cancel_result(order_detail_id: int, body: dict[str, Any]) -> dict[str, Any]:
    data = _data_of(body)
    return {
        "order_detail_id": order_detail_id,
        "booking_id": _as_str(data.get("booking_id")),
        "message": body.get("message"),
    }


def _stored_booking_response(row: sqlite3.Row) -> dict[str, Any]:
    """Bentuk ulang respons create dari baris tersimpan (kasus anti-dobel)."""
    message: Any = None
    try:
        raw = json.loads(row["raw"])
        if isinstance(raw, dict):
            message = raw.get("message")
    except (TypeError, ValueError):
        message = None
    return {
        "saved": True,
        "action": row["action"],
        "order_detail_id": row["order_detail_id"],
        "booking_id": row["booking_id"],
        "field_id": row["field_id"],
        "date": row["booking_date"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "status": row["status"],
        "message": message,
        "duplicate": True,
    }


def _find_booking_write(
    conn: sqlite3.Connection, tenant_id: int, source_ref: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM booking_writes WHERE tenant_id = ? AND source_ref = ?",
        (tenant_id, source_ref),
    ).fetchone()


def _booking_http_error(exc: Exception) -> HTTPException:
    """Petakan error Open API ke respons API (kode snake_case, pesan Indonesia)."""
    if isinstance(exc, AuthError):
        return HTTPException(
            status_code=502,
            detail={
                "code": "ayo_auth_failed",
                "message": "Kredensial/token Open API ditolak.",
            },
        )
    return HTTPException(
        status_code=502,
        detail={"code": "ayo_unavailable", "message": "Gagal menghubungi AYO."},
    )


def _raise_ayo_rejected(body: dict[str, Any]) -> None:
    message = str(body.get("message") or "").strip() or "Permintaan ditolak AYO."
    raise HTTPException(
        status_code=422,
        detail={"code": "ayo_rejected", "message": message},
    )


async def _refresh_booking_day(request: Request, day: str | None) -> bool:
    """Segarkan satu tanggal dari kalender AYO setelah tulis (best-effort).

    Tulis sudah berhasil di AYO; kegagalan penyegaran tidak boleh mengubah
    jawaban menjadi error. Tanpa scheduler/klien (mis. test), langsung ``False``.
    """
    if not day:
        return False
    avail = getattr(request.app.state, "avail", None)
    coordinator = getattr(avail, "coordinator", None)
    if coordinator is None:
        return False
    try:
        await coordinator.fetch(day, emit_events=True)
    except Exception:  # noqa: BLE001 - penyegaran bersifat opsional
        logger.warning("refresh setelah tulis booking gagal")
        return False
    return True


def _new_openapi_client(cfg: Config) -> OpenApiClient:
    return OpenApiClient(
        base_url=cfg.openapi_base_url,
        venue_code=cfg.venue_code,
        api_token=cfg.api_token,
        private_key=cfg.private_key,
        timeout=cfg.http_timeout,
    )


def _record_booking_write(
    provider: db.Database,
    lock: threading.Lock,
    *,
    tenant_id: int,
    source_ref: str,
    action: str,
    order_detail_id: int | None,
    booking_id: str | None,
    field_id: int | None,
    booking_date: str | None,
    start_time: str | None,
    end_time: str | None,
    customer: str | None,
    status: str | None,
    raw: str,
    order_ref: str | None = None,
) -> None:
    """Tulis baris audit (idempoten; ``source_ref`` unik per tenant)."""
    ts = clock.utc_iso()
    with lock:
        conn = provider.conn()
        with conn:
            conn.execute(
                "INSERT INTO booking_writes (tenant_id, source_ref, action, "
                "order_detail_id, booking_id, field_id, booking_date, start_time, "
                "end_time, customer, status, order_ref, created_at, updated_at, raw) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(tenant_id, source_ref) DO UPDATE SET "
                "action = excluded.action, "
                "order_detail_id = excluded.order_detail_id, "
                "booking_id = excluded.booking_id, "
                "field_id = excluded.field_id, "
                "booking_date = excluded.booking_date, "
                "start_time = excluded.start_time, "
                "end_time = excluded.end_time, "
                "customer = excluded.customer, "
                "status = excluded.status, "
                "order_ref = excluded.order_ref, "
                "updated_at = excluded.updated_at, "
                "raw = excluded.raw",
                (
                    tenant_id,
                    source_ref,
                    action,
                    order_detail_id,
                    booking_id,
                    field_id,
                    booking_date,
                    start_time,
                    end_time,
                    customer,
                    status,
                    order_ref,
                    ts,
                    ts,
                    raw,
                ),
            )


def _booking_order_slots(
    provider: db.Database, tenant_id: int, order_ref: str
) -> list[int]:
    """Slot aktif (``order_detail_id``) milik satu ``order_ref``."""

    rows = provider.conn().execute(
        "SELECT DISTINCT bw.order_detail_id FROM booking_writes bw "
        "WHERE bw.tenant_id = ? AND bw.order_ref = ? "
        "AND bw.order_detail_id IS NOT NULL "
        "AND bw.action IN ('created', 'replaced') "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM booking_writes c "
        "  WHERE c.tenant_id = bw.tenant_id AND c.action = 'cancelled' "
        "  AND c.order_detail_id = bw.order_detail_id) "
        "ORDER BY bw.order_detail_id",
        (tenant_id, order_ref),
    ).fetchall()
    return [int(row["order_detail_id"]) for row in rows]


# --------------------------------------------------------------------------
# Payment link single lewat endpoint internal AYO (M9)
# --------------------------------------------------------------------------

# Field daftar link yang diteruskan ke dashboard. ``random_token`` dan ``url``
# sensitif, tetapi dashboard perlu keduanya untuk mengirim tautan. Keduanya
# TIDAK pernah di-log dan TIDAK disimpan ke tabel audit.
_PAYMENT_LIST_FIELDS = (
    "transaction_number",
    "amount",
    "status",
    "transaction_status",
    "is_dp",
    "is_multiple",
    "payment_name",
    "note",
    "total_fields",
    "total_slots",
    "venue_id",
    "transaction_date",
    "expired_date",
    "created_at",
    "updated_at",
    "url",
    "random_token",
)

# AYO menghasilkan timestamp lokal payment link (created_at, transaction_date,
# expired_date) dalam WIB (Asia/Jakarta). Venue dan dashboard memakai WITA
# (``AYO_TZ``, bawaan ``Asia/Makassar``). Konversi hanya untuk tampilan;
# nilai mentah tetap disimpan di tabel audit.
_AYO_PAYMENT_LOCAL_TZ = "Asia/Jakarta"
_PAYMENT_AYO_DATE_FIELDS = ("transaction_date", "expired_date", "created_at")


def _ayo_payment_time_to_venue(value: Any, venue_tz: str) -> Any:
    """Konversi timestamp lokal AYO (WIB) ke zona venue (WITA).

    Nilai kosong atau yang tidak dapat di-parse dikembalikan apa adanya agar
    respons AYO yang tidak terduga tidak membuat endpoint gagal.
    """

    if not isinstance(value, str) or not value.strip():
        return value
    try:
        parsed = datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S")
        source = parsed.replace(tzinfo=ZoneInfo(_AYO_PAYMENT_LOCAL_TZ))
        target = source.astimezone(ZoneInfo(venue_tz))
    except (ValueError, KeyError):
        return value
    return target.strftime("%Y-%m-%d %H:%M:%S")


def _payment_link_item(
    item: dict[str, Any], *, expose_contact: bool, venue_tz: str
) -> dict[str, Any]:
    """Ringkas satu item daftar; nomor telepon hanya bila diizinkan (§4.3)."""

    result: dict[str, Any] = {"payment_link_id": item.get("id")}
    for key in _PAYMENT_LIST_FIELDS:
        value = item.get(key)
        if key in _PAYMENT_AYO_DATE_FIELDS:
            value = _ayo_payment_time_to_venue(value, venue_tz)
        result[key] = value
    if expose_contact:
        result["phone"] = item.get("phone")
    return result


def _new_payment_client(cfg: Config) -> PaymentLinkClient:
    return PaymentLinkClient(
        base_url=cfg.avm_base_url,
        token_provider=TokenFile(cfg.avm_token_file).read,
        venue_id=cfg.avm_venue_id,
        timeout=cfg.avm_write_timeout,
    )


def _payment_list_blocking(
    cfg: Config,
    start_date: str,
    end_date: str,
    status: str,
    start_from: int,
    limit: int,
    is_recurring_schedule: int,
) -> list[dict[str, Any]]:
    client = _new_payment_client(cfg)
    try:
        return client.list_links(
            start_date=start_date,
            end_date=end_date,
            status=status,
            start_from=start_from,
            limit=limit,
            is_recurring_schedule=is_recurring_schedule,
        )
    finally:
        client.close()


def _payment_recommended_blocking(
    cfg: Config, reservation_time_id: int, is_recurring_schedule: int
) -> dict[str, Any]:
    client = _new_payment_client(cfg)
    try:
        return client.recommended_price(
            reservation_time_id,
            is_recurring_schedule=is_recurring_schedule,
        )
    finally:
        client.close()


def _payment_expiry_blocking(cfg: Config) -> list[dict[str, Any]]:
    client = _new_payment_client(cfg)
    try:
        return client.expiry_options()
    finally:
        client.close()


def _payment_tnc_blocking(cfg: Config) -> int:
    client = _new_payment_client(cfg)
    try:
        return client.check_tnc()
    finally:
        client.close()


def _payment_create_blocking(
    cfg: Config,
    reservation_time_id: int,
    amount: int,
    expired_in: int,
    is_dp: int,
    note: str,
) -> dict[str, Any]:
    client = _new_payment_client(cfg)
    try:
        return client.create_single(
            reservation_time_id=reservation_time_id,
            amount=amount,
            expired_in=expired_in,
            is_dp=is_dp,
            note=note,
        )
    finally:
        client.close()


def _payment_multiple_blocking(
    cfg: Config,
    reservation_time_ids: list[int],
    expired_in: int,
    is_dp: int,
    payment_link_name: str,
    amounts: list[int] | None = None,
) -> dict[str, Any]:
    """Siapkan data slot (reservation_id + harga) lalu buat multiple link.

    Bila ``amounts`` diberikan (nominal eksplisit per slot, mis. total paket
    coaching), nominal itu dipakai; selain itu memakai harga rekomendasi AYO.
    """

    client = _new_payment_client(cfg)
    try:
        reservations: list[dict[str, Any]] = []
        total_amount = 0
        for index, slot in enumerate(reservation_time_ids):
            reference = client.reservation_reference(slot)
            reservation_id = reference.get("reservation_id")
            if not isinstance(reservation_id, int) or isinstance(
                reservation_id, bool
            ):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "slot_reference_unavailable",
                        "message": (
                            "AYO tidak mengembalikan reservation_id untuk "
                            f"slot {slot}."
                        ),
                    },
                )
            recommended = client.recommended_price(slot)
            field_price = recommended.get("field_price")
            if not isinstance(field_price, dict):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "recommended_price_unavailable",
                        "message": (
                            "Harga rekomendasi AYO tidak tersedia untuk "
                            f"slot {slot}."
                        ),
                    },
                )
            field_id = field_price.get("field_id")
            tax = field_price.get("total_tax", 0)
            if amounts is not None:
                price = amounts[index]
            else:
                price = field_price.get("price")
            if (
                isinstance(price, bool)
                or not isinstance(price, int)
                or price <= 0
            ):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "recommended_price_unavailable",
                        "message": (
                            "Nominal tidak valid untuk "
                            f"slot {slot}; isi amount eksplisit."
                        ),
                    },
                )
            total_tax = tax if isinstance(tax, int) and not isinstance(tax, bool) else 0
            reservations.append(
                {
                    "reservation_time_id": slot,
                    "reservation_id": reservation_id,
                    "payment_link_type": MULTIPLE_LINK_TYPE,
                    "additional_services": [],
                    "amount": price,
                    "field_id": field_id,
                    "field_price": price,
                    "total_tax": total_tax,
                }
            )
            total_amount += price
        result = client.create_multiple(
            reservations=reservations,
            expired_in=expired_in,
            is_dp=is_dp,
            payment_link_name=payment_link_name,
        )
        return {
            "body": result["body"],
            "data": result["data"],
            "reservations": reservations,
            "total_amount": total_amount,
            "amount_source": "explicit" if amounts is not None else "recommended",
        }
    finally:
        client.close()


def _payment_http_error(exc: Exception) -> HTTPException:
    """Petakan error payment link; penolakan slot pending menjadi 409.

    AYO memakai beberapa pesan berbeda untuk penolakan yang sama (slot masih
    punya link belum lunas). Dua contoh yang sudah terlihat:

    - "Masih terdapat payment link yang belum dilunasi!" (dokumen vendor)
    - "Terdapat pembayaran jadwal reservasi yang masih pending." (sandbox,
      6 Des 2026)

    Keduanya dipetakan ke ``409 payment_link_pending``.
    """

    if isinstance(exc, AvmPayloadError):
        message = exc.safe_message or "Permintaan ditolak AYO."
        lowered = message.lower()
        pending = "belum dilunasi" in lowered or "masih pending" in lowered or (
            "pending" in lowered
            and ("pembayaran" in lowered or "payment" in lowered)
        )
        if pending:
            return HTTPException(
                status_code=409,
                detail={"code": "payment_link_pending", "message": message},
            )
        return HTTPException(
            status_code=422,
            detail={"code": "ayo_rejected", "message": message},
        )
    if isinstance(exc, AvmError) and not isinstance(
        exc, (AvmAuthError, AvmAccessError, AvmPayloadError)
    ):
        code = str(exc)
        if code.startswith("http_4"):
            return HTTPException(
                status_code=422,
                detail={
                    "code": "ayo_rejected",
                    "message": "Permintaan payment link ditolak AYO (validasi).",
                },
            )
    return _avm_http_error(exc)


def _require_payment_read(cfg: Config) -> None:
    if not cfg.avm_base_url or not cfg.avm_token_file:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ayo_not_configured",
                "message": "Host/token AYO belum dikonfigurasi.",
            },
        )


def _require_payment_write(cfg: Config, payload: dict[str, Any]) -> None:
    """Pengaman berlapis untuk membuat single payment link."""
    if not cfg.payment_write_enabled:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "write_disabled",
                "message": (
                    "Tulis payment link dimatikan "
                    "(AYO_PAYMENT_WRITE_ENABLED=false)."
                ),
            },
        )
    if payload.get("confirm") is not True:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "confirm_required",
                "message": 'Sertakan "confirm": true untuk membuat payment link.',
            },
        )
    if cfg.env == "production" and not cfg.payment_allow_production:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "payment_production_disabled",
                "message": (
                    "Tulis payment link production belum disetujui pemilik "
                    "(AYO_PAYMENT_ALLOW_PRODUCTION=false)."
                ),
            },
        )
    if cfg.env == "production" and payload.get("confirm_production") is not True:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "confirm_production_required",
                "message": 'Mode production: sertakan "confirm_production": true.',
            },
        )
    _require_payment_read(cfg)


def _payment_int(
    payload: dict[str, Any],
    name: str,
    *,
    minimum: int,
    maximum: int | None = None,
    default: int | None = None,
) -> int | None:
    value = payload.get(name, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid_parameter(
            f"Parameter '{name}' harus bilangan bulat."
        )
    if value < minimum or (maximum is not None and value > maximum):
        bounds = f"minimal {minimum}"
        if maximum is not None:
            bounds += f" dan maksimal {maximum}"
        raise _invalid_parameter(f"Parameter '{name}' {bounds}.")
    return value


def _validate_payment_create(payload: dict[str, Any]) -> dict[str, Any]:
    """Validasi body create payment link; kembalikan nilai ternormalisasi."""

    reservation_time_id = _payment_int(
        payload, "reservation_time_id", minimum=1
    )
    if reservation_time_id is None:
        raise _invalid_parameter("Parameter 'reservation_time_id' wajib diisi.")
    expired_in = _payment_int(
        payload, "expired_in", minimum=1, maximum=8760
    )
    if expired_in is None:
        raise _invalid_parameter("Parameter 'expired_in' wajib diisi (jam).")
    amount = _payment_int(payload, "amount", minimum=1)
    is_dp_raw = payload.get("is_dp", 0)
    if isinstance(is_dp_raw, bool):
        is_dp = 1 if is_dp_raw else 0
    elif isinstance(is_dp_raw, int) and is_dp_raw in (0, 1):
        is_dp = is_dp_raw
    else:
        raise _invalid_parameter("Parameter 'is_dp' harus 0 atau 1.")
    note_raw = payload.get("note")
    if note_raw is None:
        note_raw = ""
    if not isinstance(note_raw, str) or len(note_raw) > 255:
        raise _invalid_parameter("Parameter 'note' maksimal 255 karakter.")
    source_ref_raw = payload.get("source_ref")
    source_ref: str | None = None
    if source_ref_raw is not None:
        if not isinstance(source_ref_raw, str) or not source_ref_raw.strip():
            raise _invalid_parameter("Parameter 'source_ref' harus teks.")
        source_ref = source_ref_raw.strip()
        if len(source_ref) > 120:
            raise _invalid_parameter("Parameter 'source_ref' maksimal 120 karakter.")
    booking_date: str | None = None
    date_raw = payload.get("date")
    if date_raw is not None:
        if not isinstance(date_raw, str) or not date_raw.strip():
            raise _invalid_parameter("Parameter 'date' harus berformat YYYY-MM-DD.")
        booking_date = _parse_date(date_raw.strip(), "date").isoformat()
    return {
        "reservation_time_id": reservation_time_id,
        "expired_in": expired_in,
        "amount": amount,
        "is_dp": is_dp,
        "note": note_raw,
        "source_ref": source_ref,
        "booking_date": booking_date,
    }


def _validate_payment_multiple(payload: dict[str, Any]) -> dict[str, Any]:
    """Validasi body create multiple payment link; normalisasi nilai."""

    raw_ids = payload.get("reservation_time_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise _invalid_parameter(
            "Parameter 'reservation_time_ids' wajib berupa daftar slot."
        )
    if len(raw_ids) > 20:
        raise _invalid_parameter(
            "Parameter 'reservation_time_ids' maksimal 20 slot."
        )
    slots: list[int] = []
    for value in raw_ids:
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise _invalid_parameter(
                "Parameter 'reservation_time_ids' harus bilangan bulat positif."
            )
        slots.append(value)
    if len(set(slots)) != len(slots):
        raise _invalid_parameter(
            "Parameter 'reservation_time_ids' tidak boleh berisi slot yang sama."
        )
    if len(slots) < 2:
        raise _invalid_parameter(
            "Multiple link membutuhkan minimal 2 slot."
        )
    expired_in = _payment_int(payload, "expired_in", minimum=1, maximum=8760)
    if expired_in is None:
        raise _invalid_parameter("Parameter 'expired_in' wajib diisi (jam).")
    is_dp_raw = payload.get("is_dp", 0)
    if isinstance(is_dp_raw, bool):
        is_dp = 1 if is_dp_raw else 0
    elif isinstance(is_dp_raw, int) and is_dp_raw in (0, 1):
        is_dp = is_dp_raw
    else:
        raise _invalid_parameter("Parameter 'is_dp' harus 0 atau 1.")
    name_raw = payload.get("payment_link_name")
    if name_raw is None:
        name_raw = "Payment link"
    if not isinstance(name_raw, str) or not name_raw.strip():
        raise _invalid_parameter("Parameter 'payment_link_name' harus teks.")
    payment_link_name = name_raw.strip()
    if len(payment_link_name) > 100:
        raise _invalid_parameter(
            "Parameter 'payment_link_name' maksimal 100 karakter."
        )
    source_ref_raw = payload.get("source_ref")
    source_ref: str | None = None
    if source_ref_raw is not None:
        if not isinstance(source_ref_raw, str) or not source_ref_raw.strip():
            raise _invalid_parameter("Parameter 'source_ref' harus teks.")
        source_ref = source_ref_raw.strip()
        if len(source_ref) > 120:
            raise _invalid_parameter("Parameter 'source_ref' maksimal 120 karakter.")
    amounts_raw = payload.get("amounts")
    total_amount_raw = payload.get("total_amount")
    if amounts_raw is not None and total_amount_raw is not None:
        raise _invalid_parameter(
            "Isi salah satu: 'amounts' atau 'total_amount'."
        )
    amounts: list[int] | None = None
    if amounts_raw is not None:
        if not isinstance(amounts_raw, list) or len(amounts_raw) != len(slots):
            raise _invalid_parameter(
                "Parameter 'amounts' harus sepanjang daftar slot."
            )
        for value in amounts_raw:
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 1
            ):
                raise _invalid_parameter(
                    "Parameter 'amounts' harus bilangan bulat >= 1."
                )
        amounts = list(amounts_raw)
    elif total_amount_raw is not None:
        if (
            isinstance(total_amount_raw, bool)
            or not isinstance(total_amount_raw, int)
            or total_amount_raw < len(slots)
        ):
            raise _invalid_parameter(
                "Parameter 'total_amount' minimal sama dengan jumlah slot."
            )
        count = len(slots)
        base = total_amount_raw // count
        remainder = total_amount_raw - base * count
        amounts = [base] * count
        for index in range(remainder):
            amounts[index] += 1
    return {
        "reservation_time_ids": slots,
        "expired_in": expired_in,
        "is_dp": is_dp,
        "payment_link_name": payment_link_name,
        "source_ref": source_ref,
        "amounts": amounts,
    }


def _payment_link_by_source(
    provider: db.Database, tenant_id: int, source_ref: str | None
) -> Any:
    if not source_ref:
        return None
    return provider.conn().execute(
        "SELECT * FROM payment_links WHERE tenant_id = ? AND source_ref = ? "
        "ORDER BY created_at DESC LIMIT 1",
        (tenant_id, source_ref),
    ).fetchone()


def _payment_booking_hint(
    provider: db.Database, tenant_id: int, reservation_time_id: int
) -> Any:
    """Cari baris booking lokal dengan ``booking_id`` yang sama (petunjuk saja).

    Pemetaan ``reservation_time_id`` = ``booking_id`` **belum diverifikasi**;
    hasil hanya dipakai untuk mengisi tanggal audit, bukan untuk menolak.
    """

    return provider.conn().execute(
        "SELECT booking_date FROM bookings WHERE tenant_id = ? "
        "AND source = 'reservation' AND booking_id = ? LIMIT 1",
        (tenant_id, reservation_time_id),
    ).fetchone()


def _record_payment_link(
    provider: db.Database,
    lock: threading.Lock,
    *,
    tenant_id: int,
    payment_link_id: int,
    reservation_time_id: int,
    source_ref: str | None,
    amount: int,
    expired_in: int,
    status: str,
    expired_date: str | None,
    booking_date: str | None,
    raw: str,
) -> None:
    """Simpan jejak payment link (idempoten per ``payment_link_id``)."""

    ts = clock.utc_iso()
    with lock:
        conn = provider.conn()
        with conn:
            conn.execute(
                "INSERT INTO payment_links (tenant_id, payment_link_id, "
                "reservation_time_id, order_detail_id, source_ref, amount, "
                "expired_in, status, expired_date, booking_date, created_at, "
                "updated_at, raw) "
                "VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(tenant_id, payment_link_id) DO UPDATE SET "
                "reservation_time_id = excluded.reservation_time_id, "
                "source_ref = excluded.source_ref, "
                "amount = excluded.amount, "
                "expired_in = excluded.expired_in, "
                "status = excluded.status, "
                "expired_date = excluded.expired_date, "
                "booking_date = excluded.booking_date, "
                "updated_at = excluded.updated_at, "
                "raw = excluded.raw",
                (
                    tenant_id,
                    payment_link_id,
                    reservation_time_id,
                    source_ref,
                    amount,
                    expired_in,
                    status,
                    expired_date,
                    booking_date,
                    ts,
                    ts,
                    raw,
                ),
            )


def _record_payment_link_slots(
    provider: db.Database,
    lock: threading.Lock,
    *,
    tenant_id: int,
    payment_link_id: int,
    reservations: list[dict[str, Any]],
) -> None:
    """Simpan peta link multiple <-> slot (idempoten, tanpa data pelanggan)."""

    ts = clock.utc_iso()
    rows = [
        (
            tenant_id,
            payment_link_id,
            int(item["reservation_time_id"]),
            item.get("reservation_id"),
            item.get("field_id"),
            item.get("amount"),
            item.get("total_tax"),
            ts,
        )
        for item in reservations
    ]
    if not rows:
        return
    with lock:
        conn = provider.conn()
        with conn:
            conn.executemany(
                "INSERT INTO payment_link_slots (tenant_id, payment_link_id, "
                "reservation_time_id, reservation_id, field_id, amount, "
                "total_tax, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(tenant_id, payment_link_id, reservation_time_id) "
                "DO UPDATE SET reservation_id = excluded.reservation_id, "
                "field_id = excluded.field_id, amount = excluded.amount, "
                "total_tax = excluded.total_tax",
                rows,
            )


def _payment_slots_for_link(
    provider: db.Database, tenant_id: int, payment_link_id: int
) -> list[Any]:
    return list(
        provider.conn().execute(
            "SELECT reservation_time_id, reservation_id, field_id, amount, "
            "total_tax FROM payment_link_slots WHERE tenant_id = ? "
            "AND payment_link_id = ? ORDER BY reservation_time_id",
            (tenant_id, payment_link_id),
        ).fetchall()
    )


def _payment_slot_amount(
    provider: db.Database, tenant_id: int, reservation_time_id: int
) -> Any:
    """Nominal slot dari peta payment link (untuk referensi refund manual)."""

    return provider.conn().execute(
        "SELECT payment_link_id, amount FROM payment_link_slots "
        "WHERE tenant_id = ? AND reservation_time_id = ? "
        "ORDER BY created_at DESC LIMIT 1",
        (tenant_id, reservation_time_id),
    ).fetchone()


def _sync_payment_link_statuses(
    provider: db.Database,
    lock: threading.Lock,
    tenant_id: int,
    items: list[dict[str, Any]],
) -> None:
    """Perbarui status lokal dari daftar AYO (hanya ID yang sudah tercatat)."""

    rows = [
        (
            str(item.get("status") or "UNKNOWN"),
            clock.utc_iso(),
            tenant_id,
            item.get("id"),
        )
        for item in items
        if isinstance(item.get("id"), int)
        and not isinstance(item.get("id"), bool)
    ]
    if not rows:
        return
    with lock:
        conn = provider.conn()
        with conn:
            conn.executemany(
                "UPDATE payment_links SET status = ?, updated_at = ? "
                "WHERE tenant_id = ? AND payment_link_id = ?",
                rows,
            )


async def _call_cancel(
    cfg: Config, order_detail_id: int, *, sem: asyncio.Semaphore | None = None
) -> dict[str, Any]:
    """Panggil ``cancel-reservation``; angkat error atau kembalikan body sukses."""
    client = _new_openapi_client(cfg)
    ayo_start = time.perf_counter()
    try:
        if sem is None:
            _, body = await client.cancel_reservation(order_detail_id=order_detail_id)
        else:
            async with sem:
                _, body = await client.cancel_reservation(
                    order_detail_id=order_detail_id
                )
    except AuthError as exc:
        raise _booking_http_error(exc) from None
    except FetchError as exc:
        raise _booking_http_error(exc) from None
    finally:
        await client.aclose()
        logger.debug(
            "ayo cancel-reservation %.0fms",
            (time.perf_counter() - ayo_start) * 1000.0,
        )
    if body.get("error") is True:
        _raise_ayo_rejected(body)
    return body


async def _perform_create(
    cfg: Config,
    provider: db.Database,
    lock: threading.Lock,
    payload: dict[str, Any],
    *,
    field_db: db.Database | None = None,
    replace_order_detail_id: int | None = None,
    audit_action: str = "created",
    sem: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    """Validasi, anti-dobel, cek bentrok, lalu kirim ``create-reservation``."""
    _require_booking_write(cfg, payload)
    values = _validate_booking_payload(payload)
    conn = provider.conn()
    field_conns = _field_connections(provider, field_db)
    _require_field(field_conns, cfg.tenant_id, values["field_id"])
    # Satu booking = satu sesi. Tolak rentang lebih panjang (mis. 15:00-20:00)
    # agar tidak terbuat reservasi 5 jam alih-alih 5 slot terpisah.
    session_minutes = _field_session_duration(
        field_conns, cfg.tenant_id, values["field_id"]
    )
    if session_minutes is not None:
        booked_minutes = parse_hhmm(values["end_time"]) - parse_hhmm(
            values["start_time"]
        )
        if booked_minutes != session_minutes:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": (
                        "Durasi booking harus sama dengan durasi sesi lapangan "
                        f"({session_minutes} menit). Kirim satu request per sesi."
                    ),
                },
            )

    # Anti-dobel: ``source_ref`` yang sama tidak dipanggil ulang ke AYO.
    if replace_order_detail_id is None:
        ref = _source_ref(payload)
        if ref is not None:
            existing = _find_booking_write(conn, cfg.tenant_id, ref)
            if existing is not None:
                return _stored_booking_response(existing)

    if _slot_conflict(
        conn,
        cfg.tenant_id,
        day=values["date"],
        field_id=values["field_id"],
        start=values["start_time"],
        end=values["end_time"],
        exclude_order_detail_id=replace_order_detail_id,
        free_statuses=cfg.free_statuses,
    ):
        raise HTTPException(
            status_code=409,
            detail={"code": "slot_taken", "message": "Slot sudah terisi."},
        )

    client = _new_openapi_client(cfg)
    ayo_start = time.perf_counter()
    try:
        if sem is None:
            _, body = await client.create_reservation(
                field_id=values["field_id"],
                date=values["date"],
                start_time=f"{values['start_time']}:00",
                end_time=f"{values['end_time']}:00",
                total_price=values["total_price"],
                user=values["user"],
            )
        else:
            # Batas konkurensi AYO bersama (maks 3) untuk semua jalur.
            async with sem:
                _, body = await client.create_reservation(
                    field_id=values["field_id"],
                    date=values["date"],
                    start_time=f"{values['start_time']}:00",
                    end_time=f"{values['end_time']}:00",
                    total_price=values["total_price"],
                    user=values["user"],
                )
    except AuthError as exc:
        raise _booking_http_error(exc) from None
    except FetchError as exc:
        raise _booking_http_error(exc) from None
    finally:
        await client.aclose()
        logger.debug(
            "ayo create-reservation %.0fms",
            (time.perf_counter() - ayo_start) * 1000.0,
        )
    if body.get("error") is True:
        _raise_ayo_rejected(body)

    result = _create_result(values, body)
    audit_ref = _source_ref(payload) or (
        f"{audit_action}:{result['order_detail_id'] or result['booking_id'] or values['field_id']}"
    )
    await db.run_blocking(
        _record_booking_write,
        provider,
        lock,
        tenant_id=cfg.tenant_id,
        source_ref=audit_ref,
        action=audit_action,
        order_detail_id=result["order_detail_id"],
        booking_id=result["booking_id"],
        field_id=values["field_id"],
        booking_date=values["date"],
        start_time=values["start_time"],
        end_time=values["end_time"],
        customer=values["user"]["name"],
        status=result["status"],
        raw=json.dumps(_without_secrets(body), ensure_ascii=False),
        order_ref=values.get("order_ref"),
    )
    return result


def _field_ids(provider: db.Database) -> list[int]:
    """ID lapangan dari tabel ``fields`` (dipakai sync AVM sandbox)."""
    try:
        rows = provider.conn().execute(
            "SELECT field_id FROM fields WHERE deleted_at IS NULL "
            "ORDER BY field_id"
        ).fetchall()
    except sqlite3.Error:
        return []
    return [int(row[0]) for row in rows]


def _slot_lock(state: Any, key: tuple[Any, ...]) -> asyncio.Lock:
    """Kunci per (tenant, lapangan, tanggal) agar cek bentrok + tulis berurutan.

    Batas ukuran mencegah kamus tumbuh tanpa henti; hanya kunci yang tidak
    sedang dipakai yang dibuang.
    """
    locks: dict[tuple[Any, ...], asyncio.Lock] = state.slot_locks
    if len(locks) > 10000:
        for stale in [k for k, lk in locks.items() if not lk.locked()][:5000]:
            locks.pop(stale, None)
    return locks.setdefault(key, asyncio.Lock())


def create_app(
    cfg: Config,
    *,
    start_scheduler: bool = True,
    database: db.Database | None = None,
    client: AyoClient | None = None,
    customer_client: CustomerClient | None = None,
) -> FastAPI:
    """Bangun aplikasi FastAPI. ``start_scheduler=False`` dipakai pada test.

    ``client`` boleh diberikan (mis. klien mock) agar endpoint ketersediaan dapat
    mengambil ulang data tanpa jaringan.
    """
    # Tiga peran database:
    # - serve: dibaca/ditulis dashboard (lapangan, jadwal, booking, CRM).
    # - sync produksi: tujuan scheduler kalender produksi (selalu produksi).
    # - lapangan (AVM): di sandbox berkas terpisah agar tidak mencampur.
    if database is not None:
        provider = avm_provider = prod_provider = database
    else:
        serve_path = cfg.serve_db_path or cfg.db_path
        provider = db.Database(serve_path)
        avm_path = cfg.avm_db_path or serve_path
        avm_provider = provider if avm_path == serve_path else db.Database(avm_path)
        prod_path = cfg.production_db_path or serve_path
        prod_provider = provider if prod_path == serve_path else db.Database(prod_path)
    install_access_log_redaction(cfg.webhook_secret)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        clock.configure(cfg.tz)
        try:
            anyio_to_thread.current_default_thread_limiter().total_tokens = (
                cfg.api_threads
            )
        except Exception:  # noqa: BLE001 - pembatasan bersifat best-effort
            logger.warning("threadpool limit tidak dapat disetel")
        conn = provider.conn()
        db.init_schema(conn)
        if avm_provider is not provider:
            # Database lapangan terpisah (sandbox): cukup tabel ``fields``.
            db.init_fields_schema(avm_provider.conn())
        prod_conn = prod_provider.conn()
        if prod_provider is not provider:
            db.init_schema(prod_conn)

        # Mode sandbox: dashboard memakai AVM sandbox sebagai sumber jadwal,
        # sedangkan sync produksi tetap berjalan ke database produksi.
        sandbox_display = (
            cfg.env == "sandbox"
            and start_scheduler
            and client is None
            and bool(cfg.sandbox_calendar_base_url)
        )
        serve_cfg = cfg
        sandbox_client: AyoClient | None = None
        if sandbox_display:
            sandbox_ids = _field_ids(avm_provider)
            if not sandbox_ids:
                logger.warning(
                    "AVM sandbox belum punya lapangan; jalankan POST /fields/sync"
                )
            serve_cfg = replace(
                cfg,
                base_url=cfg.sandbox_calendar_base_url,
                venue_id=AVM_VENUE_IDS["sandbox"],
                field_ids=tuple(sandbox_ids),
                token_file=cfg.avm_token_file,
                user_id=USER_IDS["sandbox"],
            )
            sandbox_client = AyoClient(
                base_url=serve_cfg.base_url,
                venue_id=serve_cfg.venue_id,
                field_ids=serve_cfg.field_ids,
                timeout=cfg.http_timeout,
                token_provider=TokenFile(serve_cfg.token_file).read,
                user_id=serve_cfg.user_id,
            )

        # Sync produksi selalu memakai venue/kredensial produksi, termasuk saat
        # AYO_ENV=sandbox (dashboard sandbox tidak boleh mencampur produksi).
        prod_cfg = (
            replace(cfg, user_id=USER_IDS["production"])
            if cfg.env == "sandbox"
            else cfg
        )
        prod_client = client
        if prod_client is None and start_scheduler:
            prod_client = AyoClient(
                base_url=prod_cfg.base_url,
                venue_id=prod_cfg.venue_id,
                field_ids=prod_cfg.field_ids,
                timeout=cfg.http_timeout,
                token_provider=TokenFile(prod_cfg.token_file).read,
                user_id=prod_cfg.user_id,
            )

        db.ensure_tenant(
            conn,
            tenant_id=cfg.tenant_id,
            slug=f"venue-{serve_cfg.venue_id}",
            name=f"Venue {serve_cfg.venue_id}",
            venue_id=serve_cfg.venue_id,
            venue_code=cfg.venue_code,
            timezone=cfg.tz,
            field_ids=",".join(str(fid) for fid in serve_cfg.field_ids),
            window_days=cfg.window_days,
            ts=clock.utc_iso(),
        )
        if prod_conn is not conn:
            db.ensure_tenant(
                prod_conn,
                tenant_id=cfg.tenant_id,
                slug=f"venue-{prod_cfg.venue_id}",
                name=f"Venue {prod_cfg.venue_id}",
                venue_id=prod_cfg.venue_id,
                venue_code=cfg.venue_code,
                timezone=cfg.tz,
                field_ids=",".join(str(fid) for fid in prod_cfg.field_ids),
                window_days=cfg.window_days,
                ts=clock.utc_iso(),
            )

        stop_event = asyncio.Event()
        prod_task: asyncio.Task[None] | None = None
        serve_task: asyncio.Task[None] | None = None

        serve_client = sandbox_client or prod_client
        ayo_sem = asyncio.Semaphore(MAX_CONCURRENT_FETCHES)
        app.state.ayo_sem = ayo_sem
        app.state.slot_locks = {}

        serve_coordinator = (
            FetchCoordinator(
                conn,
                serve_client,
                serve_cfg,
                token_file=TokenFile(serve_cfg.token_file),
                sem=ayo_sem,
            )
            if serve_client is not None
            else None
        )
        if prod_conn is conn:
            prod_coordinator = serve_coordinator
        elif prod_client is not None:
            prod_coordinator = FetchCoordinator(
                prod_conn,
                prod_client,
                prod_cfg,
                token_file=TokenFile(prod_cfg.token_file),
                sem=ayo_sem,
            )
        else:
            prod_coordinator = None

        app.state.write_lock = (
            serve_coordinator.db_lock
            if serve_coordinator is not None
            else threading.Lock()
        )
        # Kunci tulis lapangan: sama dengan kunci utama bila memakai database
        # yang sama (production), terpisah bila database lapangan sendiri.
        app.state.avm_write_lock = (
            app.state.write_lock if avm_provider is provider else threading.Lock()
        )
        app.state.avail = AvailabilityService(
            conn,
            serve_cfg,
            coordinator=serve_coordinator,
            token_file=TokenFile(serve_cfg.token_file),
            # Baca cache operation-times dari tempat tabelnya ditulis.
            operation_times_conn=avm_provider.conn(),
        )
        app.state.prod_db = prod_provider
        if start_scheduler and prod_client is not None:
            prod_task = asyncio.create_task(
                scheduler_loop(
                    prod_conn,
                    prod_client,
                    prod_cfg,
                    token_file=TokenFile(prod_cfg.token_file),
                    stop_event=stop_event,
                    coordinator=prod_coordinator,
                )
            )
        if start_scheduler and sandbox_client is not None:
            serve_task = asyncio.create_task(
                scheduler_loop(
                    conn,
                    sandbox_client,
                    serve_cfg,
                    token_file=TokenFile(serve_cfg.token_file),
                    stop_event=stop_event,
                    coordinator=serve_coordinator,
                )
            )

        # Sinkronisasi pelanggan (M6): tugas terpisah, hanya bila diaktifkan.
        cust_client = customer_client
        owns_customer_client = False
        customer_task: asyncio.Task[None] | None = None
        customer_token_file = TokenFile(cfg.customer_token_file)
        customer_key_file = TokenFile(cfg.customer_signature_key_file)

        def _customer_key() -> str:
            """Kunci tanda tangan: berkas khusus bila ada, selain itu AYO_PRIVATE_KEY."""
            try:
                key = customer_key_file.read()
            except FetchError:
                key = ""
            return key or cfg.private_key

        if start_scheduler and cfg.customer_enabled and cfg.customer_source == "internal":
            if cust_client is None:
                cust_client = CustomerClient(
                    base_url=cfg.customer_base_url,
                    venue_id=cfg.customer_venue_id,
                    owner_user_id=cfg.customer_owner_user_id,
                    page_size=cfg.customer_page_size,
                    timeout=cfg.http_timeout,
                    token_provider=customer_token_file.read,
                    signer=make_signer(_customer_key),
                )
                owns_customer_client = True
            customer_task = asyncio.create_task(
                customer_scheduler_loop(
                    conn,
                    cust_client,
                    cfg,
                    token_file=customer_token_file,
                    stop_event=stop_event,
                    db_lock=(
                        serve_coordinator.db_lock
                        if serve_coordinator is not None
                        else None
                    ),
                )
            )

        # Jadwal operasional venue jarang berubah: segarkan berkala agar cache
        # tetap segar tanpa menambah request AYO di jalur ketersediaan.
        operation_times_task: asyncio.Task[None] | None = None
        if start_scheduler and cfg.avm_token_file:
            operation_times_task = asyncio.create_task(
                _operation_times_refresh_loop(
                    cfg,
                    avm_provider,
                    app.state.avm_write_lock,
                    stop_event,
                    sem=ayo_sem,
                    poll=cfg.operation_times_poll,
                )
            )

        try:
            yield
        finally:
            stop_event.set()
            for background in (prod_task, serve_task, customer_task, operation_times_task):
                if background is not None:
                    try:
                        await asyncio.wait_for(background, timeout=5)
                    except asyncio.TimeoutError:
                        background.cancel()
            for owned in (sandbox_client, prod_client):
                if owned is not None and owned is not client:
                    await owned.aclose()
            if owns_customer_client and cust_client is not None:
                await cust_client.aclose()

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )

    @app.middleware("http")
    async def _no_store(request: Request, call_next: Any) -> Any:
        """Respons API tidak boleh di-cache browser/proxy (data sering berubah)."""
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.middleware("http")
    async def _env_header(request: Request, call_next: Any) -> Any:
        """Tandai environment aktif agar dashboard bisa memverifikasi /meta."""
        response = await call_next(request)
        app_cfg = getattr(request.app.state, "cfg", None)
        if app_cfg is not None:
            response.headers["X-AYO-Env"] = app_cfg.env
        return response

    @app.middleware("http")
    async def _timing(request: Request, call_next: Any) -> Any:
        """Catat durasi request; tandai yang lambat untuk pemantauan antrean."""
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.0f}"
        if elapsed_ms >= 1000:
            logger.warning(
                "request lambat %s %s %.0fms",
                request.method,
                request.url.path,
                elapsed_ms,
            )
        else:
            logger.debug(
                "request %s %s %.0fms",
                request.method,
                request.url.path,
                elapsed_ms,
            )
        return response
    app.state.cfg = cfg
    app.state.db = provider
    app.state.avm_db = avm_provider
    # Pembatas konkurensi AYO dan kunci per slot (diisi ulang di lifespan).
    app.state.ayo_sem = asyncio.Semaphore(MAX_CONCURRENT_FETCHES)
    app.state.slot_locks = {}
    # Satu jalur tulis: scheduler, availability, dan webhook memakai kunci ini
    # agar penulisan SQLite tidak saling berebut (satu penulis pada satu waktu).
    app.state.write_lock = threading.Lock()
    app.state.avm_write_lock = app.state.write_lock
    limiter = RateLimiter(cfg.api_rate_limit, cfg.api_rate_window)
    app.state.limiter = limiter
    app.state.webhook_limiter = RateLimiter(
        cfg.webhook_rate_limit, cfg.webhook_rate_window
    )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail:
            return _error(exc.status_code, str(detail["code"]), str(detail.get("message", "")))
        code = "internal_error" if exc.status_code >= 500 else "invalid_parameter"
        return _error(exc.status_code, code, "Permintaan tidak dapat diproses.")

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(422, "invalid_parameter", "Parameter tidak valid.")

    @app.exception_handler(sqlite3.Error)
    async def _db_error(request: Request, exc: sqlite3.Error) -> JSONResponse:
        logger.error(
            "db error=%s msg=%s", type(exc).__name__, str(exc)[:200]
        )
        return _error(503, "service_unavailable", "Database tidak dapat diakses.")

    def require_api_key(request: Request, x_api_key: str | None = Header(default=None)) -> None:
        expected: str = request.app.state.cfg.api_key
        if not x_api_key or not hmac.compare_digest(x_api_key, expected):
            raise HTTPException(
                status_code=401,
                detail={"code": "unauthorized", "message": "Kunci API tidak valid atau tidak ada."},
            )
        app_limiter: RateLimiter = request.app.state.limiter
        allowed, retry_after = app_limiter.check(x_api_key)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "rate_limited",
                    "message": f"Terlalu banyak permintaan. Coba lagi dalam {retry_after} detik.",
                },
            )

    # --- /health (tanpa kunci) ------------------------------------------
    @app.get("/health")
    def health(request: Request) -> Any:
        app_cfg: Config = request.app.state.cfg
        conn = request.app.state.db.conn()
        tenant = app_cfg.tenant_id
        try:
            auth_ok = db.get_state(conn, "auth_ok", "1", tenant_id=tenant) != "0"
            last_success_raw = db.get_state(
                conn, "last_success_at", tenant_id=tenant
            )
            baseline_done = (
                db.get_state(conn, "baseline_done", tenant_id=tenant) == "1"
            )
            last_webhook_at = db.get_state(
                conn, "last_webhook_at", tenant_id=tenant
            )
            last_webhook_count_raw = db.get_state(
                conn, "last_webhook_count", "0", tenant_id=tenant
            )
            cust_auth_raw = db.get_state(
                conn, "customers_auth_ok", tenant_id=tenant
            )
            cust_last_full = db.get_state(
                conn, "customers_last_full_at", tenant_id=tenant
            )
        except sqlite3.Error:
            return _error(503, "service_unavailable", "Database tidak dapat diakses.")

        try:
            last_webhook_count = int(last_webhook_count_raw or 0)
        except ValueError:
            last_webhook_count = 0

        last_success = _parse_ts(last_success_raw)
        now = clock.now()
        if not auth_ok:
            status = "auth_failed"
        elif last_success is None or (
            now - last_success
        ).total_seconds() > STALE_AFTER_SECONDS:
            status = "stale"
        else:
            status = "ok"

        customers_block: dict[str, Any] = {
            "enabled": app_cfg.customer_enabled,
            "auth_ok": None,
            "last_full_sync_at": None,
        }
        if app_cfg.customer_enabled:
            customers_block["auth_ok"] = (
                None if cust_auth_raw is None else (cust_auth_raw != "0")
            )
            customers_block["last_full_sync_at"] = cust_last_full

        # Di mode sandbox, laporkan juga kesehatan sync produksi (DB terpisah)
        # supaya pemilik tahu data produksi tetap terkumpul.
        production_block: dict[str, Any] | None = None
        prod_db = getattr(request.app.state, "prod_db", None)
        if (
            app_cfg.env == "sandbox"
            and prod_db is not None
            and prod_db is not request.app.state.db
        ):
            try:
                pconn = prod_db.conn()
                p_auth = db.get_state(pconn, "auth_ok", "1", tenant_id=tenant) != "0"
                p_last_raw = db.get_state(
                    pconn, "last_success_at", tenant_id=tenant
                )
            except sqlite3.Error:
                p_auth, p_last_raw = True, None
            p_last = _parse_ts(p_last_raw)
            if not p_auth:
                p_status = "auth_failed"
            elif p_last is None or (
                now - p_last
            ).total_seconds() > STALE_AFTER_SECONDS:
                p_status = "stale"
            else:
                p_status = "ok"
            production_block = {
                "status": p_status,
                "auth_ok": p_auth,
                "last_success_at": p_last_raw,
            }

        return {
            "status": status,
            "auth_ok": auth_ok,
            "last_success_at": last_success_raw,
            "baseline_done": baseline_done,
            "version": __version__,
            "production_sync": production_block,
            "webhook": {
                "enabled": app_cfg.webhook_enabled,
                "last_received_at": last_webhook_at,
                "last_count": last_webhook_count,
            },
            "customers": customers_block,
        }

    # --- /meta -----------------------------------------------------------
    @app.get("/meta", dependencies=[Depends(require_api_key)])
    def meta(request: Request) -> Any:
        """Identitas lingkungan aktif untuk dashboard (bukan rahasia).

        Dashboard wajib memakai nilai ini untuk memilih kumpulan data lokal
        (sandbox vs production), bukan menebak dari ID lapangan.
        """
        app_cfg: Config = request.app.state.cfg
        try:
            conn = request.app.state.avm_db.conn()
            fields_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM fields WHERE tenant_id = ? "
                    "AND deleted_at IS NULL",
                    (app_cfg.tenant_id,),
                ).fetchone()[0]
            )
        except sqlite3.Error:
            fields_count = 0
        return {
            "env": app_cfg.env,
            "venue_id": app_cfg.avm_venue_id,
            "timezone": app_cfg.tz,
            "window_days": app_cfg.window_days,
            "booking_write_enabled": app_cfg.write_enabled,
            "field_write_enabled": app_cfg.avm_write_enabled,
            "payment_write_enabled": app_cfg.payment_write_enabled,
            "fields_count": fields_count,
        }

    # --- /fields ---------------------------------------------------------
    @app.get("/fields", dependencies=[Depends(require_api_key)])
    def fields(request: Request, detail: bool = Query(default=False)) -> Any:
        app_cfg: Config = request.app.state.cfg
        conn = request.app.state.avm_db.conn()
        rows = conn.execute(
            "SELECT field_id, name, sport, session_duration, open_time, close_time, "
            "description, base_price, strike_price, specific_prices, holiday_prices, "
            "special_notes, is_active, is_duplicate, is_web, field_type, "
            "field_mat_type, sport_ids, image_id, images, image_ids, managed_at "
            "FROM fields WHERE tenant_id = ? AND deleted_at IS NULL "
            "ORDER BY field_id",
            (app_cfg.tenant_id,),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            if detail:
                result.append(_field_detail_item(row, app_cfg.image_base_url))
            else:
                result.append(
                    {
                        "field_id": row["field_id"],
                        "name": row["name"],
                        "sport": row["sport"],
                        "session_duration": row["session_duration"],
                        "open_time": row["open_time"],
                        "close_time": row["close_time"],
                    }
                )
        return {"env": app_cfg.env, "fields": result}

    @app.get("/fields/{field_id}", dependencies=[Depends(require_api_key)])
    async def field_detail(
        field_id: int, request: Request, refresh: bool = Query(default=False)
    ) -> Any:
        """Detail satu lapangan.

        Bawaan membaca cache lokal (cepat). ``refresh=true`` mengambil detail
        segar dari AVM, dipakai saat Sinkron atau bila data mungkin berubah.
        """

        app_cfg: Config = request.app.state.cfg
        conn = request.app.state.avm_db.conn()
        row = conn.execute(
            "SELECT * FROM fields WHERE tenant_id = ? AND field_id = ? "
            "AND deleted_at IS NULL",
            (app_cfg.tenant_id, field_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "not_found", "message": "Lapangan tidak ditemukan."},
            )
        if refresh:
            if not app_cfg.avm_token_file:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "ayo_not_configured",
                        "message": "Token AVM belum dikonfigurasi.",
                    },
                )
            try:
                async with request.app.state.ayo_sem:
                    await db.run_blocking(
                        _fetch_field_detail_blocking,
                        app_cfg,
                        request.app.state.avm_db,
                        request.app.state.avm_write_lock,
                        field_id,
                    )
            except AyoError as exc:
                raise _avm_http_error(exc) from None
            row = conn.execute(
                "SELECT * FROM fields WHERE tenant_id = ? AND field_id = ? "
                "AND deleted_at IS NULL",
                (app_cfg.tenant_id, field_id),
            ).fetchone()
        return {
            "env": app_cfg.env,
            "fresh": refresh,
            "source": "avm" if refresh else "cache",
            "field": _field_detail_item(row, app_cfg.image_base_url),
        }

    # --- /fields/sync ----------------------------------------------------
    @app.post("/fields/sync", dependencies=[Depends(require_api_key)])
    async def fields_sync(
        request: Request, detail: bool = Query(default=False)
    ) -> Any:
        """Sinkronkan tabel ``fields`` lokal dari AVM ``field-list``.

        Dipakai tombol "Sinkron" di dashboard. Read-only terhadap AYO.
        ``detail=true`` juga mengambil ``specific_prices`` tiap lapangan.
        """
        app_cfg: Config = request.app.state.cfg
        if not app_cfg.avm_token_file:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "ayo_not_configured",
                    "message": "Token AVM belum dikonfigurasi.",
                },
            )
        conn = request.app.state.avm_db.conn()
        token_file = TokenFile(app_cfg.avm_token_file)
        client = AvmClient(
            base_url=app_cfg.avm_base_url,
            token_provider=token_file.read,
            timeout=app_cfg.http_timeout,
            user_id=app_cfg.user_id,
        )
        try:
            # Baca AVM ikut batas global 3 request AYO.
            async with request.app.state.ayo_sem:
                summary = await db.run_blocking(
                    sync_fields,
                    conn,
                    client,
                    app_cfg.avm_venue_id,
                    ts=clock.utc_iso(),
                    tenant_id=app_cfg.tenant_id,
                    lock=request.app.state.avm_write_lock,
                    with_detail=detail,
                )
        except AvmAuthError:
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "ayo_auth_failed",
                    "message": "Token AYO ditolak atau kedaluwarsa.",
                },
            ) from None
        except AvmAccessError:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "ayo_no_access",
                    "message": "Akun AYO tidak punya akses ke venue ini.",
                },
            ) from None
        except AvmError:
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "ayo_unavailable",
                    "message": "Gagal mengambil data lapangan dari AYO.",
                },
            ) from None
        except AyoError:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "ayo_token_missing",
                    "message": "Token AYO belum tersedia.",
                },
            ) from None
        finally:
            client.close()
        result: dict[str, Any] = {
            "synced": True,
            "created": summary["created"],
            "updated": summary["updated"],
            "deleted": summary.get("deleted", 0),
            "total": summary["total"],
            "at": clock.utc_iso(),
        }
        if detail:
            result["details"] = {
                "ok": summary.get("detail_ok", 0),
                "failed": summary.get("detail_failed", 0),
            }
        return result

    # --- /fields (tulis: create/update) ----------------------------------
    def _require_write(app_cfg: Config) -> None:
        if not app_cfg.avm_write_enabled:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "write_disabled",
                    "message": "Kelola lapangan dimatikan (AVM_WRITE_ENABLED=false).",
                },
            )

    def _require_schedule_write(app_cfg: Config) -> None:
        if not app_cfg.avm_schedule_write_enabled:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "schedule_write_disabled",
                    "message": (
                        "Tulis jadwal operasional dimatikan "
                        "(AVM_SCHEDULE_WRITE_ENABLED=false)."
                    ),
                },
            )

    @app.post("/fields", dependencies=[Depends(require_api_key)])
    async def create_field(request: Request) -> Any:
        app_cfg: Config = request.app.state.cfg
        _require_write(app_cfg)
        data, images = await _read_field_payload(request)
        field = build_field_payload(data, venue_id=app_cfg.avm_venue_id)
        extras = _field_extras(data, field, is_create=True)
        if not field["name"]:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Parameter 'name' wajib diisi."},
            )
        if not images and not field.get("image_ids"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "image_required",
                    "message": "Tambah lapangan butuh gambar (file 'image' atau 'image_id').",
                },
            )
        try:
            # Tulis AVM ikut batas global 3 request AYO.
            async with request.app.state.ayo_sem:
                body, summary, new_id = await db.run_blocking(
                    _save_field_blocking,
                    app_cfg,
                    request.app.state.avm_db,
                    request.app.state.avm_write_lock,
                    field,
                    images,
                    True,
                    extras,
                )
        except AyoError as exc:
            logger.warning(
                "AVM error create_field: %s: %s",
                type(exc).__name__,
                _avm_error_detail(exc),
            )
            raise _avm_http_error(exc) from None
        return {
            "saved": True,
            "action": "created",
            "field_id": new_id,
            "message": body.get("message"),
            "synced": summary is not None,
        }

    @app.patch("/fields/{field_id}", dependencies=[Depends(require_api_key)])
    async def update_field(field_id: int, request: Request) -> Any:
        app_cfg: Config = request.app.state.cfg
        _require_write(app_cfg)
        conn = request.app.state.avm_db.conn()
        row = conn.execute(
            "SELECT * FROM fields WHERE tenant_id = ? AND field_id = ? "
            "AND deleted_at IS NULL",
            (app_cfg.tenant_id, field_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "not_found", "message": "Lapangan tidak ditemukan."},
            )
        data, images = await _read_field_payload(request)
        field = build_field_payload(
            data,
            venue_id=app_cfg.avm_venue_id,
            field_id=field_id,
            base=_row_to_base(row),
        )
        extras = _field_extras(data, field, is_create=False)
        if not field["name"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'name' tidak boleh kosong.",
                },
            )
        if not images and not field.get("image_ids"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "image_required",
                    "message": "Lapangan belum punya gambar; sertakan file 'image' atau 'image_id'.",
                },
            )
        try:
            # Tulis AVM ikut batas global 3 request AYO.
            async with request.app.state.ayo_sem:
                body, summary, _ = await db.run_blocking(
                    _save_field_blocking,
                    app_cfg,
                    request.app.state.avm_db,
                    request.app.state.avm_write_lock,
                    field,
                    images,
                    False,
                    extras,
                )
        except AyoError as exc:
            logger.warning(
                "AVM error update_field: %s: %s",
                type(exc).__name__,
                _avm_error_detail(exc),
            )
            raise _avm_http_error(exc) from None
        return {
            "saved": True,
            "action": "updated",
            "field_id": field_id,
            "message": body.get("message"),
            "synced": summary is not None,
        }

    @app.delete("/fields/{field_id}", dependencies=[Depends(require_api_key)])
    async def delete_field(field_id: int, request: Request) -> Any:
        """Hapus permanen lapangan lewat AVM (``delete_field=true``)."""

        app_cfg: Config = request.app.state.cfg
        _require_write(app_cfg)
        conn = request.app.state.avm_db.conn()
        row = conn.execute(
            "SELECT * FROM fields WHERE tenant_id = ? AND field_id = ? "
            "AND deleted_at IS NULL",
            (app_cfg.tenant_id, field_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "not_found", "message": "Lapangan tidak ditemukan."},
            )
        field = build_field_payload(
            {},
            venue_id=app_cfg.avm_venue_id,
            field_id=field_id,
            base=_row_to_base(row),
        )
        field["delete_field"] = True
        try:
            async with request.app.state.ayo_sem:
                body, summary, _ = await db.run_blocking(
                    _save_field_blocking,
                    app_cfg,
                    request.app.state.avm_db,
                    request.app.state.avm_write_lock,
                    field,
                    [],
                    False,
                    None,
                )
                try:
                    marked = await db.run_blocking(
                        mark_field_deleted,
                        conn,
                        field_id,
                        tenant_id=app_cfg.tenant_id,
                        ts=clock.utc_iso(),
                        lock=request.app.state.avm_write_lock,
                    )
                except sqlite3.Error:
                    logger.warning(
                        "gagal menandai lapangan terhapus field_id=%s", field_id
                    )
                    marked = 0
        except AyoError as exc:
            logger.warning(
                "AVM error delete_field: %s: %s",
                type(exc).__name__,
                _avm_error_detail(exc),
            )
            raise _avm_http_error(exc) from None
        return {
            "deleted": True,
            "field_id": field_id,
            "message": body.get("message"),
            "synced": summary is not None,
            "local_marked": marked > 0,
        }

    # --- /operation-times (jadwal operasional venue) ----------------------
    @app.get("/operation-times", dependencies=[Depends(require_api_key)])
    async def get_operation_times(
        request: Request, refresh: bool = Query(default=False)
    ) -> Any:
        """Jadwal operasional venue dari cache; ``refresh=true`` menyegarkan."""

        app_cfg: Config = request.app.state.cfg
        provider = request.app.state.avm_db
        cached = read_operation_times_cache(
            provider.conn(), app_cfg.avm_venue_id, tenant_id=app_cfg.tenant_id
        )
        if not refresh and cached is not None:
            return {
                "env": app_cfg.env,
                "venue_id": app_cfg.avm_venue_id,
                "fresh": False,
                "updated_at": cached["updated_at"],
                "regular": cached["regular"],
                "specific": cached["specific"],
            }
        if not app_cfg.avm_token_file:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "ayo_not_configured",
                    "message": "Token AVM belum dikonfigurasi.",
                },
            )
        try:
            async with request.app.state.ayo_sem:
                data = await db.run_blocking(
                    _sync_operation_times_blocking,
                    app_cfg,
                    provider,
                    request.app.state.avm_write_lock,
                )
        except AyoError as exc:
            raise _avm_http_error(exc) from None
        return {
            "env": app_cfg.env,
            "venue_id": app_cfg.avm_venue_id,
            "fresh": True,
            "updated_at": clock.utc_iso(),
            "regular": data["regular"],
            "specific": data["specific"],
        }

    @app.post("/operation-times/sync", dependencies=[Depends(require_api_key)])
    async def sync_operation_times(request: Request) -> Any:
        """Tarik jadwal venue dari AVM lalu simpan ke cache lokal."""

        app_cfg: Config = request.app.state.cfg
        if not app_cfg.avm_token_file:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "ayo_not_configured",
                    "message": "Token AVM belum dikonfigurasi.",
                },
            )
        try:
            async with request.app.state.ayo_sem:
                data = await db.run_blocking(
                    _sync_operation_times_blocking,
                    app_cfg,
                    request.app.state.avm_db,
                    request.app.state.avm_write_lock,
                )
        except AyoError as exc:
            raise _avm_http_error(exc) from None
        logger.info("operation_times sync venue=%s", app_cfg.avm_venue_id)
        return {
            "synced": True,
            "at": clock.utc_iso(),
            "regular": data["regular"],
            "specific": data["specific"],
        }

    @app.post("/operation-times", dependencies=[Depends(require_api_key)])
    async def post_operation_times(request: Request) -> Any:
        """Simpan jadwal operasional venue (gerbang terpisah)."""

        app_cfg: Config = request.app.state.cfg
        _require_schedule_write(app_cfg)
        payload = await _read_json_object(request)
        schedule_type, operation_times, deleted_ids = _validate_operation_times(
            payload
        )
        body = {
            "type": schedule_type,
            "operation_times": operation_times,
            "deleted_ids": deleted_ids,
        }
        try:
            async with request.app.state.ayo_sem:
                response = await db.run_blocking(
                    _save_operation_times_blocking, app_cfg, body
                )
        except AyoError as exc:
            logger.warning(
                "AVM error save_operation_times: %s: %s",
                type(exc).__name__,
                _avm_error_detail(exc),
            )
            raise _avm_http_error(exc) from None

        regular: list[Any] = []
        specific: list[Any] = []
        cached = False
        try:
            async with request.app.state.ayo_sem:
                current = await db.run_blocking(
                    _sync_operation_times_blocking,
                    app_cfg,
                    request.app.state.avm_db,
                    request.app.state.avm_write_lock,
                )
            regular = current["regular"]
            specific = current["specific"]
            cached = True
        except AyoError:
            logger.warning("gagal menyegarkan cache operation-times setelah simpan")
        logger.info(
            "operation_times saved venue=%s type=%s cached=%s",
            app_cfg.avm_venue_id,
            schedule_type,
            cached,
        )
        return {
            "saved": True,
            "cached": cached,
            "message": response.get("message"),
            "type": schedule_type,
            "regular": regular,
            "specific": specific,
        }

    # --- /bookings (tulis lewat Open API resmi) ---------------------------
    @app.post("/bookings", dependencies=[Depends(require_api_key)])
    async def create_booking(request: Request) -> Any:
        """Buat reservasi AYO lewat ``create-reservation`` (gate AYO_WRITE_ENABLED)."""
        app_cfg: Config = request.app.state.cfg
        payload = await _read_json_object(request)
        # Validasi lebih dulu agar kunci memakai tanggal yang sudah dinormalisasi
        # (mis. " 2026-12-05 " vs "2026-12-05" tidak boleh jadi dua kunci).
        _require_booking_write(app_cfg, payload)
        values = _validate_booking_payload(payload)
        slot = _slot_lock(
            request.app.state,
            (app_cfg.tenant_id, values["field_id"], values["date"]),
        )
        async with slot:
            result = await _perform_create(
                app_cfg,
                request.app.state.db,
                request.app.state.write_lock,
                payload,
                field_db=request.app.state.avm_db,
                sem=request.app.state.ayo_sem,
            )
            # Segarkan masih di dalam kunci: permintaan kedua untuk lapangan dan
            # tanggal yang sama harus melihat booking pertama di DB lokal.
            result["refreshed"] = (
                False
                if result.get("duplicate")
                else await _refresh_booking_day(request, result.get("date"))
            )
        return result

    @app.post(
        "/bookings/{order_detail_id}/cancel", dependencies=[Depends(require_api_key)]
    )
    async def cancel_booking(order_detail_id: int, request: Request) -> Any:
        """Batalkan reservasi AYO lewat ``cancel-reservation``."""
        app_cfg: Config = request.app.state.cfg
        payload = await _read_json_object(request)
        _require_booking_write(app_cfg, payload)
        body = await _call_cancel(
            app_cfg, order_detail_id, sem=request.app.state.ayo_sem
        )
        result = _cancel_result(order_detail_id, body)
        audit_ref = _source_ref(payload) or f"cancel:{order_detail_id}"
        original = request.app.state.db.conn().execute(
            "SELECT order_ref FROM booking_writes WHERE tenant_id = ? "
            "AND order_detail_id = ? AND action IN ('created', 'replaced') "
            "ORDER BY created_at LIMIT 1",
            (app_cfg.tenant_id, order_detail_id),
        ).fetchone()
        await db.run_blocking(
            _record_booking_write,
            request.app.state.db,
            request.app.state.write_lock,
            tenant_id=app_cfg.tenant_id,
            source_ref=audit_ref,
            action="cancelled",
            order_detail_id=order_detail_id,
            booking_id=result["booking_id"],
            field_id=None,
            booking_date=None,
            start_time=None,
            end_time=None,
            customer=None,
            status=_as_str(_data_of(body).get("status")),
            raw=json.dumps(_without_secrets(body), ensure_ascii=False),
            order_ref=original["order_ref"] if original is not None else None,
        )
        # Tanggal tidak ada di respons cancel; cari baris lokalnya bila ada.
        local = request.app.state.db.conn().execute(
            "SELECT booking_date FROM bookings WHERE tenant_id = ? "
            "AND source = 'reservation' AND booking_id = ?",
            (app_cfg.tenant_id, order_detail_id),
        ).fetchone()
        slot = await db.run_blocking(
            _payment_slot_amount,
            request.app.state.db,
            app_cfg.tenant_id,
            order_detail_id,
        )
        return {
            "saved": True,
            "action": "cancelled",
            "order_detail_id": order_detail_id,
            "booking_id": result["booking_id"],
            "payment_link_id": slot["payment_link_id"] if slot is not None else None,
            "refund_amount": slot["amount"] if slot is not None else None,
            "message": result["message"],
            "refreshed": await _refresh_booking_day(
                request, local["booking_date"] if local is not None else None
            ),
        }

    @app.post(
        "/bookings/cancel-order", dependencies=[Depends(require_api_key)]
    )
    async def cancel_order(request: Request) -> Any:
        """Batalkan beberapa slot (satu order) sekaligus.

        Body: ``order_detail_ids`` (daftar) atau ``order_ref``, lalu
        ``"confirm": true``. Untuk tiap slot, respons memuat ``refund_amount``
        (nominal slot dari peta payment link) sebagai acuan refund manual.
        """

        app_cfg: Config = request.app.state.cfg
        payload = await _read_json_object(request)
        _require_booking_write(app_cfg, payload)

        raw_ids = payload.get("order_detail_ids")
        order_ref_raw = payload.get("order_ref")
        order_ref: str | None = None
        if order_ref_raw is not None:
            if not isinstance(order_ref_raw, str) or not order_ref_raw.strip():
                raise _invalid_parameter("Parameter 'order_ref' harus teks.")
            order_ref = order_ref_raw.strip()

        ids: list[int] = []
        if raw_ids is not None:
            if not isinstance(raw_ids, list) or not raw_ids:
                raise _invalid_parameter(
                    "Parameter 'order_detail_ids' harus daftar slot."
                )
            for value in raw_ids:
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < 1
                ):
                    raise _invalid_parameter(
                        "Parameter 'order_detail_ids' harus bilangan bulat positif."
                    )
                ids.append(value)
            ids = list(dict.fromkeys(ids))
        elif order_ref:
            ids = await db.run_blocking(
                _booking_order_slots,
                request.app.state.db,
                app_cfg.tenant_id,
                order_ref,
            )
        if not ids:
            raise _invalid_parameter(
                "Isi 'order_detail_ids' atau 'order_ref' dengan slot aktif."
            )

        cancelled: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        refund_total = 0
        for oid in ids:
            try:
                body = await _call_cancel(
                    app_cfg, oid, sem=request.app.state.ayo_sem
                )
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                failed.append(
                    {
                        "order_detail_id": oid,
                        "code": detail.get("code"),
                        "message": detail.get("message"),
                    }
                )
                continue
            result = _cancel_result(oid, body)
            slot = await db.run_blocking(
                _payment_slot_amount,
                request.app.state.db,
                app_cfg.tenant_id,
                oid,
            )
            refund = (
                slot["amount"]
                if slot is not None and isinstance(slot["amount"], int)
                else None
            )
            if refund:
                refund_total += refund
            await db.run_blocking(
                _record_booking_write,
                request.app.state.db,
                request.app.state.write_lock,
                tenant_id=app_cfg.tenant_id,
                source_ref=f"cancel-order:{order_ref or 'ids'}:{oid}",
                action="cancelled",
                order_detail_id=oid,
                booking_id=result["booking_id"],
                field_id=None,
                booking_date=None,
                start_time=None,
                end_time=None,
                customer=None,
                status=_as_str(_data_of(body).get("status")),
                raw=json.dumps(_without_secrets(body), ensure_ascii=False),
                order_ref=order_ref,
            )
            cancelled.append(
                {
                    "order_detail_id": oid,
                    "booking_id": result["booking_id"],
                    "payment_link_id": (
                        slot["payment_link_id"] if slot is not None else None
                    ),
                    "refund_amount": refund,
                    "message": result["message"],
                }
            )
        return {
            "saved": True,
            "action": "cancelled",
            "order_ref": order_ref,
            "cancelled": cancelled,
            "failed": failed,
            "cancelled_count": len(cancelled),
            "failed_count": len(failed),
            "refund_total": refund_total,
        }

    @app.post(
        "/bookings/{order_detail_id}/replace", dependencies=[Depends(require_api_key)]
    )
    async def replace_booking(order_detail_id: int, request: Request) -> Any:
        """Ubah booking = batal lalu buat ulang (replace)."""
        app_cfg: Config = request.app.state.cfg
        payload = await _read_json_object(request)
        # Validasi + cek bentrok sebelum membatalkan apa pun.
        _require_booking_write(app_cfg, payload)
        values = _validate_booking_payload(payload)
        conn = request.app.state.db.conn()
        _require_field(
            _field_connections(request.app.state.db, request.app.state.avm_db),
            app_cfg.tenant_id,
            values["field_id"],
        )
        slot = _slot_lock(
            request.app.state,
            (app_cfg.tenant_id, values["field_id"], values["date"]),
        )
        async with slot:
            if _slot_conflict(
                conn,
                app_cfg.tenant_id,
                day=values["date"],
                field_id=values["field_id"],
                start=values["start_time"],
                end=values["end_time"],
                exclude_order_detail_id=order_detail_id,
                free_statuses=app_cfg.free_statuses,
            ):
                raise HTTPException(
                    status_code=409,
                    detail={"code": "slot_taken", "message": "Slot sudah terisi."},
                )
            cancel_body = await _call_cancel(
                app_cfg, order_detail_id, sem=request.app.state.ayo_sem
            )
            created = await _perform_create(
                app_cfg,
                request.app.state.db,
                request.app.state.write_lock,
                payload,
                field_db=request.app.state.avm_db,
                replace_order_detail_id=order_detail_id,
                audit_action="replaced",
                sem=request.app.state.ayo_sem,
            )
            # Segarkan di dalam kunci agar pemesanan berikutnya untuk lapangan
            # dan tanggal yang sama melihat kondisi terbaru.
            refreshed = await _refresh_booking_day(request, created.get("date"))
        return {
            "saved": True,
            "action": "replaced",
            "cancelled": _cancel_result(order_detail_id, cancel_body),
            "created": created,
            "duplicate": False,
            "refreshed": refreshed,
        }

    # --- /payment-links (baca + single link, M9) --------------------------
    @app.get("/payment-links", dependencies=[Depends(require_api_key)])
    async def payment_links(
        request: Request,
        start_date: str | None = Query(default=None),
        end_date: str | None = Query(default=None),
        status: str = Query(default="all"),
        start_from: int = Query(default=0, ge=0),
        limit: int = Query(default=10, ge=1, le=50),
        is_recurring_schedule: int = Query(default=0, ge=0, le=1),
    ) -> Any:
        """Daftar payment link venue (baca saja, endpoint internal AYO)."""

        app_cfg: Config = request.app.state.cfg
        _require_payment_read(app_cfg)
        today = clock.venue_today().isoformat()
        start = _parse_date((start_date or today).strip(), "start_date").isoformat()
        end = _parse_date((end_date or today).strip(), "end_date").isoformat()
        if start > end:
            raise _invalid_parameter(
                "Parameter 'start_date' tidak boleh setelah 'end_date'."
            )
        status_value = status.strip() or "all"
        if not re.fullmatch(r"[A-Za-z_]{1,32}", status_value):
            raise _invalid_parameter("Parameter 'status' tidak valid.")
        try:
            async with request.app.state.ayo_sem:
                items = await db.run_blocking(
                    _payment_list_blocking,
                    app_cfg,
                    start,
                    end,
                    status_value,
                    start_from,
                    limit,
                    is_recurring_schedule,
                )
        except AyoError as exc:
            raise _payment_http_error(exc) from None
        await db.run_blocking(
            _sync_payment_link_statuses,
            request.app.state.db,
            request.app.state.write_lock,
            app_cfg.tenant_id,
            items,
        )
        return {
            "env": app_cfg.env,
            "timezone": app_cfg.tz,
            "start_date": start,
            "end_date": end,
            "status": status_value,
            "start_from": start_from,
            "limit": limit,
            "count": len(items),
            "links": [
                _payment_link_item(
                    item,
                    expose_contact=app_cfg.expose_customer_contact,
                    venue_tz=app_cfg.tz,
                )
                for item in items
            ],
        }

    @app.get(
        "/payment-links/recommended-price",
        dependencies=[Depends(require_api_key)],
    )
    async def payment_recommended_price(
        request: Request,
        reservation_time_id: int = Query(ge=1),
        is_recurring_schedule: int = Query(default=0, ge=0, le=1),
    ) -> Any:
        """Harga rekomendasi AYO untuk satu slot (nominal default link)."""

        app_cfg: Config = request.app.state.cfg
        _require_payment_read(app_cfg)
        try:
            async with request.app.state.ayo_sem:
                data = await db.run_blocking(
                    _payment_recommended_blocking,
                    app_cfg,
                    reservation_time_id,
                    is_recurring_schedule,
                )
        except AyoError as exc:
            raise _payment_http_error(exc) from None
        return {
            "env": app_cfg.env,
            "reservation_time_id": reservation_time_id,
            **data,
            "timezone": app_cfg.tz,
        }

    @app.get(
        "/payment-links/expiry-options",
        dependencies=[Depends(require_api_key)],
    )
    async def payment_expiry_options(request: Request) -> Any:
        """Opsi masa berlaku link (jam), diurutkan dari yang terpendek."""

        app_cfg: Config = request.app.state.cfg
        _require_payment_read(app_cfg)
        try:
            async with request.app.state.ayo_sem:
                options = await db.run_blocking(_payment_expiry_blocking, app_cfg)
        except AyoError as exc:
            raise _payment_http_error(exc) from None
        options.sort(
            key=lambda item: item.get("value")
            if isinstance(item.get("value"), int)
            and not isinstance(item.get("value"), bool)
            else 0
        )
        return {"env": app_cfg.env, "timezone": app_cfg.tz, "options": options}

    @app.get("/payment-links/tnc", dependencies=[Depends(require_api_key)])
    async def payment_tnc(request: Request) -> Any:
        """Status persetujuan TnC payment link venue."""

        app_cfg: Config = request.app.state.cfg
        _require_payment_read(app_cfg)
        try:
            async with request.app.state.ayo_sem:
                value = await db.run_blocking(_payment_tnc_blocking, app_cfg)
        except AyoError as exc:
            raise _payment_http_error(exc) from None
        return {
            "env": app_cfg.env,
            "timezone": app_cfg.tz,
            "data": value,
            "approved": value == 1,
        }

    @app.post("/payment-links", dependencies=[Depends(require_api_key)])
    async def create_payment_link(request: Request) -> Any:
        """Buat **single** payment link untuk reservasi yang sudah ada.

        Nominal default diambil dari harga rekomendasi AYO, bukan
        ``total_price`` lokal. Tidak membuat/membatalkan reservasi.
        """

        app_cfg: Config = request.app.state.cfg
        payload = await _read_json_object(request)
        _require_payment_write(app_cfg, payload)
        values = _validate_payment_create(payload)
        source_ref = values["source_ref"]

        existing = await db.run_blocking(
            _payment_link_by_source,
            request.app.state.db,
            app_cfg.tenant_id,
            source_ref,
        )
        if existing is not None:
            return {
                "saved": True,
                "action": "created",
                "duplicate": True,
                "payment_link_id": existing["payment_link_id"],
                "reservation_time_id": existing["reservation_time_id"],
                "amount": existing["amount"],
                "expired_in": existing["expired_in"],
                "expired_date": existing["expired_date"],
                "status": existing["status"],
                "source_ref": existing["source_ref"],
                "booking_date": existing["booking_date"],
            }

        amount = values["amount"]
        amount_source = "explicit"
        if amount is None:
            try:
                async with request.app.state.ayo_sem:
                    recommended = await db.run_blocking(
                        _payment_recommended_blocking,
                        app_cfg,
                        values["reservation_time_id"],
                        0,
                    )
            except AyoError as exc:
                raise _payment_http_error(exc) from None
            field_price = recommended.get("field_price")
            price = (
                field_price.get("price")
                if isinstance(field_price, dict)
                else None
            )
            if (
                isinstance(price, bool)
                or not isinstance(price, int)
                or price <= 0
            ):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "recommended_price_unavailable",
                        "message": (
                            "Harga rekomendasi AYO tidak tersedia; "
                            "isi 'amount' secara eksplisit."
                        ),
                    },
                )
            amount = price
            amount_source = "recommended"

        try:
            async with request.app.state.ayo_sem:
                result = await db.run_blocking(
                    _payment_create_blocking,
                    app_cfg,
                    values["reservation_time_id"],
                    amount,
                    values["expired_in"],
                    values["is_dp"],
                    values["note"],
                )
        except AyoError as exc:
            raise _payment_http_error(exc) from None

        data = result["data"]
        payment_link_id = data.get("payment_link_id")
        if isinstance(payment_link_id, bool) or not isinstance(
            payment_link_id, int
        ):
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "ayo_invalid_response",
                    "message": "AYO tidak mengembalikan payment_link_id.",
                },
            )

        booking_hint = await db.run_blocking(
            _payment_booking_hint,
            request.app.state.db,
            app_cfg.tenant_id,
            values["reservation_time_id"],
        )
        booking_date = values["booking_date"] or (
            booking_hint["booking_date"] if booking_hint is not None else None
        )
        # AYO mengembalikan waktu WIB; simpan mentah di audit, tampilkan WITA.
        expired_date_ayo = data.get("expired_date")
        expired_date = _ayo_payment_time_to_venue(expired_date_ayo, app_cfg.tz)
        audit_raw = json.dumps(
            {
                "reservation_time_id": values["reservation_time_id"],
                "amount": amount,
                "amount_source": amount_source,
                "expired_in": values["expired_in"],
                "is_dp": values["is_dp"],
                "note": values["note"],
                "source_ref": source_ref,
                "payment_link_type": SINGLE_LINK_TYPE,
                "payment_link_id": payment_link_id,
                "expired_date": expired_date_ayo,
            },
            ensure_ascii=False,
        )
        await db.run_blocking(
            _record_payment_link,
            request.app.state.db,
            request.app.state.write_lock,
            tenant_id=app_cfg.tenant_id,
            payment_link_id=payment_link_id,
            reservation_time_id=values["reservation_time_id"],
            source_ref=source_ref,
            amount=amount,
            expired_in=values["expired_in"],
            status="CREATED",
            expired_date=(
                expired_date_ayo if isinstance(expired_date_ayo, str) else None
            ),
            booking_date=booking_date,
            raw=audit_raw,
        )
        return {
            "saved": True,
            "action": "created",
            "duplicate": False,
            "payment_link_id": payment_link_id,
            "reservation_time_id": values["reservation_time_id"],
            "venue_id": data.get("venue_id"),
            "amount": amount,
            "amount_source": amount_source,
            "expired_in": values["expired_in"],
            "expired_date": expired_date,
            "timezone": app_cfg.tz,
            "is_dp": values["is_dp"],
            "payment_link_type": SINGLE_LINK_TYPE,
            "status": "CREATED",
            "source_ref": source_ref,
            "booking_date": booking_date,
            "message": result["body"].get("message"),
        }

    @app.post(
        "/payment-links/multiple", dependencies=[Depends(require_api_key)]
    )
    async def create_payment_link_multiple(request: Request) -> Any:
        """Buat **multiple** payment link untuk beberapa slot sekaligus.

        Body: ``reservation_time_ids`` (minimal 2), ``expired_in``,
        ``payment_link_name``, ``is_dp``, ``source_ref``, ``confirm``.
        Harga tiap slot diambil dari ``get-recommended-price``; ``reservation_id``
        diambil dari detail reservasi AYO.
        """

        app_cfg: Config = request.app.state.cfg
        payload = await _read_json_object(request)
        _require_payment_write(app_cfg, payload)
        values = _validate_payment_multiple(payload)
        source_ref = values["source_ref"]

        existing = await db.run_blocking(
            _payment_link_by_source,
            request.app.state.db,
            app_cfg.tenant_id,
            source_ref,
        )
        if existing is not None:
            stored_slots = await db.run_blocking(
                _payment_slots_for_link,
                request.app.state.db,
                app_cfg.tenant_id,
                existing["payment_link_id"],
            )
            return {
                "saved": True,
                "action": "created",
                "duplicate": True,
                "is_multiple": True,
                "payment_link_id": existing["payment_link_id"],
                "reservation_time_ids": [
                    row["reservation_time_id"] for row in stored_slots
                ],
                "amount": existing["amount"],
                "expired_in": existing["expired_in"],
                "expired_date": _ayo_payment_time_to_venue(
                    existing["expired_date"], app_cfg.tz
                ),
                "status": existing["status"],
                "source_ref": existing["source_ref"],
                "timezone": app_cfg.tz,
            }

        try:
            async with request.app.state.ayo_sem:
                result = await db.run_blocking(
                    _payment_multiple_blocking,
                    app_cfg,
                    values["reservation_time_ids"],
                    values["expired_in"],
                    values["is_dp"],
                    values["payment_link_name"],
                    values["amounts"],
                )
        except AyoError as exc:
            raise _payment_http_error(exc) from None

        data = result["data"]
        payment_link_id = data.get("payment_link_id")
        if isinstance(payment_link_id, bool) or not isinstance(
            payment_link_id, int
        ):
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "ayo_invalid_response",
                    "message": "AYO tidak mengembalikan payment_link_id.",
                },
            )

        expired_date_ayo = data.get("expired_date")
        expired_date = _ayo_payment_time_to_venue(expired_date_ayo, app_cfg.tz)
        audit_raw = json.dumps(
            {
                "is_multiple": True,
                "payment_link_id": payment_link_id,
                "expired_date": expired_date_ayo,
                "reservation_time_ids": values["reservation_time_ids"],
                "amount": result["total_amount"],
                "payment_link_name": values["payment_link_name"],
                "source_ref": source_ref,
            },
            ensure_ascii=False,
        )
        await db.run_blocking(
            _record_payment_link,
            request.app.state.db,
            request.app.state.write_lock,
            tenant_id=app_cfg.tenant_id,
            payment_link_id=payment_link_id,
            reservation_time_id=None,
            source_ref=source_ref,
            amount=result["total_amount"],
            expired_in=values["expired_in"],
            status="CREATED",
            expired_date=(
                expired_date_ayo if isinstance(expired_date_ayo, str) else None
            ),
            booking_date=None,
            raw=audit_raw,
        )
        await db.run_blocking(
            _record_payment_link_slots,
            request.app.state.db,
            request.app.state.write_lock,
            tenant_id=app_cfg.tenant_id,
            payment_link_id=payment_link_id,
            reservations=result["reservations"],
        )
        return {
            "saved": True,
            "action": "created",
            "duplicate": False,
            "is_multiple": True,
            "payment_link_id": payment_link_id,
            "reservation_time_ids": values["reservation_time_ids"],
            "amount": result["total_amount"],
            "amount_source": result["amount_source"],
            "expired_in": values["expired_in"],
            "expired_date": expired_date,
            "timezone": app_cfg.tz,
            "is_dp": values["is_dp"],
            "payment_link_type": MULTIPLE_LINK_TYPE,
            "status": "CREATED",
            "source_ref": source_ref,
            "total_slots": len(values["reservation_time_ids"]),
            "message": result["body"].get("message"),
        }

    # --- /schedule -------------------------------------------------------
    @app.get("/schedule", dependencies=[Depends(require_api_key)])
    @app.get("/schedule/", dependencies=[Depends(require_api_key)], include_in_schema=False)
    def schedule(
        request: Request,
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        field_id: list[int] | None = Query(default=None),
        include_removed: bool = Query(default=False),
    ) -> Any:
        cfg_now: Config = request.app.state.cfg
        conn = request.app.state.db.conn()
        today = clock.venue_today()
        d_from = _parse_date(from_, "from") if from_ else today
        d_to = _parse_date(to, "to") if to else d_from + timedelta(days=cfg_now.window_days - 1)
        if d_to < d_from:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Parameter 'to' mendahului 'from'."},
            )
        if (d_to - d_from).days + 1 > 62:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Rentang maksimal 62 hari."},
            )

        sql = (
            "SELECT source, booking_id, booking_date, field_id, start_time, end_time, "
            "customer, customer_id, status, price, payment_method, payment_rule, addons, "
            "created_at, updated_at, removed_at FROM bookings "
            "WHERE tenant_id = ? AND booking_date >= ? AND booking_date <= ?"
        )
        params: list[Any] = [cfg_now.tenant_id, d_from.isoformat(), d_to.isoformat()]
        if field_id:
            placeholders = ",".join("?" * len(field_id))
            sql += f" AND field_id IN ({placeholders})"
            params.extend(field_id)
        if not include_removed:
            sql += " AND removed_at IS NULL"
        sql += " ORDER BY booking_date, start_time, field_id"

        field_names = {
            row["field_id"]: row["name"]
            for row in conn.execute(
                "SELECT field_id, name FROM fields WHERE tenant_id = ?",
                (cfg_now.tenant_id,),
            )
        }
        bookings = []
        for row in conn.execute(sql, params):
            item: dict[str, Any] = {
                "source": row["source"],
                "booking_id": row["booking_id"],
                "date": row["booking_date"],
                "field_id": row["field_id"],
                "field_name": field_names.get(row["field_id"], ""),
                "start_time": row["start_time"],
                "end_time": row["end_time"],
            }
            if cfg_now.expose_customer:
                item["customer_id"] = row["customer_id"]
                item["customer"] = row["customer"]
            item.update(
                {
                    "status": row["status"],
                    "price": row["price"],
                    "payment_method": row["payment_method"],
                    "payment_rule": row["payment_rule"],
                    "addons": row["addons"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                    "removed": row["removed_at"] is not None,
                }
            )
            bookings.append(item)

        return {
            "from": d_from.isoformat(),
            "to": d_to.isoformat(),
            "count": len(bookings),
            "bookings": bookings,
        }

    # --- /changes --------------------------------------------------------
    @app.get("/changes", dependencies=[Depends(require_api_key)])
    def changes(
        request: Request,
        since: int = Query(default=0, ge=0),
        limit: int = Query(default=500, ge=1, le=1000),
    ) -> Any:
        conn = request.app.state.db.conn()
        app_cfg: Config = request.app.state.cfg
        tenant = app_cfg.tenant_id
        rows = conn.execute(
            "SELECT id, ts, event, source, booking_id, booking_date, field_id, "
            "start_time, end_time, status FROM booking_events "
            "WHERE tenant_id = ? AND id > ? ORDER BY id LIMIT ?",
            (tenant, since, limit),
        ).fetchall()
        events = [
            {
                "id": row["id"],
                "ts": row["ts"],
                "event": row["event"],
                "source": row["source"],
                "booking_id": row["booking_id"],
                "date": row["booking_date"],
                "field_id": row["field_id"],
                "start_time": row["start_time"],
                "end_time": row["end_time"],
                "status": row["status"],
            }
            for row in rows
        ]
        next_since = events[-1]["id"] if events else since
        latest_row = conn.execute(
            "SELECT MAX(id) AS m FROM booking_events WHERE tenant_id = ?",
            (tenant,),
        ).fetchone()
        latest_event_id = latest_row["m"] or 0
        has_more = (
            conn.execute(
                "SELECT 1 FROM booking_events WHERE tenant_id = ? AND id > ? LIMIT 1",
                (tenant, next_since),
            ).fetchone()
            is not None
        )
        return {
            "events": events,
            "next_since": next_since,
            "latest_event_id": latest_event_id,
            "has_more": has_more,
        }

    # --- /schedule/availability (M4) -------------------------------------
    def _validate_time(value: str) -> int:
        minutes = parse_hhmm(value)
        if minutes is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'time' harus berformat HH:MM.",
                },
            )
        return minutes

    def _validate_window(day: date_cls, request: Request) -> None:
        app_cfg: Config = request.app.state.cfg
        limit = clock.venue_today() + timedelta(days=app_cfg.window_days - 1)
        if day > limit:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "date_out_of_window",
                    "message": "Tanggal melebihi jendela data yang tersedia.",
                },
            )

    def _data_age_seconds(avail: AvailabilityService, date: str, now: datetime) -> int | None:
        age = avail.age_seconds(date, now)
        return None if age is None else int(age)

    @app.get("/schedule/availability", dependencies=[Depends(require_api_key)])
    async def availability(
        request: Request,
        date: str = Query(...),
        time: str = Query(...),
        duration: int | None = Query(default=None, ge=15, le=480),
        field_id: list[int] | None = Query(default=None),
    ) -> Any:
        avail: AvailabilityService = request.app.state.avail
        day = _parse_date(date, "date")
        _validate_time(time)
        _validate_window(day, request)

        source = await avail.ensure_fresh(day.isoformat())
        now = clock.now()

        def _work() -> tuple[int | None, list[dict[str, object]], int]:
            age = _data_age_seconds(avail, day.isoformat(), now)
            fields = avail.compute(day.isoformat(), time, duration, field_id, age)
            return age, fields, (duration or avail.default_duration(field_id))

        age, fields, duration_minutes = await db.run_blocking(
            _work, lock=avail.db_lock
        )
        return {
            "date": day.isoformat(),
            "time": time,
            "duration_minutes": duration_minutes,
            "checked_at": clock.utc_iso(now),
            "data_age_seconds": age,
            "data_source": source,
            "fields": fields,
        }

    @app.get("/schedule/availability/day", dependencies=[Depends(require_api_key)])
    async def availability_day(
        request: Request,
        date: str = Query(...),
        duration: int | None = Query(default=None, ge=15, le=480),
        field_id: list[int] | None = Query(default=None),
    ) -> Any:
        avail: AvailabilityService = request.app.state.avail
        day = _parse_date(date, "date")
        _validate_window(day, request)

        source = await avail.ensure_fresh(day.isoformat())
        now = clock.now()

        def _work() -> tuple[int | None, list[dict[str, object]]]:
            age = _data_age_seconds(avail, day.isoformat(), now)
            fields = avail.compute_day(day.isoformat(), duration, field_id, age)
            return age, fields

        age, fields = await db.run_blocking(_work, lock=avail.db_lock)

        def _hours() -> tuple[list[tuple[int, int]] | None, str | None]:
            return avail.day_hours(day.isoformat())

        ranges, schedule_updated_at = await db.run_blocking(_hours, lock=avail.db_lock)
        body: dict[str, Any] = {
            "date": day.isoformat(),
            "data_age_seconds": age,
            "data_source": source,
            "fields": fields,
        }
        # Jam efektif per tanggal dari cache operation-times (bila tersedia)
        # agar dashboard tidak perlu menebak dari satu nilai /fields.
        if ranges is not None:
            body["schedule_source"] = "operation_times"
            body["schedule_updated_at"] = schedule_updated_at
            body["hours"] = [
                {
                    "open": minutes_to_hhmm(open_min),
                    "close": minutes_to_hhmm(close_min),
                }
                for open_min, close_min in ranges
            ]
        else:
            body["schedule_source"] = "fields"
        return body

    # --- /customer (mode turunan; fitur AYO_CUSTOMER dimatikan) ----------
    @app.get("/customer", dependencies=[Depends(require_api_key)])
    def customer(
        request: Request,
        q: str | None = Query(default=None),
        type: str = Query(default="all"),
        include_deleted: bool = Query(default=False),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        updated_since: str | None = Query(default=None),
        sort: str = Query(default="latest"),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> Any:
        cfg_now: Config = request.app.state.cfg
        if not cfg_now.expose_customer:
            raise HTTPException(
                status_code=403,
                detail={"code": "feature_disabled", "message": "Fitur daftar pelanggan dimatikan."},
            )
        if type not in ("all", "account", "guest"):
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Parameter 'type' tidak dikenal."},
            )
        if sort not in ("latest", "name"):
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Parameter 'sort' tidak dikenal."},
            )
        if q is not None and len(q.strip()) < 2:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Parameter 'q' minimal 2 karakter."},
            )

        d_from = _parse_date(from_, "from") if from_ else None
        d_to = _parse_date(to, "to") if to else None
        conn = request.app.state.db.conn()
        items = _collect_customers(
            conn,
            cfg_now,
            d_from=d_from.isoformat() if d_from else None,
            d_to=d_to.isoformat() if d_to else None,
            include_deleted=include_deleted,
        )

        if type != "all":
            items = [item for item in items if item["type"] == type]
        if q:
            needle = q.strip().lower()
            items = [item for item in items if _customer_matches(item, needle, cfg_now)]
        if updated_since:
            items = [item for item in items if item["_updated"] > updated_since]

        if sort == "name":
            items.sort(key=lambda item: (item["name"].lower(), item["customer_id"]))
        else:
            items.sort(key=lambda item: (item["_latest"], item["name"].lower()), reverse=True)

        total = len(items)
        page = items[offset : offset + limit]
        customers = [{k: v for k, v in item.items() if not k.startswith("_")} for item in page]
        return {
            "total": total,
            "count": len(customers),
            "limit": limit,
            "offset": offset,
            "customers": customers,
        }

    # --- CRM pelanggan (P1, baca lokal) ---------------------------------
    register_crm_routes(app, require_api_key)

    # --- webhook AYO (Notify Booking; autentikasi sendiri) ----------------
    register_webhook_routes(app)

    return app


def _normalize_name(name: str) -> str:
    return " ".join(name.split()).lower()


def _customer_matches(item: dict[str, Any], needle: str, cfg: Config) -> bool:
    if needle in item["name"].lower():
        return True
    username = item.get("username") or ""
    if needle in username.lower():
        return True
    if cfg.expose_customer_contact:
        for field in ("phone", "email"):
            if needle in (item.get(field) or "").lower():
                return True
    return False


def _collect_customers(
    conn: sqlite3.Connection,
    cfg: Config,
    *,
    d_from: str | None,
    d_to: str | None,
    include_deleted: bool,
) -> list[dict[str, Any]]:
    """Gabungan (a) akun dari tabel customers, (b) akun dari booking, (c) tamu."""
    sql = (
        "SELECT customer_id, customer, booking_date, source, removed_at, "
        "updated_at, created_at FROM bookings WHERE tenant_id = ?"
    )
    params: list[Any] = [cfg.tenant_id]
    if d_from and d_to:
        sql += " AND booking_date >= ? AND booking_date <= ?"
        params.extend([d_from, d_to])

    accounts: dict[int, dict[str, Any]] = {}
    guests: dict[str, dict[str, Any]] = {}

    for row in conn.execute(sql, params):
        customer_id = row["customer_id"]
        if customer_id > 0:
            key = customer_id
            bucket: dict[Any, dict[str, Any]] = accounts
        else:
            key = _normalize_name(row["customer"])
            bucket = guests
        entry = bucket.get(key)
        if entry is None:
            entry = {
                "customer_id": customer_id,
                "name": row["customer"],
                "slot_count": 0,
                "active_slot_count": 0,
                "first": None,
                "last": None,
                "sources": set(),
                "latest_ts": "",
                "updated": "",
            }
            bucket[key] = entry
        entry["slot_count"] += 1
        if row["removed_at"] is None:
            entry["active_slot_count"] += 1
        day = row["booking_date"]
        if entry["first"] is None or day < entry["first"]:
            entry["first"] = day
        if entry["last"] is None or day > entry["last"]:
            entry["last"] = day
        entry["sources"].add(row["source"])
        ts = row["updated_at"] or row["created_at"] or ""
        if ts >= entry["latest_ts"]:
            entry["latest_ts"] = ts
            if row["customer"]:
                entry["name"] = row["customer"]
        if (row["updated_at"] or "") > entry["updated"]:
            entry["updated"] = row["updated_at"] or ""

    profiles: dict[int, sqlite3.Row] = {}
    for row in conn.execute(
        "SELECT * FROM customers WHERE tenant_id = ?", (cfg.tenant_id,)
    ):
        if row["removed_at"] is None:
            profiles[row["customer_id"]] = row

    items: list[dict[str, Any]] = []
    for customer_id, entry in accounts.items():
        profile = profiles.get(customer_id)
        if profile is not None and profile["is_deleted_account"] and not include_deleted:
            continue
        item: dict[str, Any] = {
            "customer_id": customer_id,
            "type": "account",
            "name": (profile["name"] if profile is not None and profile["name"] else entry["name"]),
            "slot_count": entry["slot_count"],
            "active_slot_count": entry["active_slot_count"],
            "first_booking_date": entry["first"],
            "last_booking_date": entry["last"],
            "sources": sorted(entry["sources"]),
        }
        if profile is not None:
            item.update(
                {
                    "first_name": profile["first_name"],
                    "username": profile["username"],
                    "total_booking_success": profile["total_booking_success"],
                    "total_booking_cancelled": profile["total_booking_cancelled"],
                    "ayo_latest_booking_date": profile["latest_booking_date"],
                    "deleted": bool(profile["is_deleted_account"]),
                    "profile_updated_at": profile["updated_at"],
                }
            )
            if cfg.expose_customer_contact:
                item["phone"] = profile["phone"]
                item["email"] = profile["email"]
            entry_updated = profile["updated_at"] or ""
        else:
            entry_updated = ""
        item["_latest"] = max(item.get("ayo_latest_booking_date") or "", entry["last"] or "")
        item["_updated"] = max(entry["updated"], entry_updated)
        items.append(item)

    for entry in guests.values():
        item = {
            "customer_id": 0,
            "type": "guest",
            "name": entry["name"],
            "slot_count": entry["slot_count"],
            "active_slot_count": entry["active_slot_count"],
            "first_booking_date": entry["first"],
            "last_booking_date": entry["last"],
            "sources": sorted(entry["sources"]),
            "_latest": entry["last"] or "",
            "_updated": entry["updated"],
        }
        items.append(item)

    return items
