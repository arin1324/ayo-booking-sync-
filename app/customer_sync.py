"""Sinkronisasi daftar pelanggan dari AYO (SPECS §5.7, milestone M6).

Tugas latar belakang **terpisah** dari kalender. Status autentikasi dan
kegagalannya sendiri (``customers_*``), sehingga gangguan pada endpoint
pelanggan tidak mengganggu sinkronisasi kalender, dan sebaliknya.

Fitur ini aktif hanya bila ``AYO_CUSTOMER_ENABLED=true``. Selama algoritma
``signature`` (OD-10) belum ada, klien menolak sebelum mengirim request.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any

from . import clock, db
from .ayo_client import AuthError, FetchError, TokenFile
from .ayo_customer import CustomerClient
from .customer_store import apply_customers

logger = logging.getLogger("ayo.customer")

RETRY_AUTH_SECONDS = 600
MAX_FETCH_BACKOFF = 900


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _backoff_seconds(fail_count: int) -> int:
    return min(MAX_FETCH_BACKOFF, 30 * (2 ** fail_count))


def _auth_allows(
    conn: sqlite3.Connection,
    token_file: TokenFile | None,
    now: datetime,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> bool:
    """Apakah pemanggilan pelanggan boleh dicoba sekarang (SPECS §5.7)."""
    if db.get_state(conn, "customers_auth_ok", "1", tenant_id=tenant_id) != "0":
        return True
    if token_file is not None:
        stored = db.get_state(
            conn, "customers_auth_failed_token_mtime", tenant_id=tenant_id
        )
        current = token_file.mtime_ns()
        if current is not None and str(current) != (stored or ""):
            return True
    last_attempt = _parse_ts(
        db.get_state(conn, "customers_auth_last_attempt_at", tenant_id=tenant_id)
    )
    if last_attempt is None:
        return True
    return (now - last_attempt).total_seconds() >= RETRY_AUTH_SECONDS


def decide_action(
    conn: sqlite3.Connection,
    cfg: Any,
    now: datetime,
    token_file: TokenFile | None,
) -> str | None:
    """Tentukan aksi jatuh tempo: ``"full"``, ``"light"``, atau ``None``."""
    tenant_id = cfg.tenant_id
    if not _auth_allows(conn, token_file, now, tenant_id):
        return None

    fail_count = 0
    try:
        fail_count = int(
            db.get_state(conn, "customers_fail_count", "0", tenant_id=tenant_id)
            or 0
        )
    except ValueError:
        fail_count = 0
    if fail_count > 0:
        last_attempt = _parse_ts(
            db.get_state(conn, "customers_last_attempt_at", tenant_id=tenant_id)
        )
        if last_attempt is not None and (
            now - last_attempt
        ).total_seconds() < _backoff_seconds(fail_count):
            return None

    last_full = _parse_ts(
        db.get_state(conn, "customers_last_full_at", tenant_id=tenant_id)
    )
    if last_full is None or (
        now - last_full
    ).total_seconds() >= cfg.customer_full_poll:
        return "full"

    last_light = _parse_ts(
        db.get_state(conn, "customers_last_light_at", tenant_id=tenant_id)
    )
    if last_light is None or (
        now - last_light
    ).total_seconds() >= cfg.customer_light_poll:
        return "light"
    return None


def mark_auth_failed(
    conn: sqlite3.Connection,
    token_file: TokenFile | None,
    now: datetime,
    code: str,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> None:
    """Tandai autentikasi pelanggan gagal (tidak menyentuh status kalender)."""
    with conn:
        db.set_state(conn, "customers_auth_ok", "0", tenant_id=tenant_id)
        db.set_state(conn, "customers_last_error", code, tenant_id=tenant_id)
        db.set_state(
            conn,
            "customers_auth_last_attempt_at",
            clock.utc_iso(now),
            tenant_id=tenant_id,
        )
        if token_file is not None:
            mtime = token_file.mtime_ns()
            if mtime is not None:
                db.set_state(
                    conn,
                    "customers_auth_failed_token_mtime",
                    str(mtime),
                    tenant_id=tenant_id,
                )


def mark_fetch_failure(
    conn: sqlite3.Connection,
    now: datetime,
    code: str,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> None:
    with conn:
        fail_count = 0
        try:
            fail_count = int(
                db.get_state(
                    conn, "customers_fail_count", "0", tenant_id=tenant_id
                )
                or 0
            )
        except ValueError:
            fail_count = 0
        db.set_state(
            conn,
            "customers_fail_count",
            str(fail_count + 1),
            tenant_id=tenant_id,
        )
        db.set_state(
            conn,
            "customers_last_attempt_at",
            clock.utc_iso(now),
            tenant_id=tenant_id,
        )
        db.set_state(conn, "customers_last_error", code, tenant_id=tenant_id)


def _apply(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    now: str,
    *,
    full: bool,
    total: int,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> dict[str, int]:
    stats = apply_customers(
        conn,
        rows,
        now=now,
        mark_missing=full,
        total=total if full else None,
        tenant_id=tenant_id,
    )
    with conn:
        db.set_state(conn, "customers_fail_count", "0", tenant_id=tenant_id)
        db.set_state(conn, "customers_last_attempt_at", now, tenant_id=tenant_id)
    return stats


async def sync_once(
    conn: sqlite3.Connection,
    client: CustomerClient,
    cfg: Any,
    *,
    full: bool,
    token_file: TokenFile | None = None,
    db_lock: Any = None,
) -> dict[str, int]:
    """Satu putaran sinkronisasi pelanggan (penuh atau ringan).

    ``AuthError`` ditangani di sini (status ``customers_auth_ok=0``).
    ``FetchError`` dilempar ke pemanggil untuk backoff.
    """
    now = clock.now()
    try:
        if full:
            rows, total = await client.fetch_all()
        else:
            rows, total = await client.fetch_page(0)
    except AuthError as exc:
        await db.run_blocking(
            mark_auth_failed,
            conn,
            token_file,
            now,
            type(exc).__name__,
            cfg.tenant_id,
            lock=db_lock,
        )
        return {"error": 1, "auth": 1}

    return await db.run_blocking(
        _apply,
        conn,
        rows,
        clock.utc_iso(now),
        full=full,
        total=total,
        tenant_id=cfg.tenant_id,
        lock=db_lock,
    )


async def customer_scheduler_loop(
    conn: sqlite3.Connection,
    client: CustomerClient,
    cfg: Any,
    *,
    token_file: TokenFile | None = None,
    stop_event: asyncio.Event | None = None,
    tick_seconds: float = 15.0,
    db_lock: Any = None,
) -> None:
    """Loop latar belakang sinkronisasi pelanggan (dijalankan dari lifespan)."""
    while stop_event is None or not stop_event.is_set():
        now = clock.now()
        try:
            action = await db.run_blocking(
                decide_action, conn, cfg, now, token_file, lock=db_lock
            )
        except Exception as exc:  # noqa: BLE001 - loop tidak boleh mati
            logger.error("customer tick gagal error=%s", type(exc).__name__)
            action = None

        if action is not None:
            try:
                stats = await sync_once(
                    conn,
                    client,
                    cfg,
                    full=action == "full",
                    token_file=token_file,
                    db_lock=db_lock,
                )
                if stats.get("auth"):
                    logger.warning("customer auth state=auth_failed")
                else:
                    logger.info(
                        "customer sync mode=%s created=%d updated=%d restored=%d "
                        "unchanged=%d missed=%d removed=%d",
                        action,
                        stats.get("created", 0),
                        stats.get("updated", 0),
                        stats.get("restored", 0),
                        stats.get("unchanged", 0),
                        stats.get("missed", 0),
                        stats.get("removed", 0),
                    )
            except FetchError as exc:
                await db.run_blocking(
                    mark_fetch_failure,
                    conn,
                    clock.now(),
                    type(exc).__name__,
                    cfg.tenant_id,
                    lock=db_lock,
                )
                logger.warning("customer sync error=%s", type(exc).__name__)
            except Exception as exc:  # noqa: BLE001
                logger.error("customer sync gagal error=%s", type(exc).__name__)

        if stop_event is None:
            await asyncio.sleep(tick_seconds)
        else:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=tick_seconds)
                return
            except asyncio.TimeoutError:
                continue
