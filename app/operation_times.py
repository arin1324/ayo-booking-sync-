"""Cache lokal jadwal operasional venue (``regular``/``specific``).

Jadwal jarang berubah, jadi dibaca dari cache. Dashboard dapat memaksa segar
lewat ``GET /operation-times?refresh=true`` atau ``POST /operation-times/sync``.
Menulis jadwal (``POST /operation-times``) selalu menyegarkan cache.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from typing import Any, Iterable

logger = logging.getLogger("ayo.operation_times")


def _json_text(value: Any) -> str:
    if isinstance(value, str):
        text = value.strip()
        if text:
            try:
                value = json.loads(text)
            except ValueError:
                return "[]"
        else:
            value = []
    if value is None:
        value = []
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _json_value(value: Any) -> list[Any]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def upsert_operation_times(
    conn: sqlite3.Connection,
    venue_id: int,
    regular: Iterable[Any],
    specific: Iterable[Any],
    *,
    ts: str,
    tenant_id: int,
    lock: threading.Lock | None = None,
) -> int:
    """Simpan jadwal venue ke cache lokal (idempoten)."""

    sql = (
        "INSERT INTO operation_times (tenant_id, venue_id, regular, specific, "
        "updated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(tenant_id, venue_id) DO UPDATE SET "
        "regular = excluded.regular, specific = excluded.specific, "
        "updated_at = excluded.updated_at"
    )
    params = (
        tenant_id,
        venue_id,
        _json_text(list(regular)),
        _json_text(list(specific)),
        ts,
    )
    if lock is None:
        with conn:
            return conn.execute(sql, params).rowcount
    with lock:
        with conn:
            return conn.execute(sql, params).rowcount


def get_operation_times(
    conn: sqlite3.Connection,
    venue_id: int,
    *,
    tenant_id: int,
) -> dict[str, Any] | None:
    """Baca jadwal dari cache lokal; ``None`` bila belum pernah disinkronkan."""

    row = conn.execute(
        "SELECT regular, specific, updated_at FROM operation_times "
        "WHERE tenant_id = ? AND venue_id = ?",
        (tenant_id, venue_id),
    ).fetchone()
    if row is None:
        return None
    return {
        "regular": _json_value(row["regular"]),
        "specific": _json_value(row["specific"]),
        "updated_at": row["updated_at"],
    }


def clear_operation_times(
    conn: sqlite3.Connection,
    venue_id: int,
    *,
    tenant_id: int,
    lock: threading.Lock | None = None,
) -> int:
    """Hapus cache jadwal venue (dipakai pada test atau reset)."""

    sql = "DELETE FROM operation_times WHERE tenant_id = ? AND venue_id = ?"
    params = (tenant_id, venue_id)
    if lock is None:
        with conn:
            return conn.execute(sql, params).rowcount
    with lock:
        with conn:
            return conn.execute(sql, params).rowcount
