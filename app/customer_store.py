"""Penerapan snapshot daftar pelanggan ke tabel ``customers`` (SPECS §3.6, §5.7).

Data pribadi: nama, telepon, email hanya masuk tabel ``customers`` dan kolom
``raw``. Tidak dicatat ke log dan tidak pernah diekspos kecuali lewat API
``/customer`` dengan flag yang sesuai. ``credit_balance`` dan ``avatar`` hanya
ada di ``raw``.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import db

# Kolom terlacak (SPECS §5.7). Perubahan pada salah satunya memperbarui
# ``updated_at``. Kolom ``raw`` selalu diperbarui bila baris ditulis.
TRACKED_COLUMNS = (
    "name",
    "first_name",
    "username",
    "email",
    "phone",
    "latest_booking_date",
    "total_booking_success",
    "total_booking_cancelled",
    "is_deleted_account",
    "deleted_date",
)


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def normalize_customer(item: dict[str, Any]) -> dict[str, Any]:
    """Petakan satu objek pelanggan AYO ke kolom tabel ``customers``."""
    latest = item.get("latest_booking_date")
    deleted = item.get("deleted_date")
    return {
        "customer_id": int(item["id"]),
        "name": str(item.get("combined_name") or ""),
        "first_name": str(item.get("first_name") or ""),
        "username": str(item.get("username") or ""),
        "email": str(item.get("email") or "").strip(),
        "phone": str(item.get("phone") or ""),
        "latest_booking_date": str(latest) if latest else None,
        "total_booking_success": _as_int(item.get("total_booking_success")),
        "total_booking_cancelled": _as_int(item.get("total_booking_cancelled")),
        "is_deleted_account": 1 if item.get("is_deleted_account") else 0,
        "deleted_date": str(deleted) if deleted else None,
        "raw": json.dumps(item, sort_keys=True, ensure_ascii=False),
    }


def _upsert_customer(
    conn: sqlite3.Connection,
    norm: dict[str, Any],
    now: str,
    tenant_id: int,
) -> str:
    """Upsert satu baris; kembalikan jenis perubahan untuk penghitungan."""
    cid = norm["customer_id"]
    row = conn.execute(
        "SELECT * FROM customers WHERE tenant_id = ? AND customer_id = ?",
        (tenant_id, cid),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO customers (tenant_id, customer_id, name, first_name, "
            "username, email, phone, latest_booking_date, total_booking_success, "
            "total_booking_cancelled, is_deleted_account, deleted_date, raw, "
            "first_seen_at, updated_at, missed_syncs, removed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,NULL)",
            (
                tenant_id,
                cid,
                norm["name"],
                norm["first_name"],
                norm["username"],
                norm["email"],
                norm["phone"],
                norm["latest_booking_date"],
                norm["total_booking_success"],
                norm["total_booking_cancelled"],
                norm["is_deleted_account"],
                norm["deleted_date"],
                norm["raw"],
                now,
                now,
            ),
        )
        return "created"

    changed = any(row[col] != norm[col] for col in TRACKED_COLUMNS)
    was_removed = row["removed_at"] is not None
    needs_write = changed or was_removed or (row["missed_syncs"] or 0) != 0
    if not needs_write:
        return "unchanged"

    updated_at = now if changed else row["updated_at"]
    conn.execute(
        "UPDATE customers SET name=?, first_name=?, username=?, email=?, phone=?, "
        "latest_booking_date=?, total_booking_success=?, total_booking_cancelled=?, "
        "is_deleted_account=?, deleted_date=?, raw=?, updated_at=?, missed_syncs=0, "
        "removed_at=NULL WHERE tenant_id=? AND customer_id=?",
        (
            norm["name"],
            norm["first_name"],
            norm["username"],
            norm["email"],
            norm["phone"],
            norm["latest_booking_date"],
            norm["total_booking_success"],
            norm["total_booking_cancelled"],
            norm["is_deleted_account"],
            norm["deleted_date"],
            norm["raw"],
            updated_at,
            tenant_id,
            cid,
        ),
    )
    if changed:
        return "updated"
    return "restored" if was_removed else "unchanged"


def apply_customers(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    *,
    now: str,
    mark_missing: bool,
    total: int | None = None,
    tenant_id: int = db.DEFAULT_TENANT_ID,
) -> dict[str, int]:
    """Terapkan satu hasil sinkronisasi pelanggan dalam satu transaksi.

    ``mark_missing=False`` dipakai oleh sinkronisasi **ringan** (tidak pernah
    menandai hilang). ``mark_missing=True`` (penuh) menaikkan ``missed_syncs``
    untuk baris yang tidak muncul dan mengisi ``removed_at`` setelah dua kali
    berturut-turut.
    """
    stats = {
        "created": 0,
        "updated": 0,
        "restored": 0,
        "unchanged": 0,
        "missed": 0,
        "removed": 0,
    }
    norms = [normalize_customer(row) for row in rows]
    with conn:
        seen: set[int] = set()
        for norm in norms:
            seen.add(norm["customer_id"])
            stats[_upsert_customer(conn, norm, now, tenant_id)] += 1

        if mark_missing:
            for row in conn.execute(
                "SELECT customer_id, missed_syncs, removed_at FROM customers "
                "WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchall():
                if row["customer_id"] in seen:
                    continue
                missed = (row["missed_syncs"] or 0) + 1
                removed_at = row["removed_at"]
                if missed >= 2 and removed_at is None:
                    removed_at = now
                    stats["removed"] += 1
                if missed == 1:
                    stats["missed"] += 1
                conn.execute(
                    "UPDATE customers SET missed_syncs=?, removed_at=? "
                    "WHERE tenant_id=? AND customer_id=?",
                    (missed, removed_at, tenant_id, row["customer_id"]),
                )

        db.set_state(conn, "customers_auth_ok", "1", tenant_id=tenant_id)
        db.set_state(conn, "customers_last_error", "", tenant_id=tenant_id)
        if mark_missing:
            db.set_state(
                conn, "customers_last_full_at", now, tenant_id=tenant_id
            )
            if total is not None:
                db.set_state(
                    conn, "customers_total", str(total), tenant_id=tenant_id
                )
        else:
            db.set_state(
                conn, "customers_last_light_at", now, tenant_id=tenant_id
            )

    return stats
