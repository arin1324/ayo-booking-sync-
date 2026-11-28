"""Kesiapan multi-tenant: skema ber-tenant, migrasi database lama, isolasi.

T1x baru — bukan bagian daftar SPECS §11 yang lama, tetapi mengunci janji
"tidak perlu rombak total" saat venue kedua ditambahkan.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import api, db, sync

TS = "2026-11-23T02:00:00Z"
API_KEY = "t" * 40

# Skema LAMA (sebelum tenant_id) untuk menguji migrasi.
OLD_SCHEMA = """
CREATE TABLE fields (
  field_id INTEGER PRIMARY KEY, name TEXT NOT NULL, sport TEXT,
  session_duration INTEGER NOT NULL DEFAULT 60, open_time TEXT NOT NULL,
  close_time TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE bookings (
  source TEXT NOT NULL, booking_id INTEGER NOT NULL, booking_date TEXT NOT NULL,
  field_id INTEGER NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
  customer TEXT NOT NULL DEFAULT '', customer_id INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT '', price INTEGER NOT NULL DEFAULT 0,
  payment_method TEXT NOT NULL DEFAULT '', payment_rule TEXT NOT NULL DEFAULT '',
  addons TEXT NOT NULL DEFAULT '', created_at TEXT, raw TEXT NOT NULL,
  first_seen_at TEXT NOT NULL, updated_at TEXT NOT NULL, removed_at TEXT,
  PRIMARY KEY (source, booking_id)
);
CREATE TABLE booking_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
  event TEXT NOT NULL CHECK (event IN ('created','updated','removed','restored')),
  source TEXT NOT NULL, booking_id INTEGER NOT NULL, booking_date TEXT NOT NULL,
  field_id INTEGER NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
  customer TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT ''
);
CREATE TABLE date_sync (
  booking_date TEXT PRIMARY KEY, last_ok_at TEXT, last_attempt_at TEXT,
  fail_count INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE customers (
  customer_id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
  first_name TEXT NOT NULL DEFAULT '', username TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
  latest_booking_date TEXT, total_booking_success INTEGER NOT NULL DEFAULT 0,
  total_booking_cancelled INTEGER NOT NULL DEFAULT 0,
  is_deleted_account INTEGER NOT NULL DEFAULT 0, deleted_date TEXT,
  raw TEXT NOT NULL, first_seen_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  missed_syncs INTEGER NOT NULL DEFAULT 0, removed_at TEXT
);
"""


def _seed_old_db(conn) -> None:
    conn.executescript(OLD_SCHEMA)
    with conn:
        conn.execute(
            "INSERT INTO fields (field_id, name, sport, session_duration, "
            "open_time, close_time, updated_at) VALUES "
            "(10479, 'Lapangan A', 'Padel', 60, '07:00', '22:00', ?)",
            (TS,),
        )
        conn.execute(
            "INSERT INTO bookings (source, booking_id, booking_date, field_id, "
            "start_time, end_time, customer, customer_id, status, price, "
            "payment_method, payment_rule, addons, created_at, raw, "
            "first_seen_at, updated_at, removed_at) "
            "VALUES ('order', 1001, '2026-11-23', 10479, '08:00', '09:00', "
            "'Pelanggan Lama', 555, 'FINISHED', 100000, '', '', '', ?, ?, ?, ?, NULL)",
            (TS, json.dumps({"id": 1001}), TS, TS),
        )
        conn.execute(
            "INSERT INTO booking_events (ts, event, source, booking_id, "
            "booking_date, field_id, start_time, end_time, customer, status) "
            "VALUES (?, 'created', 'order', 1001, '2026-11-23', 10479, "
            "'08:00', '09:00', 'Pelanggan Lama', 'FINISHED')",
            (TS,),
        )
        conn.execute(
            "INSERT INTO date_sync (booking_date, last_ok_at, last_attempt_at, "
            "fail_count, last_error) VALUES ('2026-11-23', ?, ?, 0, '')",
            (TS, TS),
        )
        conn.execute(
            "INSERT INTO sync_state (key, value) VALUES ('baseline_done', '1')"
        )
        conn.execute(
            "INSERT INTO customers (customer_id, name, raw, first_seen_at, "
            "updated_at) VALUES (555, 'Pelanggan Lama', ?, ?, ?)",
            (json.dumps({"id": 555}), TS, TS),
        )


def test_fresh_schema_is_tenant_aware(conn):
    for table in (
        "tenants",
        "venue_credentials",
        "fields",
        "bookings",
        "booking_events",
        "date_sync",
        "sync_state",
        "customers",
    ):
        assert db._columns(conn, table), table
    for table in (
        "fields",
        "bookings",
        "booking_events",
        "date_sync",
        "sync_state",
        "customers",
    ):
        assert "tenant_id" in db._columns(conn, table), table
    assert db.pending_migrations(conn) == []


def test_legacy_database_is_migrated_without_data_loss(tmp_path):
    path = tmp_path / "legacy.db"
    conn = db.connect(str(path))
    try:
        _seed_old_db(conn)
        assert db.pending_migrations(conn) == [
            "fields",
            "bookings",
            "booking_events",
            "date_sync",
            "sync_state",
            "customers",
        ]

        db.init_schema(conn)

        assert db.pending_migrations(conn) == []
        # Semua baris lama dipertahankan dan diberi tenant 1.
        assert conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
        row = conn.execute(
            "SELECT tenant_id, customer FROM bookings WHERE booking_id = 1001"
        ).fetchone()
        assert row["tenant_id"] == 1 and row["customer"] == "Pelanggan Lama"
        assert (
            conn.execute(
                "SELECT value FROM sync_state WHERE tenant_id = 1 "
                "AND key = 'baseline_done'"
            ).fetchone()[0]
            == "1"
        )
        assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM tenants").fetchone()[0] == 1
        # Cadangan dibuat sebelum migrasi.
        assert list(tmp_path.glob("*.pre-tenant-*.bak"))
        # Kunci utama kini menyertakan tenant: ID sama boleh ada di dua venue.
        with conn:
            conn.execute(
                "INSERT INTO bookings (tenant_id, source, booking_id, "
                "booking_date, field_id, start_time, end_time, raw, "
                "first_seen_at, updated_at) VALUES "
                "(2, 'order', 1001, '2026-11-23', 10479, '08:00', '09:00', "
                "'{}', ?, ?)",
                (TS, TS),
            )
        assert conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 2
    finally:
        conn.close()


def _booking(booking_id: int, customer: str) -> dict:
    return {
        "id": booking_id,
        "field_id": 10479,
        "user_id": 0,
        "user_name": customer,
        "start_time": "09:00:00",
        "end_time": "10:00:00",
        "created_at": None,
        "status": "FINISHED",
        "final_status": "FINISHED",
        "total_price": 1,
        "payment_method": "",
        "payment_rule": "",
        "source_table": "order",
        "add_on_group_name": None,
    }


def _snapshot(customer: str, booking_id: int = 9001) -> list[dict]:
    return [
        {
            "field_id": 10479,
            "field_name": "Lapangan A",
            "sport_name": "Padel",
            "session_duration": 60,
            "start_time": "07:00:00",
            "end_time": "22:00:00",
            "data": [_booking(booking_id, customer)],
        }
    ]


def test_snapshot_isolated_between_tenants(conn):
    date = "2026-11-24"
    sync.apply_snapshot(
        conn, date, _snapshot("Tenant Satu"), emit_events=False, ts=TS, tenant_id=1
    )
    sync.apply_snapshot(
        conn, date, _snapshot("Tenant Dua"), emit_events=False, ts=TS, tenant_id=2
    )

    rows = {
        r["tenant_id"]: r["customer"]
        for r in conn.execute(
            "SELECT tenant_id, customer FROM bookings WHERE booking_id = 9001"
        )
    }
    assert rows == {1: "Tenant Satu", 2: "Tenant Dua"}

    # Memperbarui tenant 1 tidak menyentuh tenant 2.
    sync.apply_snapshot(
        conn,
        date,
        _snapshot("Tenant Satu Baru"),
        emit_events=False,
        ts="2026-11-23T03:00:00Z",
        tenant_id=1,
    )
    rows = {
        r["tenant_id"]: r["customer"]
        for r in conn.execute(
            "SELECT tenant_id, customer FROM bookings WHERE booking_id = 9001"
        )
    }
    assert rows == {1: "Tenant Satu Baru", 2: "Tenant Dua"}


def test_state_isolated_between_tenants(conn):
    db.set_state(conn, "baseline_done", "1", tenant_id=1)
    assert db.get_state(conn, "baseline_done", tenant_id=1) == "1"
    assert db.get_state(conn, "baseline_done", tenant_id=2) is None


def test_schedule_api_returns_only_own_tenant(tmp_path, make_config):
    path = tmp_path / "tenant-api.db"
    conn = db.connect(str(path))
    db.init_schema(conn)
    with conn:
        for tenant in (1, 2):
            conn.execute(
                "INSERT INTO fields (tenant_id, field_id, name, sport, "
                "session_duration, open_time, close_time, updated_at) "
                "VALUES (?, 10479, ?, 'Padel', 60, '07:00', '22:00', ?)",
                (tenant, f"Lapangan tenant {tenant}", TS),
            )
            conn.execute(
                "INSERT INTO bookings (tenant_id, source, booking_id, "
                "booking_date, field_id, start_time, end_time, customer, "
                "raw, first_seen_at, updated_at) "
                "VALUES (?, 'order', 1001, '2026-11-23', 10479, '08:00', "
                "'09:00', ?, '{}', ?, ?)",
                (tenant, f"Pelanggan tenant {tenant}", TS, TS),
            )
    conn.close()

    cfg = make_config(db_path=str(path), api_key=API_KEY)
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        body = client.get(
            "/schedule",
            params={"from": "2026-11-23", "to": "2026-11-23"},
            headers={"X-API-Key": API_KEY},
        ).json()
    assert body["count"] == 1
    assert body["bookings"][0]["customer"] == "Pelanggan tenant 1"
    assert body["bookings"][0]["field_name"] == "Lapangan tenant 1"