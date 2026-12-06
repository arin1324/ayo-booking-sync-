"""Ketersediaan memakai acuan ``operation-times`` per hari (M4 lanjutan).

Menguji:
- jam efektif per tanggal (hari kerja vs Minggu),
- hari tutup (``is_open=false``),
- beberapa rentang jam dalam sehari,
- override ``specific`` per tanggal,
- fallback ke ``fields`` bila cache kosong,
- query booking konstan (tanpa N+1).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import api, clock, db
from app.availability import AvailabilityService

API_KEY = "a" * 40
# 2026-11-23 06:00 WITA; hari Senin.
NOW = datetime(2026, 11, 22, 22, 0, tzinfo=timezone.utc)
MONDAY = "2026-11-23"
SUNDAY = "2026-12-06"
TS = "2026-11-23T00:00:00Z"

REGULAR = [
    {"day": "Senin", "is_open": True, "hours": [{"id": 1, "open": "08:00", "close": "22:00"}]},
    {"day": "Selasa", "is_open": True, "hours": [{"id": 2, "open": "08:00", "close": "22:00"}]},
    {"day": "Rabu", "is_open": True, "hours": [{"id": 3, "open": "08:00", "close": "22:00"}]},
    {"day": "Kamis", "is_open": True, "hours": [{"id": 4, "open": "08:00", "close": "22:00"}]},
    {"day": "Jum'at", "is_open": True, "hours": [{"id": 5, "open": "08:00", "close": "22:00"}]},
    {"day": "Sabtu", "is_open": True, "hours": [{"id": 6, "open": "08:00", "close": "22:00"}]},
    {"day": "Minggu", "is_open": True, "hours": [{"id": 7, "open": "08:00", "close": "21:00"}]},
]

EMPTY_OK = {
    "error": False,
    "message": "Berhasil",
    "data": [],
    "status_code": 200,
    "signature": None,
    "execution_time": 0.0,
}


def _seed_fields(db_path: str, count: int = 1, *, open_time: str = "07:00", close_time: str = "22:00") -> None:
    conn = db.connect(db_path)
    db.init_schema(conn)
    with conn:
        for index in range(count):
            conn.execute(
                "INSERT INTO fields (field_id, name, sport, session_duration, "
                "open_time, close_time, updated_at) VALUES (?, ?, 'Padel', 60, ?, ?, ?)",
                (10479 + index, f"Lapangan {index}", open_time, close_time, TS),
            )
    conn.close()


def _seed_operation_times(
    db_path: str,
    regular: list[dict[str, object]],
    specific: list[dict[str, object]] | None = None,
    *,
    venue_id: int = 3749,
) -> None:
    conn = db.connect(db_path)
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT INTO operation_times (tenant_id, venue_id, regular, specific, "
            "updated_at) VALUES (1, ?, ?, ?, ?) "
            "ON CONFLICT(tenant_id, venue_id) DO UPDATE SET "
            "regular = excluded.regular, specific = excluded.specific, "
            "updated_at = excluded.updated_at",
            (venue_id, json.dumps(regular), json.dumps(specific or []), TS),
        )
    conn.close()


def _service(db_path: str, cfg) -> AvailabilityService:
    conn = db.connect(db_path)
    db.init_schema(conn)
    return AvailabilityService(conn, cfg)


def _slots(service: AvailabilityService, date: str) -> list[dict[str, str]]:
    return service.compute_day(date, None, None, 5)[0]["slots"]  # type: ignore[return-value]


def test_weekday_and_sunday_use_operation_times(tmp_path, make_config):
    db_path = str(tmp_path / "ot.db")
    _seed_fields(db_path)
    _seed_operation_times(db_path, REGULAR)
    cfg = make_config(db_path=db_path)
    clock.set_now_fn(lambda: NOW)
    service = _service(db_path, cfg)

    monday = _slots(service, MONDAY)
    assert len(monday) == 14  # 08:00..22:00
    assert monday[0]["start"] == "08:00"
    assert monday[-1] == {"start": "21:00", "end": "22:00", "status": "available"}

    sunday = _slots(service, SUNDAY)
    assert len(sunday) == 13  # 08:00..21:00
    assert sunday[-1] == {"start": "20:00", "end": "21:00", "status": "available"}


def test_closed_day(tmp_path, make_config):
    db_path = str(tmp_path / "closed.db")
    _seed_fields(db_path)
    regular = [dict(item) for item in REGULAR]
    regular[-1] = {"day": "Minggu", "is_open": False, "hours": []}
    _seed_operation_times(db_path, regular)
    cfg = make_config(db_path=db_path)
    clock.set_now_fn(lambda: NOW)
    service = _service(db_path, cfg)

    assert _slots(service, SUNDAY) == []
    result = service.compute(SUNDAY, "10:00", 60, [10479], 5)
    assert result[0]["status"] == "closed"


def test_multiple_ranges(tmp_path, make_config):
    db_path = str(tmp_path / "ranges.db")
    _seed_fields(db_path)
    regular = [dict(item) for item in REGULAR]
    regular[0] = {
        "day": "Senin",
        "is_open": True,
        "hours": [{"open": "08:00", "close": "12:00"}, {"open": "16:00", "close": "22:00"}],
    }
    _seed_operation_times(db_path, regular)
    cfg = make_config(db_path=db_path)
    clock.set_now_fn(lambda: NOW)
    service = _service(db_path, cfg)

    starts = [slot["start"] for slot in _slots(service, MONDAY)]
    assert starts == ["08:00", "09:00", "10:00", "11:00", "16:00", "17:00", "18:00", "19:00", "20:00", "21:00"]
    assert service.compute(MONDAY, "13:00", 60, [10479], 5)[0]["status"] == "closed"


def test_specific_override(tmp_path, make_config):
    db_path = str(tmp_path / "specific.db")
    _seed_fields(db_path)
    specific = [
        {"date": MONDAY, "is_open": True, "hours": [{"open": "10:00", "close": "12:00"}]}
    ]
    _seed_operation_times(db_path, REGULAR, specific)
    cfg = make_config(db_path=db_path)
    clock.set_now_fn(lambda: NOW)
    service = _service(db_path, cfg)

    starts = [slot["start"] for slot in _slots(service, MONDAY)]
    assert starts == ["10:00", "11:00"]


def test_fallback_to_fields_without_cache(tmp_path, make_config):
    db_path = str(tmp_path / "fallback.db")
    _seed_fields(db_path, open_time="07:00", close_time="22:00")
    cfg = make_config(db_path=db_path)
    clock.set_now_fn(lambda: NOW)
    service = _service(db_path, cfg)

    slots = _slots(service, MONDAY)
    assert len(slots) == 15
    assert slots[0]["start"] == "07:00"
    assert slots[-1]["start"] == "21:00"


class _CountingConn:
    """Proxy koneksi untuk menghitung query ke tabel bookings."""

    def __init__(self, conn):
        self._conn = conn
        self.bookings_queries = 0

    def execute(self, sql, params=()):  # noqa: ANN001
        if "FROM bookings" in sql:
            self.bookings_queries += 1
        return self._conn.execute(sql, params)


def test_no_n_plus_one_bookings_query(tmp_path, make_config):
    db_path = str(tmp_path / "nplus.db")
    _seed_fields(db_path, count=6)
    _seed_operation_times(db_path, REGULAR)
    cfg = make_config(db_path=db_path)
    clock.set_now_fn(lambda: NOW)

    conn = db.connect(db_path)
    db.init_schema(conn)
    counting = _CountingConn(conn)
    service = AvailabilityService(counting, cfg, operation_times_conn=counting)  # type: ignore[arg-type]
    fields = service.compute_day(MONDAY, None, None, 5)
    assert len(fields) == 6
    assert counting.bookings_queries == 1
    conn.close()


def test_day_endpoint_exposes_effective_hours(tmp_path, make_config):
    db_path = str(tmp_path / "api.db")
    _seed_fields(db_path)
    _seed_operation_times(db_path, REGULAR)
    conn = db.connect(db_path)
    with conn:
        conn.execute(
            "INSERT INTO date_sync (tenant_id, booking_date, last_ok_at, "
            "last_attempt_at, fail_count, last_error) VALUES (1, ?, ?, ?, 0, '') "
            "ON CONFLICT(tenant_id, booking_date) DO UPDATE SET "
            "last_ok_at = excluded.last_ok_at, last_attempt_at = excluded.last_attempt_at",
            (MONDAY, clock.utc_iso(NOW), clock.utc_iso(NOW)),
        )
    conn.close()

    cfg = make_config(db_path=db_path, api_key=API_KEY)
    clock.set_now_fn(lambda: NOW)
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as tc:
        body = tc.get(
            "/schedule/availability/day",
            params={"date": MONDAY},
            headers={"X-API-Key": API_KEY},
        ).json()

    assert body["schedule_source"] == "operation_times"
    assert body["hours"] == [{"open": "08:00", "close": "22:00"}]
    assert body["fields"][0]["slots"][-1]["start"] == "21:00"