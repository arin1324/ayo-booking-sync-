"""Penyimpanan data CRM lokal (fase P2, kontrak ``crm-6``).

Hanya tabel CRM yang ditulis di sini: interaksi, kampanye + target, dan alias
gabung/pisah tamu. Tabel ``bookings``/``customers`` tidak pernah diubah dan
tidak ada request ke AYO.

Semua kolom pelanggan memakai ``customer_key`` teks (``c:`` untuk akun,
``g:`` untuk tamu) karena tamu tidak punya ``customer_id`` numerik.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from typing import Any

from . import clock
from .config import Config
from .crm_metrics import (
    FOLLOW_UP_STATUS_DEFS,
)

INTERACTION_KINDS: tuple[str, ...] = ("note", "whatsapp", "call", "other")
CAMPAIGN_STATUSES: tuple[str, ...] = (
    "draft",
    "active",
    "completed",
    "archived",
)
FOLLOW_UP_STATUSES: tuple[str, ...] = tuple(
    key for key, _ in FOLLOW_UP_STATUS_DEFS
)


class StoreError(Exception):
    """Kesalahan penyimpanan CRM; dipetakan endpoint ke HTTP 4xx."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class CrmStore:
    def __init__(
        self,
        conn: sqlite3.Connection,
        cfg: Config,
        *,
        today: date | None = None,
    ) -> None:
        self.conn = conn
        self.cfg = cfg
        self.tenant_id = cfg.tenant_id
        self.today = today or clock.venue_today()

    # ------------------------------------------------------------------
    # Interaksi
    # ------------------------------------------------------------------
    def add_interaction(
        self,
        customer_key: str,
        *,
        kind: str,
        campaign_id: int | None,
        follow_up_status: str | None,
        note: str,
        next_follow_up_date: str | None,
        actor: str,
    ) -> dict[str, Any]:
        if kind not in INTERACTION_KINDS:
            raise StoreError("invalid_kind", "Jenis interaksi tidak dikenal.")
        status = follow_up_status or (
            "not_contacted" if kind == "note" else "contacted"
        )
        if status not in FOLLOW_UP_STATUSES:
            raise StoreError(
                "invalid_follow_up_status", "Status tindak lanjut tidak dikenal."
            )
        if len(note) > 2000:
            raise StoreError("invalid_note", "Catatan maksimal 2000 karakter.")
        if len(actor) > 80:
            raise StoreError("invalid_actor", "Nama pengelola maksimal 80 karakter.")
        if next_follow_up_date is not None:
            try:
                when = date.fromisoformat(next_follow_up_date)
            except ValueError:
                raise StoreError(
                    "invalid_parameter",
                    "next_follow_up_date harus tanggal YYYY-MM-DD.",
                ) from None
            if when < self.today:
                raise StoreError(
                    "invalid_parameter",
                    "next_follow_up_date tidak boleh sebelum hari ini.",
                )
        if campaign_id is not None:
            self._require_campaign_target(campaign_id, customer_key)
        created_at = clock.utc_iso()
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO crm_interactions
                    (tenant_id, customer_key, campaign_id, kind,
                     follow_up_status, note, next_follow_up_date, actor,
                     created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self.tenant_id,
                    customer_key,
                    campaign_id,
                    kind,
                    status,
                    note,
                    next_follow_up_date,
                    actor,
                    created_at,
                ),
            )
            interaction_id = int(cursor.lastrowid)
        return {
            "id": interaction_id,
            "customer_key": customer_key,
            "kind": kind,
            "campaign_id": campaign_id,
            "follow_up_status": status,
            "note": note,
            "next_follow_up_date": next_follow_up_date,
            "actor": actor,
            "created_at": created_at,
        }

    def list_interactions(
        self,
        customer_keys: str | list[str],
        *,
        kind: str | None,
        limit: int,
        offset: int,
    ) -> tuple[int, list[dict[str, Any]]]:
        keys = (
            [customer_keys]
            if isinstance(customer_keys, str)
            else list(dict.fromkeys(customer_keys))
        )
        if not keys:
            return 0, []
        placeholders = ",".join("?" for _ in keys)
        where = ["tenant_id = ?", f"customer_key IN ({placeholders})"]
        params: list[Any] = [self.tenant_id, *keys]
        if kind is not None:
            where.append("kind = ?")
            params.append(kind)
        clause = " AND ".join(where)
        total = int(
            self.conn.execute(
                f"SELECT COUNT(*) FROM crm_interactions WHERE {clause}",
                params,
            ).fetchone()[0]
        )
        rows = self.conn.execute(
            f"""
            SELECT interaction_id, customer_key, kind, campaign_id,
                   follow_up_status, note, next_follow_up_date, actor, created_at
            FROM crm_interactions
            WHERE {clause}
            ORDER BY interaction_id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        return total, [self._interaction_row(row) for row in rows]

    def latest_map(self) -> dict[str, dict[str, Any]]:
        """Interaksi terbaru per pelanggan, diindeks ``customer_key``."""
        rows = self.conn.execute(
            """
            SELECT i.interaction_id, i.customer_key, i.kind, i.campaign_id,
                   i.follow_up_status, i.note, i.next_follow_up_date,
                   i.actor, i.created_at
            FROM crm_interactions i
            JOIN (
                SELECT customer_key, MAX(interaction_id) AS mid
                FROM crm_interactions
                WHERE tenant_id = ?
                GROUP BY customer_key
            ) latest ON latest.mid = i.interaction_id
            WHERE i.tenant_id = ?
            """,
            (self.tenant_id, self.tenant_id),
        )
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = self._interaction_row(row)
            result[item["customer_key"]] = item
        return result

    # ------------------------------------------------------------------
    # Kampanye
    # ------------------------------------------------------------------
    def create_campaign(
        self,
        *,
        name: str,
        segment: str,
        period: str,
        message_template: str,
        note: str,
        targets: list[dict[str, Any]],
    ) -> dict[str, Any]:
        created_at = clock.utc_iso()
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO crm_campaigns
                    (tenant_id, name, segment, period, message_template,
                     note, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?)
                """,
                (
                    self.tenant_id,
                    name,
                    segment,
                    period,
                    message_template,
                    note,
                    created_at,
                    created_at,
                ),
            )
            campaign_id = int(cursor.lastrowid)
            if targets:
                self.conn.executemany(
                    """
                    INSERT OR IGNORE INTO crm_campaign_targets
                        (tenant_id, campaign_id, customer_key, snapshot_json,
                         created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            self.tenant_id,
                            campaign_id,
                            target["customer_key"],
                            json.dumps(target, ensure_ascii=False),
                            created_at,
                        )
                        for target in targets
                    ],
                )
        return self.get_campaign(campaign_id)

    def list_campaigns(
        self, *, status: str | None, limit: int, offset: int
    ) -> tuple[int, list[dict[str, Any]]]:
        where = ["tenant_id = ?"]
        params: list[Any] = [self.tenant_id]
        if status is not None:
            where.append("status = ?")
            params.append(status)
        clause = " AND ".join(where)
        total = int(
            self.conn.execute(
                f"SELECT COUNT(*) FROM crm_campaigns WHERE {clause}",
                params,
            ).fetchone()[0]
        )
        rows = self.conn.execute(
            f"""
            SELECT campaign_id, name, segment, period, message_template,
                   note, status, created_at, updated_at
            FROM crm_campaigns
            WHERE {clause}
            ORDER BY campaign_id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        return total, [self._campaign_row(row) for row in rows]

    def get_campaign(self, campaign_id: int) -> dict[str, Any]:
        row = self.conn.execute(
            """
            SELECT campaign_id, name, segment, period, message_template,
                   note, status, created_at, updated_at
            FROM crm_campaigns
            WHERE tenant_id = ? AND campaign_id = ?
            """,
            (self.tenant_id, campaign_id),
        ).fetchone()
        if row is None:
            raise StoreError(
                "not_found", "Kampanye tidak ditemukan.", status=404
            )
        campaign = self._campaign_row(row)
        campaign["target_count"] = int(
            self.conn.execute(
                """
                SELECT COUNT(*) FROM crm_campaign_targets
                WHERE tenant_id = ? AND campaign_id = ?
                """,
                (self.tenant_id, campaign_id),
            ).fetchone()[0]
        )
        return campaign

    def patch_campaign(
        self,
        campaign_id: int,
        *,
        name: str | None,
        status: str | None,
        message_template: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        current = self.get_campaign(campaign_id)
        if status is not None and status not in CAMPAIGN_STATUSES:
            raise StoreError(
                "invalid_parameter", "Status kampanye tidak dikenal."
            )
        fields: list[str] = []
        values: list[Any] = []
        if name is not None:
            fields.append("name = ?")
            values.append(name)
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if message_template is not None:
            fields.append("message_template = ?")
            values.append(message_template)
        if note is not None:
            fields.append("note = ?")
            values.append(note)
        if not fields:
            return current
        fields.append("updated_at = ?")
        values.append(clock.utc_iso())
        values.extend([self.tenant_id, campaign_id])
        with self.conn:
            self.conn.execute(
                f"UPDATE crm_campaigns SET {', '.join(fields)} "
                "WHERE tenant_id = ? AND campaign_id = ?",
                values,
            )
        return self.get_campaign(campaign_id)

    def campaign_target_rows(self, campaign_id: int) -> list[dict[str, Any]]:
        self.get_campaign(campaign_id)
        rows = self.conn.execute(
            """
            SELECT customer_key, snapshot_json
            FROM crm_campaign_targets
            WHERE tenant_id = ? AND campaign_id = ?
            ORDER BY customer_key
            """,
            (self.tenant_id, campaign_id),
        )
        targets = []
        for row in rows:
            try:
                snapshot = json.loads(row["snapshot_json"])
            except (TypeError, ValueError):
                snapshot = {}
            snapshot["customer_key"] = row["customer_key"]
            targets.append(snapshot)
        return targets

    def _require_campaign_target(
        self, campaign_id: int, customer_key: str
    ) -> None:
        exists = self.conn.execute(
            """
            SELECT 1 FROM crm_campaigns
            WHERE tenant_id = ? AND campaign_id = ?
            """,
            (self.tenant_id, campaign_id),
        ).fetchone()
        if exists is None:
            raise StoreError(
                "not_found", "Kampanye tidak ditemukan.", status=404
            )
        target = self.conn.execute(
            """
            SELECT 1 FROM crm_campaign_targets
            WHERE tenant_id = ? AND campaign_id = ? AND customer_key = ?
            """,
            (self.tenant_id, campaign_id, customer_key),
        ).fetchone()
        if target is None:
            raise StoreError(
                "not_a_target",
                "Pelanggan bukan target kampanye ini.",
                status=422,
            )

    # ------------------------------------------------------------------
    # Alias gabung/pisah tamu
    # ------------------------------------------------------------------
    def alias_rows(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT canonical_key, alias_key, name_override, created_at
            FROM crm_customer_alias
            WHERE tenant_id = ?
            ORDER BY alias_key
            """,
            (self.tenant_id,),
        )
        return [dict(row) for row in rows]

    def merge(
        self,
        canonical_key: str,
        source_keys: list[str],
        *,
        name: str | None,
    ) -> list[str]:
        if not canonical_key.startswith("g:"):
            raise StoreError(
                "invalid_identity",
                "Gabung hanya berlaku untuk kontak tamu (g:).",
            )
        sources = list(dict.fromkeys(source_keys))
        if not sources:
            raise StoreError(
                "invalid_parameter", "source_keys minimal satu.", status=422
            )
        for key in sources:
            if not key.startswith("g:"):
                raise StoreError(
                    "invalid_identity",
                    "Gabung hanya berlaku untuk kontak tamu (g:).",
                )
            if key == canonical_key:
                raise StoreError(
                    "invalid_merge",
                    "Kontak tujuan tidak boleh sama dengan sumber.",
                )
        rows = self.alias_rows()
        # Pantau rantai alias yang sudah ada agar tidak membuat siklus.
        existing: dict[str, str] = {
            row["alias_key"]: row["canonical_key"] for row in rows
        }

        def resolve(key: str) -> str:
            seen: set[str] = set()
            while key in existing and key not in seen:
                seen.add(key)
                key = existing[key]
            return key

        target = resolve(canonical_key)
        resolved_sources = [resolve(key) for key in sources]
        if target in resolved_sources:
            raise StoreError(
                "invalid_merge", "Tidak boleh menggabungkan kontak ke dirinya."
            )
        if any(source in existing and existing[source] != target for source in sources):
            # Sumber sudah digabung ke kontak lain: izinkan hanya bila arahnya
            # sama, selain itu minta pisahkan dulu agar tidak menebak.
            raise StoreError(
                "alias_conflict",
                "Salah satu kontak sudah digabung ke kontak lain. "
                "Pisahkan dulu sebelum menggabung ulang.",
            )
        created_at = clock.utc_iso()
        with self.conn:
            if name is not None:
                self.conn.execute(
                    """
                    UPDATE crm_customer_alias
                    SET name_override = ?
                    WHERE tenant_id = ? AND canonical_key = ?
                    """,
                    (name, self.tenant_id, target),
                )
            self.conn.executemany(
                """
                INSERT INTO crm_customer_alias
                    (tenant_id, canonical_key, alias_key, name_override,
                     created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, alias_key) DO UPDATE SET
                    canonical_key = excluded.canonical_key,
                    name_override = COALESCE(excluded.name_override,
                                             crm_customer_alias.name_override)
                """,
                [
                    (self.tenant_id, target, key, name, created_at)
                    for key in sources
                ],
            )
        return sources

    def unmerge(
        self, canonical_key: str, source_keys: list[str]
    ) -> list[str]:
        if not source_keys:
            raise StoreError(
                "invalid_parameter", "source_keys minimal satu.", status=422
            )
        rows = self.alias_rows()
        existing = {
            row["alias_key"]: row["canonical_key"] for row in rows
        }
        matched = [
            key
            for key in dict.fromkeys(source_keys)
            if existing.get(key) == canonical_key
        ]
        if not matched:
            raise StoreError(
                "not_found",
                "Alias tidak ditemukan pada kontak tujuan.",
                status=404,
            )
        with self.conn:
            self.conn.executemany(
                """
                DELETE FROM crm_customer_alias
                WHERE tenant_id = ? AND canonical_key = ? AND alias_key = ?
                """,
                [
                    (self.tenant_id, canonical_key, key)
                    for key in matched
                ],
            )
        return matched

    # ------------------------------------------------------------------
    # Helper
    # ------------------------------------------------------------------
    @staticmethod
    def _interaction_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["interaction_id"]),
            "customer_key": str(row["customer_key"]),
            "kind": str(row["kind"]),
            "campaign_id": row["campaign_id"],
            "follow_up_status": str(row["follow_up_status"]),
            "note": str(row["note"] or ""),
            "next_follow_up_date": row["next_follow_up_date"],
            "actor": str(row["actor"] or ""),
            "created_at": str(row["created_at"]),
        }

    @staticmethod
    def _campaign_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "campaign_id": int(row["campaign_id"]),
            "name": str(row["name"]),
            "segment": str(row["segment"]),
            "period": str(row["period"]),
            "status": str(row["status"]),
            "message_template": str(row["message_template"] or ""),
            "note": str(row["note"] or ""),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }