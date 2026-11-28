"""Penerima webhook AYO "Notify Booking Information" (masuk dari AYO).

Kontrak resmi (docs/AYO_API_DOC.md) hanya mendokumentasikan body JSON array
tanpa signature/header autentikasi. Karena itu modul ini menyediakan dua mode
autentikasi yang dapat dipilih lewat konfigurasi:

- ``signature``: header ``X-AYO-Signature`` berisi hex HMAC-SHA512 dari **raw
  body** memakai ``AYO_WEBHOOK_SECRET``.
- ``path``: segmen URL terakhir adalah ``AYO_WEBHOOK_SECRET`` (URL rahasia).

Webhook mati secara bawaan (``AYO_WEBHOOK_ENABLED=false``). Tidak ada data
pelanggan yang dicetak ke log.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import sqlite3
from datetime import date as date_cls
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import clock, db
from .config import Config
from .rate_limit import RateLimiter
from .sync import apply_booking_update

logger = logging.getLogger("ayo.webhook")

WEBHOOK_PATH = "/webhooks/ayo/{token}"
SIGNATURE_HEADER = "X-AYO-Signature"
_TIME_RE = re.compile(r"^(\d{2}):(\d{2})(?::(\d{2}))?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_KNOWN_SOURCES = {"order", "reservation"}


class WebhookPayloadError(ValueError):
    """Payload webhook tidak valid; pesan aman untuk dikembalikan ke klien."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _error(
    status: int, code: str, message: str, *, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}},
        headers=headers,
    )


def _success() -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"error": False, "status_code": 200, "message": "Success"},
    )


def verify_signature(raw_body: bytes, header: str | None, secret: str) -> bool:
    """Bandingkan ``X-AYO-Signature`` dengan HMAC-SHA512(raw body) waktu-konstan."""
    if not header or not secret:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(header.strip().lower(), expected)


def verify_path_secret(token: str, secret: str) -> bool:
    """Bandingkan segmen URL dengan secret secara waktu-konstan."""
    if not token or not secret:
        return False
    return hmac.compare_digest(token, secret)


def _as_int(value: Any, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool):
        raise WebhookPayloadError(
            "invalid_payload", f"Field '{field}' harus bilangan bulat."
        )
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise WebhookPayloadError(
            "invalid_payload", f"Field '{field}' harus bilangan bulat."
        ) from None
    if result < minimum:
        raise WebhookPayloadError(
            "invalid_payload",
            f"Field '{field}' minimal {minimum}.",
        )
    return result


