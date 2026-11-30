"""API baca (SPECS §7). FastAPI, tanpa dokumentasi otomatis, tanpa CORS.

Seluruh endpoint selain ``/health`` memerlukan header ``X-API-Key``.
Perbandingan kunci memakai ``hmac.compare_digest`` (waktu konstan).
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import sqlite3
import threading
from contextlib import asynccontextmanager
from datetime import date as date_cls
from datetime import datetime, timedelta, timezone
from typing import Any

from anyio import to_thread as anyio_to_thread
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, clock, db
from .availability import AvailabilityService, parse_hhmm
from .ayo_avm import (
    AvmAccessError,
    AvmAuthError,
    AvmClient,
    AvmError,
    AvmPayloadError,
)
from .ayo_client import AyoClient, AyoError, FetchError, TokenFile
from .ayo_customer import CustomerClient
from .config import Config
from .field_payload import build_field_payload
from .fields_sync import save_and_sync, sync_fields
from .customer_signature import make_signer
from .customer_sync import customer_scheduler_loop
from .rate_limit import RateLimiter
from .sync import FetchCoordinator, scheduler_loop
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


async def _read_field_payload(
    request: Request,
) -> tuple[dict[str, Any], tuple[str, bytes, str] | None]:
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
        return data, None

    try:
        form = await request.form()
    except Exception:  # noqa: BLE001 - body rusak/tidak didukung
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_parameter", "message": "Body form tidak valid."},
        ) from None

    data: dict[str, Any] = {}
    image: tuple[str, bytes, str] | None = None
    for key, value in form.multi_items():
        if isinstance(value, UploadFile):
            if key in ("image", "images[0]", "file") and image is None:
                content = await value.read()
                image = (
                    value.filename or "upload",
                    content,
                    value.content_type or "application/octet-stream",
                )
            continue
        if key in data:
            existing = data[key]
            data[key] = existing + [value] if isinstance(existing, list) else [existing, value]
        else:
            data[key] = value
    return data, image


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
        "is_active": row["is_active"],
        "image_id": row["image_id"],
    }


def _save_field_blocking(
    cfg: Config,
    provider: Any,
    lock: threading.Lock,
    field: dict[str, Any],
    image: tuple[str, bytes, str] | None,
    is_create: bool,
) -> tuple[dict[str, Any], dict[str, int] | None, int | None]:
    conn = provider.conn()
    client = AvmClient(
        base_url=cfg.avm_base_url,
        token_provider=TokenFile(cfg.avm_token_file).read,
        timeout=cfg.http_timeout,
    )
    try:
        return save_and_sync(
            conn,
            client,
            field,
            image=image,
            venue_id=cfg.avm_venue_id,
            ts=clock.utc_iso(),
            tenant_id=cfg.tenant_id,
            is_create=is_create,
            lock=lock,
        )
    finally:
        client.close()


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
        return HTTPException(
            status_code=422,
            detail={
                "code": "ayo_rejected",
                "message": exc.safe_message or "Permintaan ditolak AYO.",
            },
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
    provider = database or db.Database(cfg.db_path)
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
        db.ensure_tenant(
            conn,
            tenant_id=cfg.tenant_id,
            slug=f"venue-{cfg.venue_id}",
            name=f"Venue {cfg.venue_id}",
            venue_id=cfg.venue_id,
            venue_code=cfg.venue_code,
            timezone=cfg.tz,
            field_ids=",".join(str(fid) for fid in cfg.field_ids),
            window_days=cfg.window_days,
            ts=clock.utc_iso(),
        )
        stop_event = asyncio.Event()
        task: asyncio.Task[None] | None = None
        token_file = TokenFile(cfg.token_file)
        ayo = client
        if ayo is None and start_scheduler:
            ayo = AyoClient(
                base_url=cfg.base_url,
                venue_id=cfg.venue_id,
                field_ids=cfg.field_ids,
                timeout=cfg.http_timeout,
                token_provider=token_file.read,
            )
        coordinator = (
            FetchCoordinator(conn, ayo, cfg, token_file=token_file)
            if ayo is not None
            else None
        )
        app.state.write_lock = (
            coordinator.db_lock if coordinator is not None else threading.Lock()
        )
        app.state.avail = AvailabilityService(
            conn, cfg, coordinator=coordinator, token_file=token_file
        )
        if start_scheduler and ayo is not None:
            task = asyncio.create_task(
                scheduler_loop(
                    conn,
                    ayo,
                    cfg,
                    token_file=token_file,
                    stop_event=stop_event,
                    coordinator=coordinator,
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
                    db_lock=coordinator.db_lock if coordinator is not None else None,
                )
            )

        try:
            yield
        finally:
            stop_event.set()
            for background in (task, customer_task):
                if background is not None:
                    try:
                        await asyncio.wait_for(background, timeout=5)
                    except asyncio.TimeoutError:
                        background.cancel()
            if ayo is not None:
                await ayo.aclose()
            if owns_customer_client and cust_client is not None:
                await cust_client.aclose()

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )
    app.state.cfg = cfg
    app.state.db = provider
    # Satu jalur tulis: scheduler, availability, dan webhook memakai kunci ini
    # agar penulisan SQLite tidak saling berebut (satu penulis pada satu waktu).
    app.state.write_lock = threading.Lock()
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
        logger.error("db error=%s", type(exc).__name__)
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

        return {
            "status": status,
            "auth_ok": auth_ok,
            "last_success_at": last_success_raw,
            "baseline_done": baseline_done,
            "version": __version__,
            "webhook": {
                "enabled": app_cfg.webhook_enabled,
                "last_received_at": last_webhook_at,
                "last_count": last_webhook_count,
            },
            "customers": customers_block,
        }

    # --- /fields ---------------------------------------------------------
    @app.get("/fields", dependencies=[Depends(require_api_key)])
    def fields(request: Request, detail: bool = Query(default=False)) -> Any:
        app_cfg: Config = request.app.state.cfg
        conn = request.app.state.db.conn()
        rows = conn.execute(
            "SELECT field_id, name, sport, session_duration, open_time, close_time, "
            "description, base_price, strike_price, is_active, field_type, "
            "field_mat_type, sport_ids, image_id, managed_at "
            "FROM fields WHERE tenant_id = ? ORDER BY field_id",
            (app_cfg.tenant_id,),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item: dict[str, Any] = {
                "field_id": row["field_id"],
                "name": row["name"],
                "sport": row["sport"],
                "session_duration": row["session_duration"],
                "open_time": row["open_time"],
                "close_time": row["close_time"],
            }
            if detail:
                sport_ids: Any = None
                if row["sport_ids"]:
                    try:
                        sport_ids = json.loads(row["sport_ids"])
                    except (TypeError, ValueError):
                        sport_ids = None
                item.update(
                    {
                        "description": row["description"],
                        "base_price": row["base_price"],
                        "strike_price": row["strike_price"],
                        "is_active": row["is_active"],
                        "field_type": row["field_type"],
                        "field_mat_type": row["field_mat_type"],
                        "sport_ids": sport_ids,
                        "image_id": row["image_id"],
                        "managed_at": row["managed_at"],
                    }
                )
            result.append(item)
        return {"fields": result}

    # --- /fields/sync ----------------------------------------------------
    @app.post("/fields/sync", dependencies=[Depends(require_api_key)])
    def fields_sync(request: Request) -> Any:
        """Sinkronkan tabel ``fields`` lokal dari AVM ``field-list``.

        Dipakai tombol "Sinkron" di dashboard. Read-only terhadap AYO.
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
        conn = request.app.state.db.conn()
        token_file = TokenFile(app_cfg.avm_token_file)
        client = AvmClient(
            base_url=app_cfg.avm_base_url,
            token_provider=token_file.read,
            timeout=app_cfg.http_timeout,
        )
        try:
            summary = sync_fields(
                conn,
                client,
                app_cfg.avm_venue_id,
                ts=clock.utc_iso(),
                tenant_id=app_cfg.tenant_id,
                lock=request.app.state.write_lock,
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
        return {
            "synced": True,
            "created": summary["created"],
            "updated": summary["updated"],
            "total": summary["total"],
            "at": clock.utc_iso(),
        }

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

    @app.post("/fields", dependencies=[Depends(require_api_key)])
    async def create_field(request: Request) -> Any:
        app_cfg: Config = request.app.state.cfg
        _require_write(app_cfg)
        data, image = await _read_field_payload(request)
        field = build_field_payload(data, venue_id=app_cfg.avm_venue_id)
        if not field["name"]:
            raise HTTPException(
                status_code=422,
                detail={"code": "invalid_parameter", "message": "Parameter 'name' wajib diisi."},
            )
        if image is None and field.get("image_id") is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "image_required",
                    "message": "Tambah lapangan butuh gambar (file 'image' atau 'image_id').",
                },
            )
        try:
            body, summary, new_id = await db.run_blocking(
                _save_field_blocking,
                app_cfg,
                request.app.state.db,
                request.app.state.write_lock,
                field,
                image,
                True,
            )
        except AyoError as exc:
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
        conn = request.app.state.db.conn()
        row = conn.execute(
            "SELECT * FROM fields WHERE tenant_id = ? AND field_id = ?",
            (app_cfg.tenant_id, field_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "not_found", "message": "Lapangan tidak ditemukan."},
            )
        data, image = await _read_field_payload(request)
        field = build_field_payload(
            data,
            venue_id=app_cfg.avm_venue_id,
            field_id=field_id,
            base=_row_to_base(row),
        )
        if not field["name"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_parameter",
                    "message": "Parameter 'name' tidak boleh kosong.",
                },
            )
        if image is None and field.get("image_id") is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "image_required",
                    "message": "Lapangan belum punya gambar; sertakan file 'image' atau 'image_id'.",
                },
            )
        try:
            body, summary, _ = await db.run_blocking(
                _save_field_blocking,
                app_cfg,
                request.app.state.db,
                request.app.state.write_lock,
                field,
                image,
                False,
            )
        except AyoError as exc:
            raise _avm_http_error(exc) from None
        return {
            "saved": True,
            "action": "updated",
            "field_id": field_id,
            "message": body.get("message"),
            "synced": summary is not None,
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
        return {
            "date": day.isoformat(),
            "data_age_seconds": age,
            "data_source": source,
            "fields": fields,
        }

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
