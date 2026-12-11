"""Perhitungan ketersediaan lapangan dan kesegaran data (SPECS §6).

Modul ini memisahkan logika murni (slot, tumpang tindih, status) dari
koordinasi pengambilan ulang AYO (``ensure_fresh``) agar mudah diuji.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
from datetime import date as date_cls
from datetime import datetime

from . import clock, db
from .ayo_client import AuthError, AyoError
from .config import Config
from .operation_times import get_operation_times
from .sync import FetchCoordinator, _parse_ts

logger = logging.getLogger("ayo.availability")

# Nilai ``data_source`` yang mungkin (SPECS §7.5).
LIVE = "live"
CACHE = "cache"
STALE = "stale"


def parse_hhmm(value: str | None) -> int | None:
    """Ubah ``"HH:MM"`` / ``"HH:MM:SS"`` menjadi menit sejak tengah malam."""
    if not value:
        return None
    parts = str(value).split(":")
    if len(parts) < 2:
        return None
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def minutes_to_hhmm(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def overlaps(req_start: int, req_end: int, b_start: int, b_end: int) -> bool:
    """Tumpang tindih interval setengah terbuka (SPECS §6.3)."""
    return req_start < b_end and b_start < req_end


def occupies(status: str | None, free_statuses: tuple[str, ...]) -> bool:
    """Booking menempati slot bila statusnya bukan status bebas (SPECS §6.3)."""
    return (status or "").strip().upper() not in free_statuses


def status_for(
    *,
    is_past: bool,
    req_start: int,
    req_end: int,
    open_min: int | None,
    close_min: int | None,
    field_exists: bool,
    data_age: float | None,
    stale_limit: int,
    booked: bool,
) -> str:
    """Terapkan urutan status SPECS §6.2 (yang pertama cocok menang)."""
    if is_past:
        return "past"
    if not field_exists or open_min is None or close_min is None:
        return "unknown"
    if req_start < open_min or req_end > close_min:
        return "closed"
    if data_age is None or data_age > stale_limit:
        return "unknown"
    if booked:
        return "booked"
    return "available"


def next_available(
    *,
    req_start: int,
    open_min: int,
    close_min: int,
    duration: int,
    session: int,
    busy: list[tuple[int, int]],
) -> str | None:
    """Waktu mulai paling awal (kelipatan sesi dari jam buka) saat lapangan bebas."""
    step = session if session and session > 0 else 60
    candidate = open_min
    while candidate + duration <= close_min:
        if candidate > req_start and not any(
            overlaps(candidate, candidate + duration, start, end) for start, end in busy
        ):
            return minutes_to_hhmm(candidate)
        candidate += step
    return None


# Nama hari Indonesia; indeks mengikuti ``datetime.weekday()`` (Senin = 0).
_DAY_NAMES = ("Senin", "Selasa", "Rabu", "Kamis", "Jum'at", "Sabtu", "Minggu")


def _contains(ranges: list[tuple[int, int]], start: int, end: int) -> bool:
    """Interval masuk utuh ke salah satu rentang jam operasional."""
    return any(open_min <= start and end <= close_min for open_min, close_min in ranges)


def resolve_ranges(
    operation_times: dict[str, object] | None, date_iso: str
) -> list[tuple[int, int]] | None:
    """Rentang jam operasional venue untuk satu tanggal (SPECS: acuan AYO).

    - ``None``: cache `operation_times` tidak ada → pemanggil memakai fallback
      `fields.open_time`/`close_time`.
    - ``[]``: venue **tutup** pada tanggal itu (``is_open = false``).
    - selain itu: daftar ``(open_min, close_min)`` (bisa lebih dari satu).

    ``specific`` menang atas ``regular``. Bentuk ``specific`` belum terlihat
    pada respons nyata; pencocokan dibuat longgar (``date``/``specific_date``).
    """
    if not operation_times:
        return None

    entry: dict[str, object] | None = None
    for item in operation_times.get("specific") or []:  # type: ignore[union-attr]
        if not isinstance(item, dict):
            continue
        raw_date = (
            item.get("date") or item.get("specific_date") or item.get("booking_date")
        )
        if raw_date and str(raw_date)[:10] == date_iso:
            entry = item
            break
    if entry is None:
        try:
            day_name = _DAY_NAMES[date_cls.fromisoformat(date_iso).weekday()]
        except ValueError:
            return None
        for item in operation_times.get("regular") or []:  # type: ignore[union-attr]
            if isinstance(item, dict) and str(item.get("day") or "") == day_name:
                entry = item
                break
    if entry is None:
        return None
    if entry.get("is_open") is False:
        return []

    ranges: list[tuple[int, int]] = []
    for hour in entry.get("hours") or []:  # type: ignore[union-attr]
        if not isinstance(hour, dict):
            continue
        open_min = parse_hhmm(hour.get("open"))
        close_min = parse_hhmm(hour.get("close"))
        if open_min is not None and close_min is not None and close_min > open_min:
            ranges.append((open_min, close_min))
    return ranges


def status_for_ranges(
    *,
    is_past: bool,
    req_start: int,
    req_end: int,
    ranges: list[tuple[int, int]],
    field_exists: bool,
    data_age: float | None,
    stale_limit: int,
    booked: bool,
) -> str:
    """Status slot memakai rentang jam operasional venue (urutan SPECS §6.2)."""
    if is_past:
        return "past"
    if not field_exists:
        return "unknown"
    if not _contains(ranges, req_start, req_end):
        return "closed"
    if data_age is None or data_age > stale_limit:
        return "unknown"
    if booked:
        return "booked"
    return "available"


def next_available_ranges(
    *,
    req_start: int,
    ranges: list[tuple[int, int]],
    duration: int,
    session: int,
    busy: list[tuple[int, int]],
) -> str | None:
    """Waktu mulai paling awal saat lapangan bebas, di dalam rentang operasional."""
    step = session if session and session > 0 else 60
    for open_min, close_min in sorted(ranges):
        candidate = open_min
        while candidate + duration <= close_min:
            if candidate > req_start and not any(
                overlaps(candidate, candidate + duration, start, end)
                for start, end in busy
            ):
                return minutes_to_hhmm(candidate)
            candidate += step
    return None


class AvailabilityService:
    """Baca ketersediaan dari database, dengan pengambilan ulang on-demand."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        cfg: Config,
        *,
        coordinator: FetchCoordinator | None = None,
        token_file: object | None = None,
        operation_times_conn: sqlite3.Connection | None = None,
    ) -> None:
        self.conn = conn
        self.cfg = cfg
        self.coordinator = coordinator
        self.token_file = token_file
        # Cache ``operation_times`` dibaca dari koneksi yang sama dengan tempat
        # tabelnya ditulis (sandbox boleh memakai berkas terpisah).
        self.ot_conn = operation_times_conn if operation_times_conn is not None else conn
        # Pakai kunci yang sama dengan koordinator agar ``conn`` tidak dipakai
        # dua thread sekaligus (SPECS §8).
        self.db_lock = coordinator.db_lock if coordinator is not None else threading.Lock()

    # --- akses data ------------------------------------------------------
    def _sync_row(self, date: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT last_ok_at, last_attempt_at, fail_count FROM date_sync "
            "WHERE tenant_id = ? AND booking_date = ?",
            (self.cfg.tenant_id, date),
        ).fetchone()

    def age_seconds(self, date: str, now: datetime) -> float | None:
        row = self._sync_row(date)
        last_ok = _parse_ts(row["last_ok_at"]) if row is not None else None
        if last_ok is None:
            return None
        return max(0.0, (now - last_ok).total_seconds())

    def _field_entries(
        self, field_ids: list[int] | None
    ) -> list[tuple[int, sqlite3.Row | None]]:
        rows = self.conn.execute(
            "SELECT field_id, name, sport, session_duration, open_time, close_time "
            "FROM fields WHERE tenant_id = ? AND deleted_at IS NULL "
            "ORDER BY field_id",
            (self.cfg.tenant_id,),
        ).fetchall()
        by_id = {row["field_id"]: row for row in rows}
        if field_ids:
            return [(fid, by_id.get(fid)) for fid in field_ids]
        return [(row["field_id"], row) for row in rows]

    def default_duration(self, field_ids: list[int] | None) -> int:
        """Durasi bawaan: ``session_duration`` lapangan pertama, atau 60."""
        for _field_id, row in self._field_entries(field_ids):
            if row is not None:
                return row["session_duration"] or 60
        return 60

    def _busy(self, date: str, field_id: int) -> list[tuple[int, int]]:
        rows = self.conn.execute(
            "SELECT start_time, end_time, status FROM bookings "
            "WHERE tenant_id = ? AND booking_date = ? AND field_id = ? "
            "AND removed_at IS NULL",
            (self.cfg.tenant_id, date, field_id),
        ).fetchall()
        busy: list[tuple[int, int]] = []
        for row in rows:
            if not occupies(row["status"], self.cfg.free_statuses):
                continue
            start = parse_hhmm(row["start_time"])
            end = parse_hhmm(row["end_time"])
            if start is None or end is None:
                continue
            busy.append((start, end))
        return busy

    def _busy_grouped(
        self, date: str, field_ids: list[int]
    ) -> dict[int, list[tuple[int, int]]]:
        """Booking aktif satu tanggal untuk semua lapangan **dalam satu query**.

        Menggantikan pemanggilan ``_busy`` per lapangan (N+1) agar jumlah query
        tetap konstan berapa pun jumlah lapangan.
        """
        if not field_ids:
            return {}
        placeholders = ",".join("?" for _ in field_ids)
        rows = self.conn.execute(
            f"SELECT field_id, start_time, end_time, status FROM bookings "
            f"WHERE tenant_id = ? AND booking_date = ? AND removed_at IS NULL "
            f"AND field_id IN ({placeholders})",
            (self.cfg.tenant_id, date, *field_ids),
        ).fetchall()
        grouped: dict[int, list[tuple[int, int]]] = {}
        for row in rows:
            if not occupies(row["status"], self.cfg.free_statuses):
                continue
            start = parse_hhmm(row["start_time"])
            end = parse_hhmm(row["end_time"])
            if start is None or end is None:
                continue
            grouped.setdefault(int(row["field_id"]), []).append((start, end))
        return grouped

    def _operation_times(self) -> dict[str, object] | None:
        """Baca cache ``operation_times`` sekali (tanpa request ke AYO)."""
        try:
            return get_operation_times(
                self.ot_conn,
                self.cfg.avm_venue_id,
                tenant_id=self.cfg.tenant_id,
            )
        except Exception:  # noqa: BLE001 - cache rusak tidak boleh mematikan API
            return None

    def day_hours(self, date: str) -> tuple[list[tuple[int, int]] | None, str | None]:
        """Rentang jam efektif satu tanggal dari cache; ``updated_at`` cache."""
        operation_times = self._operation_times()
        ranges = resolve_ranges(operation_times, date)
        updated_at = operation_times.get("updated_at") if operation_times else None
        return ranges, (str(updated_at) if updated_at else None)

    # --- kesegaran dan pengambilan ulang (SPECS §6.5) --------------------
    def _maybe_fetch(
        self,
        now: datetime,
        row: sqlite3.Row | None,
        *,
        ignore_retry: bool = False,
    ) -> bool:
        """Boleh memanggil AYO sekarang?

        ``ignore_retry`` dipakai untuk permintaan eksplisit ``refresh=true``:
        jeda ``AVAIL_MIN_RETRY`` dilewati supaya tombol "muat ulang" dashboard
        benar-benar mengambil data baru — kecuali tanggal itu sedang dalam
        keadaan gagal berulang (``fail_count`` > 0), agar AYO yang bermasalah
        tidak dihujani permintaan.
        """
        if self.coordinator is None:
            return False
        if not self.coordinator.auth_allows(now):
            return False
        if row is not None and not ignore_retry:
            last_attempt = _parse_ts(row["last_attempt_at"])
            if last_attempt is not None and (
                now - last_attempt
            ).total_seconds() < self.cfg.avail_min_retry:
                return False
        return True

    async def ensure_fresh(self, date: str, *, force: bool = False) -> str:
        """Pastikan data ``date`` segar. Mengembalikan ``live``/``cache``/``stale``.

        Bila data tersimpan sudah ada tetapi lebih tua dari ``AVAIL_MAX_AGE``,
        permintaan **tidak** ditahan: dijawab segera sebagai ``"stale"`` sambil
        penyegaran berjalan di belakang (stale-while-revalidate, SPECS §6.5).
        Pengecualian — pemanggil menunggu hasil pengambilan bila:

        - ``force=True`` (dashboard minta data live, mis. tombol muat ulang), atau
        - tanggal itu belum punya data sama sekali (``last_ok_at`` kosong).
        """
        now = clock.now()

        def _plan() -> tuple[bool, bool, bool]:
            row = self._sync_row(date)
            last_ok = _parse_ts(row["last_ok_at"]) if row is not None else None
            has_data = last_ok is not None
            fresh = has_data and (
                (now - last_ok).total_seconds() <= self.cfg.avail_max_age
            )
            if fresh and not force:
                return True, False, has_data
            # force=True melewati jeda retry, kecuali ada kegagalan berulang.
            ignore_retry = force and (row is None or (row["fail_count"] or 0) == 0)
            want_fetch = self._maybe_fetch(
                now, row, ignore_retry=ignore_retry
            )
            return fresh, want_fetch, has_data

        coordinator = self.coordinator
        if coordinator is None:
            fresh, _want_fetch, _has_data = await db.run_blocking(
                _plan, lock=self.db_lock
            )
            return CACHE if fresh else STALE

        # Pemeriksaan kesegaran dan ``start`` harus berada di kunci per
        # tanggal yang sama dengan ``fetch``. Bila tidak, fetch pertama bisa
        # selesai sebelum pemanggil lain memanggil ``start``, lalu pemanggil
        # itu memulai fetch kedua untuk tanggal yang sama.
        async with coordinator.date_lock(date):
            fresh, want_fetch, has_data = await db.run_blocking(
                _plan, lock=self.db_lock
            )
            if fresh and not force:
                return CACHE
            if not want_fetch:
                return STALE

            emit_events = (
                await db.run_blocking(
                    db.get_state,
                    self.conn,
                    "baseline_done",
                    tenant_id=self.cfg.tenant_id,
                    lock=self.db_lock,
                )
            ) == "1"
            if has_data and not force:
                # Data lama tetap dipakai; penyegaran tidak menahan pemanggil.
                coordinator.start_background(date, emit_events=emit_events)
                return STALE
            task = coordinator.start(date, emit_events=emit_events)

        try:
            await asyncio.wait_for(
                asyncio.shield(task), timeout=self.cfg.avail_fetch_timeout
            )
            return LIVE
        except AuthError as exc:
            await self.coordinator.mark_auth_failed_async(now, type(exc).__name__)
            return STALE
        except AyoError as exc:
            await self.coordinator.mark_fetch_failure_async(
                date, now, type(exc).__name__
            )
            return STALE
        except asyncio.TimeoutError:
            return STALE
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - jangan sampai menular ke klien
            logger.error("avail fetch gagal date=%s error=%s", date, type(exc).__name__)
            return STALE

    # --- perhitungan -----------------------------------------------------
    def compute(
        self,
        date: str,
        time_str: str,
        duration: int | None,
        field_ids: list[int] | None,
        data_age: float | None,
    ) -> list[dict[str, object]]:
        req_start = parse_hhmm(time_str)
        if req_start is None:
            raise ValueError("time")
        venue_now = clock.venue_now()
        day = date_cls.fromisoformat(date)
        now_min = venue_now.hour * 60 + venue_now.minute
        is_past = day < venue_now.date() or (day == venue_now.date() and req_start < now_min)

        # Acuan jam: cache ``operation_times`` (level venue). Satu baca untuk
        # seluruh lapangan; tidak ada request AYO di jalur ini.
        ot_ranges = resolve_ranges(self._operation_times(), date)
        entries = self._field_entries(field_ids)
        busy_by_field = self._busy_grouped(date, [fid for fid, _row in entries])

        result: list[dict[str, object]] = []
        for field_id, row in entries:
            if row is None:
                result.append({"field_id": field_id, "name": "", "status": "unknown"})
                continue
            session = row["session_duration"] or 60
            dur = duration or session
            req_end = req_start + dur
            busy = busy_by_field.get(field_id, [])
            booked = any(
                overlaps(req_start, req_end, start, end) for start, end in busy
            )
            item: dict[str, object] = {
                "field_id": field_id,
                "name": row["name"],
                "status": "",
            }
            if ot_ranges is not None:
                status = status_for_ranges(
                    is_past=is_past,
                    req_start=req_start,
                    req_end=req_end,
                    ranges=ot_ranges,
                    field_exists=True,
                    data_age=data_age,
                    stale_limit=self.cfg.avail_stale_limit,
                    booked=booked,
                )
                item["status"] = status
                if status == "booked":
                    item["next_available"] = next_available_ranges(
                        req_start=req_start,
                        ranges=ot_ranges,
                        duration=dur,
                        session=session,
                        busy=busy,
                    )
                result.append(item)
                continue
            # Fallback: cache operation-times kosong → pakai jam lapangan.
            open_min = parse_hhmm(row["open_time"])
            close_min = parse_hhmm(row["close_time"])
            status = status_for(
                is_past=is_past,
                req_start=req_start,
                req_end=req_end,
                open_min=open_min,
                close_min=close_min,
                field_exists=True,
                data_age=data_age,
                stale_limit=self.cfg.avail_stale_limit,
                booked=booked,
            )
            item["status"] = status
            if status == "booked" and open_min is not None and close_min is not None:
                item["next_available"] = next_available(
                    req_start=req_start,
                    open_min=open_min,
                    close_min=close_min,
                    duration=dur,
                    session=session,
                    busy=busy,
                )
            result.append(item)
        return result

    def compute_day(
        self,
        date: str,
        duration: int | None,
        field_ids: list[int] | None,
        data_age: float | None,
    ) -> list[dict[str, object]]:
        venue_now = clock.venue_now()
        day = date_cls.fromisoformat(date)
        now_min = venue_now.hour * 60 + venue_now.minute
        date_is_past = day < venue_now.date()

        # Acuan jam: cache ``operation_times`` (level venue, per tanggal).
        ot_ranges = resolve_ranges(self._operation_times(), date)
        entries = self._field_entries(field_ids)
        busy_by_field = self._busy_grouped(date, [fid for fid, _row in entries])

        result: list[dict[str, object]] = []
        for field_id, row in entries:
            if row is None:
                result.append({"field_id": field_id, "name": "", "slots": []})
                continue
            session = row["session_duration"] or 60
            dur = duration or session
            busy = busy_by_field.get(field_id, [])
            if ot_ranges is not None:
                ranges = ot_ranges
            else:
                # Fallback: cache kosong → jam lapangan (perilaku lama).
                open_min = parse_hhmm(row["open_time"])
                close_min = parse_hhmm(row["close_time"])
                ranges = (
                    [(open_min, close_min)]
                    if open_min is not None and close_min is not None
                    else []
                )
            slots: list[dict[str, str]] = []
            for range_open, range_close in ranges:
                start = range_open
                while start + session <= range_close:
                    booked = any(overlaps(start, start + dur, s, e) for s, e in busy)
                    is_past = date_is_past or (
                        day == venue_now.date() and start < now_min
                    )
                    status = status_for_ranges(
                        is_past=is_past,
                        req_start=start,
                        req_end=start + dur,
                        ranges=ranges,
                        field_exists=True,
                        data_age=data_age,
                        stale_limit=self.cfg.avail_stale_limit,
                        booked=booked,
                    )
                    slots.append(
                        {"start": minutes_to_hhmm(start), "end": minutes_to_hhmm(start + session), "status": status}
                    )
                    start += session
            result.append({"field_id": field_id, "name": row["name"], "slots": slots})
        return result