def _normalize_time(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise WebhookPayloadError(
            "invalid_payload", f"Field '{field}' harus berformat HH:MM:SS."
        )
    match = _TIME_RE.fullmatch(value.strip())
    if match is None:
        raise WebhookPayloadError(
            "invalid_payload", f"Field '{field}' harus berformat HH:MM:SS."
        )
    hour, minute = int(match.group(1)), int(match.group(2))
    second = int(match.group(3) or 0)
    if hour > 23 or minute > 59 or second > 59:
        raise WebhookPayloadError(
            "invalid_payload", f"Field '{field}' bukan jam yang valid."
        )
    return f"{hour:02d}:{minute:02d}"


def _normalize_date(value: Any) -> str:
    if not isinstance(value, str) or _DATE_RE.fullmatch(value.strip()) is None:
        raise WebhookPayloadError(
            "invalid_payload", "Field 'date' harus berformat YYYY-MM-DD."
        )
    try:
        return date_cls.fromisoformat(value.strip()).isoformat()
    except ValueError:
        raise WebhookPayloadError(
            "invalid_payload", "Field 'date' bukan tanggal yang valid."
        ) from None


def normalize_webhook_item(item: Any) -> dict[str, Any]:
    """Validasi satu item webhook dan petakan ke bentuk baris ``bookings``."""
    if not isinstance(item, dict):
        raise WebhookPayloadError(
            "invalid_payload", "Setiap item webhook harus objek JSON."
        )

    source_raw = item.get("booking_source")
    if not isinstance(source_raw, str) or not source_raw.strip():
        raise WebhookPayloadError(
            "invalid_payload", "Field 'booking_source' wajib diisi."
        )
    source = source_raw.strip().lower()
    # Dokumen menyebut "orders" di satu tempat dan "order" di contoh; kalender
    # memakai "order". Samakan bentuk jamak agar tidak menjadi baris ganda.
    if source == "orders":
        source = "order"
    if len(source) > 32:
        raise WebhookPayloadError(
            "invalid_payload", "Field 'booking_source' terlalu panjang."
        )
    if source not in _KNOWN_SOURCES:
        logger.warning("webhook unknown_source value=%s", source)

    status = item.get("status")
    if not isinstance(status, str) or not status.strip():
        raise WebhookPayloadError(
            "invalid_payload", "Field 'status' wajib diisi."
        )

    customer = item.get("booker_name")
    customer = customer.strip() if isinstance(customer, str) else ""
    if customer == "-":
        customer = ""

    created_at = item.get("created_at")
    if created_at is not None and not isinstance(created_at, str):
        raise WebhookPayloadError(
            "invalid_payload", "Field 'created_at' harus string."
        )

    return {
        "source": source,
        "booking_id": _as_int(item.get("order_detail_id"), "order_detail_id", minimum=1),
        "booking_date": _normalize_date(item.get("date")),
        "field_id": _as_int(item.get("field_id"), "field_id", minimum=1),
        "start_time": _normalize_time(item.get("start_time"), "start_time"),
        "end_time": _normalize_time(item.get("end_time"), "end_time"),
        "customer": customer,
        "customer_id": 0,
        "status": status.strip().upper(),
        "price": _as_int(item.get("total_price", 0), "total_price"),
        "payment_method": "",
        "payment_rule": "",
        "addons": "",
        "created_at": created_at,
        "raw": json.dumps(item, sort_keys=True, ensure_ascii=False),
    }


def normalize_webhook_items(items: Any) -> list[dict[str, Any]]:
    """Validasi seluruh batch sebelum satu baris pun ditulis."""
    if not isinstance(items, list):
        raise WebhookPayloadError(
            "invalid_payload", "Body webhook harus berupa array JSON."
        )
    return [normalize_webhook_item(item) for item in items]


def parse_webhook_payload(raw_body: bytes) -> Any:
    try:
        return json.loads(raw_body)
    except (ValueError, UnicodeDecodeError):
        raise WebhookPayloadError(
            "invalid_payload", "Body bukan JSON yang valid."
        ) from None


def _merge_existing(row: dict[str, Any], existing: sqlite3.Row) -> None:
    """Pertahankan data yang tidak dikirim webhook (atau bernilai kosong)."""
    if not row["customer"]:
        row["customer"] = existing["customer"]
    if existing["customer_id"] > 0:
        row["customer_id"] = existing["customer_id"]
    for column in ("payment_method", "payment_rule", "addons"):
        row[column] = existing[column]


def apply_webhook_rows(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    *,
    ts: str,
    emit_events: bool | None = None,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> dict[str, int]:
    """Terapkan baris webhook yang sudah tervalidasi dalam satu transaksi."""
    if emit_events is None:
        emit_events = (
            db.get_state(conn, "baseline_done", tenant_id=tenant_id) == "1"
        )

    counts = {
        "received": len(rows),
        "created": 0,
        "updated": 0,
        "restored": 0,
        "unchanged": 0,
    }
    with conn:
        for row in rows:
            existing = conn.execute(
                "SELECT * FROM bookings "
                "WHERE tenant_id = ? AND source = ? AND booking_id = ?",
                (tenant_id, row["source"], row["booking_id"]),
            ).fetchone()
            if existing is not None:
                _merge_existing(row, existing)
            outcome = apply_booking_update(
                conn, row, ts, emit_events=emit_events, tenant_id=tenant_id
            )
            if outcome is None:
                counts["unchanged"] += 1
            else:
                counts[outcome] += 1

        db.set_state(conn, "last_webhook_at", ts, tenant_id=tenant_id)
        db.set_state(
            conn, "last_webhook_count", str(len(rows)), tenant_id=tenant_id
        )
        db.set_state(conn, "last_webhook_error", "", tenant_id=tenant_id)

    return counts


def apply_webhook_batch(
    conn: sqlite3.Connection,
    items: Any,
    *,
    ts: str,
    emit_events: bool | None = None,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> dict[str, int]:
    """Validasi seluruh batch lalu terapkan (all-or-nothing)."""
    rows = normalize_webhook_items(items)
    return apply_webhook_rows(
        conn, rows, ts=ts, emit_events=emit_events, tenant_id=tenant_id
    )


def _apply_rows_in_new_connection(
    db_path: str, rows: list[dict[str, Any]], ts: str, tenant_id: int
) -> dict[str, int]:
    """Buka koneksi SQLite di thread pekerja, terapkan, lalu tutup."""
    conn = db.connect(db_path)
    try:
        return apply_webhook_rows(conn, rows, ts=ts, tenant_id=tenant_id)
    finally:
        conn.close()


async def _read_body(request: Request, max_bytes: int) -> bytes | JSONResponse:
    length_header = request.headers.get("content-length")
    if length_header is not None:
        try:
            if int(length_header) > max_bytes:
                return _error(
                    413, "payload_too_large", "Body webhook melebihi batas ukuran."
                )
        except ValueError:
            return _error(400, "invalid_request", "Header Content-Length tidak valid.")

    raw = await request.body()
    if len(raw) > max_bytes:
        return _error(
            413, "payload_too_large", "Body webhook melebihi batas ukuran."
        )
    return raw


class _SecretRedactionFilter(logging.Filter):
    """Redaksi secret webhook dari log akses uvicorn (path mode)."""

    _marker = "_ayo_webhook_redactor"

    def __init__(self, secret: str) -> None:
        super().__init__()
        self._secret = secret
        setattr(self, self._marker, True)

    def _redact(self, value: Any) -> Any:
        if isinstance(value, str) and self._secret:
            return value.replace(self._secret, "<redacted>")
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        if not self._secret:
            return True
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._redact(arg) for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: self._redact(value) for key, value in record.args.items()}
        return True


def install_access_log_redaction(secret: str) -> None:
    """Pasang filter redaksi pada logger akses/error uvicorn.

    Dipanggil dari ``create_app``. Filter lama (dari app sebelumnya) dilepas
    agar tidak menumpuk saat test membuat banyak aplikasi.
    """
    for name in ("uvicorn.access", "uvicorn.error"):
        target = logging.getLogger(name)
        for existing in list(target.filters):
            if getattr(existing, _SecretRedactionFilter._marker, False):
                target.removeFilter(existing)
        if secret:
            target.addFilter(_SecretRedactionFilter(secret))


def _content_type_is_json(request: Request) -> bool:
    raw = request.headers.get("content-type", "")
    return raw.split(";", 1)[0].strip().lower() == "application/json"


def register_webhook_routes(app: FastAPI) -> None:
    """Daftarkan ``POST /webhooks/ayo/{token}`` pada aplikasi FastAPI."""

    @app.post(WEBHOOK_PATH)
    async def ayo_webhook(token: str, request: Request) -> Any:
        cfg: Config = request.app.state.cfg
        if not cfg.webhook_enabled:
            return _error(404, "not_found", "Endpoint tidak ditemukan.")

        limiter: RateLimiter = request.app.state.webhook_limiter
        allowed, retry_after = limiter.check("webhook")
        if not allowed:
            return _error(
                429,
                "rate_limited",
                "Terlalu banyak permintaan webhook.",
                headers={"Retry-After": str(retry_after)},
            )

        if cfg.webhook_auth == "signature":
            if token != "booking":
                return _error(404, "not_found", "Endpoint tidak ditemukan.")
            raw = await _read_body(request, cfg.webhook_max_body_bytes)
            if isinstance(raw, JSONResponse):
                return raw
            if not verify_signature(
                raw, request.headers.get(SIGNATURE_HEADER), cfg.webhook_secret
            ):
                logger.warning("webhook auth_failed mode=signature")
                return _error(401, "unauthorized", "Signature webhook tidak valid.")
        else:
            if not verify_path_secret(token, cfg.webhook_secret):
                logger.warning("webhook auth_failed mode=path")
                return _error(401, "unauthorized", "Token webhook tidak valid.")
            raw = await _read_body(request, cfg.webhook_max_body_bytes)
            if isinstance(raw, JSONResponse):
                return raw

        if not _content_type_is_json(request):
            return _error(
                415, "unsupported_media_type", "Content-Type harus application/json."
            )

        try:
            items = parse_webhook_payload(raw)
            rows = normalize_webhook_items(items)
        except WebhookPayloadError as exc:
            logger.warning("webhook invalid_payload code=%s", exc.code)
            return _error(422, exc.code, exc.message)

        try:
            write_lock = getattr(request.app.state, "write_lock", None)
            counts = await db.run_blocking(
                _apply_rows_in_new_connection,
                cfg.db_path,
                rows,
                clock.utc_iso(),
                cfg.tenant_id,
                lock=write_lock,
            )
        except sqlite3.Error:
            logger.error("webhook storage_failed")
            return _error(
                503,
                "service_unavailable",
                "Penyimpanan webhook sementara tidak tersedia.",
            )

        logger.info(
            "webhook received count=%d created=%d updated=%d restored=%d unchanged=%d",
            counts["received"],
            counts["created"],
            counts["updated"],
            counts["restored"],
            counts["unchanged"],
        )
        return _success()
