"""Test CRM P1 (docs/API_CRM.md, kontrak crm-6).

Data uji kecil dengan angka yang dihitung manual agar regresi metrik langsung
terlihat. Tidak ada jaringan; ``TestClient`` dengan scheduler dimatikan.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import api, clock, db

API_KEY = "k" * 40
HEADERS = {"X-API-Key": API_KEY}
TS = "2026-11-30T02:00:00Z"


def _insert_booking(
    conn,
    *,
    source: str,
    booking_id: int,
    date: str,
    field_id: int,
    start: str,
    end: str,
    customer: str,
    customer_id: int = 0,
    status: str = "FINISHED",
    price: int = 100000,
    removed_at: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO bookings (source, booking_id, booking_date, field_id, "
        "start_time, end_time, customer, customer_id, status, price, "
        "payment_method, payment_rule, addons, created_at, raw, first_seen_at, "
        "updated_at, removed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            source,
            booking_id,
            date,
            field_id,
            start,
            end,
            customer,
            customer_id,
            status,
            price,
            "Transfer",
            "BAYAR LUNAS",
            "Sewa Raket",
            TS,
            json.dumps({"id": booking_id}),
            TS,
            TS,
            removed_at,
        ),
    )


@pytest.fixture
def crm_db(tmp_path):
    conn = db.connect(str(tmp_path / "crm.db"))
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO fields (field_id, name, sport, session_duration, "
        "open_time, close_time, updated_at) VALUES "
        "(10479, 'Lapangan A', 'Padel', 60, '07:00', '23:00', ?), "
        "(10480, 'Lapangan B', 'Padel', 60, '07:00', '23:00', ?)",
        (TS, TS),
    )
    conn.execute(
        "INSERT INTO customers (customer_id, name, first_name, username, "
        "email, phone, latest_booking_date, total_booking_success, "
        "total_booking_cancelled, is_deleted_account, raw, first_seen_at, "
        "updated_at) VALUES (555, 'Sari Dewi', 'Sari', 'sari', "
        "'sari@contoh.test', '081234567890', '2026-11-25', 18, 1, 0, '{}', ?, ?)",
        (TS, TS),
    )

    # c:555 Sari: 1 kunjungan 2 jam, 1 kunjungan harga tidak diketahui,
    # 1 batal, 1 dihapus, 1 booking masa depan.
    _insert_booking(conn, source="order", booking_id=1, date="2026-11-25",
                    field_id=10479, start="20:00", end="21:00",
                    customer="Sari Dewi", customer_id=555, price=150000)
    _insert_booking(conn, source="order", booking_id=2, date="2026-11-25",
                    field_id=10479, start="21:00", end="22:00",
                    customer="Sari Dewi", customer_id=555, price=150000)
    _insert_booking(conn, source="reservation", booking_id=3, date="2026-11-10",
                    field_id=10480, start="09:00", end="10:00",
                    customer="Sari Dewi", customer_id=555, price=1)
    _insert_booking(conn, source="order", booking_id=4, date="2026-11-18",
                    field_id=10479, start="18:00", end="19:00",
                    customer="Sari Dewi", customer_id=555, status="CANCELLED")
    _insert_booking(conn, source="order", booking_id=5, date="2026-11-05",
                    field_id=10479, start="18:00", end="19:00",
                    customer="Sari Dewi", customer_id=555,
                    removed_at="2026-11-30T01:00:00Z")
    _insert_booking(conn, source="order", booking_id=6, date="2026-12-05",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Sari Dewi", customer_id=555, price=150000)

    # c:556 Bima: 4 kunjungan pembanding, 1 kunjungan periode ini.
    for index, day in enumerate(("2026-10-03", "2026-10-10", "2026-10-17", "2026-10-24")):
        _insert_booking(conn, source="order", booking_id=20 + index, date=day,
                        field_id=10479, start="20:00", end="21:00",
                        customer="Bima", customer_id=556)
    _insert_booking(conn, source="order", booking_id=24, date="2026-11-28",
                    field_id=10479, start="20:00", end="21:00",
                    customer="Bima", customer_id=556)

    # Tamu: nama sama setelah dirapikan.
    _insert_booking(conn, source="reservation", booking_id=30, date="2026-11-19",
                    field_id=10480, start="19:00", end="20:00",
                    customer="Budi Santoso")
    _insert_booking(conn, source="reservation", booking_id=31, date="2026-11-12",
                    field_id=10480, start="19:00", end="20:00",
                    customer="budi, santoso!")

    # c:557 Rina: terakhir bermain 15 Okt (46 hari).
    for index, day in enumerate(("2026-10-01", "2026-10-05", "2026-10-10", "2026-10-15")):
        _insert_booking(conn, source="order", booking_id=40 + index, date=day,
                        field_id=10479, start="10:00", end="11:00",
                        customer="Rina", customer_id=557)

    # c:558 Dinda: dua lapangan bersamaan -> play 60, court 120.
    _insert_booking(conn, source="order", booking_id=50, date="2026-11-15",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Dinda", customer_id=558, price=250000)
    _insert_booking(conn, source="order", booking_id=51, date="2026-11-15",
                    field_id=10480, start="10:00", end="11:00",
                    customer="Dinda", customer_id=558, price=250000)

    # c:559 Eka: stabil.
    _insert_booking(conn, source="order", booking_id=60, date="2026-10-01",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Eka", customer_id=559)
    _insert_booking(conn, source="order", booking_id=61, date="2026-11-02",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Eka", customer_id=559)

    # c:560 Fajar: pelanggan baru.
    _insert_booking(conn, source="order", booking_id=70, date="2026-11-29",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Fajar", customer_id=560)

    # c:561 Gita: turun dari 3 ke 1.
    for index, day in enumerate(("2026-10-05", "2026-10-12", "2026-10-19")):
        _insert_booking(conn, source="order", booking_id=80 + index, date=day,
                        field_id=10479, start="10:00", end="11:00",
                        customer="Gita", customer_id=561)
    _insert_booking(conn, source="order", booking_id=83, date="2026-11-22",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Gita", customer_id=561)

    # c:562 Hana: hanya booking masa depan.
    _insert_booking(conn, source="order", booking_id=90, date="2026-12-10",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Hana", customer_id=562)
    # c:563 Indra: hanya booking batal.
    _insert_booking(conn, source="order", booking_id=91, date="2026-11-20",
                    field_id=10479, start="10:00", end="11:00",
                    customer="Indra", customer_id=563, status="EXPIRED")
    conn.commit()
    try:
        yield conn
    finally:
        conn.close()


def _app(make_config, crm_db, tmp_path, **overrides):
    cfg = make_config(
        db_path=str(tmp_path / "crm.db"),
        api_key=API_KEY,
        **overrides,
    )
    return api.create_app(cfg, start_scheduler=False)


@pytest.fixture
def client(make_config, crm_db, tmp_path):
    clock.set_now_fn(lambda: datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc))
    app = _app(make_config, crm_db, tmp_path)
    with TestClient(app) as test_client:
        yield test_client


def _get(client, path, **params):
    response = client.get(path, headers=HEADERS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_meta_thresholds_and_capabilities(client):
    body = _get(client, "/crm/meta")
    assert body["definitions_version"] == "crm-6"
    assert body["timezone"] == "Asia/Makassar"
    assert body["data_window"]["history_start_date"] == "2026-10-01"
    assert body["data_window"]["today"] == "2026-11-30"
    assert body["capabilities"]["customer_contact"] is False
    assert body["capabilities"]["revenue"] == "partial"
    assert body["thresholds"]["inactive_days"] == 30
    coaching = [s for s in body["segments"] if s["key"] == "coaching"][0]
    assert coaching["available"] is False


def test_crm_requires_api_key(client):
    response = client.get("/crm/meta")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_crm_disabled_returns_403(make_config, crm_db, tmp_path):
    clock.set_now_fn(lambda: datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc))
    app = _app(make_config, crm_db, tmp_path, crm_enabled=False)
    with TestClient(app) as test_client:
        response = test_client.get("/crm/meta", headers=HEADERS)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "feature_disabled"


def test_summary_counts_and_activity(client):
    body = _get(client, "/crm/summary", period="30d")
    assert body["period"] == {
        "key": "30d",
        "from": "2026-11-01",
        "to": "2026-11-30",
        "days": 30,
        "clamped": False,
        "compare": {"from": "2026-10-02", "to": "2026-10-31", "days": 30},
    }
    customers = body["customers"]
    assert customers["total"] == 10
    assert customers["status_counts"] == {
        "new": 4,
        "active": 1,
        "declining": 2,
        "inactive": 1,
        "dormant": 2,
    }
    assert customers["active"] == 7
    assert customers["repeat"] == 2
    assert customers["reactivated"] == 1
    assert customers["inactive"] == 1

    activity = body["activity"]
    assert activity["visits"] == 9
    assert activity["slots"] == 11
    assert activity["play_minutes"] == 600
    assert activity["court_minutes"] == 660
    assert activity["cancelled_slots"] == 3
    assert activity["upcoming_visits"] == 2

    revenue = body["revenue"]
    assert revenue["total"] == 1_400_000
    assert revenue["coverage"] == {
        "visits_with_known_price": 8,
        "visits_total": 9,
        "pct": 88.9,
    }
    assert revenue["complete"] is False

    assert body["guests"] == {"distinct_names": 1, "slots": 2, "visits": 2}
    assert body["retention"]["repeat_rate_pct"] == 28.6
    assert body["retention"]["retention_pct"] == 66.7
    assert body["retention"]["reactivation_pct"] == 14.3
    assert body["trend"]["granularity"] == "day"
    assert len(body["trend"]["points"]) == 30
    assert body["trend"]["points"][-1]["total_customers"] == 8


def test_summary_trend_and_comparison(client):
    body = _get(client, "/crm/summary", period="30d")
    comparison = body["comparison"]
    assert comparison["active_customers"]["current"] == 7
    assert comparison["active_customers"]["previous"] == 3
    assert comparison["visits"]["current"] == 9
    assert comparison["visits"]["previous"] == 10
    assert comparison["new_customers"]["current"] == 4
    assert comparison["new_customers"]["previous"] == 2
    assert comparison["repeat_customers"]["current"] == 2
    assert comparison["repeat_customers"]["previous"] == 3
    assert comparison["revenue_total"]["current"] == 1_400_000
    assert comparison["revenue_total"]["previous"] == 1_000_000
    codes = {finding["code"] for finding in body["findings"]}
    assert "active_up" in codes


def test_customers_grouping_sort_and_contact(client):
    body = _get(client, "/crm/customers", limit=200)
    assert body["total"] == 10
    by_key = {row["customer_key"]: row for row in body["customers"]}
    sari = by_key["c:555"]
    assert sari["visits"] == 2
    assert sari["slots"] == 3
    assert sari["play_minutes"] == 180
    assert sari["revenue_total"] == 300000
    assert sari["revenue_complete"] is False
    assert sari["status"] == "new"
    assert sari["phone"] is None

    guest = by_key["g:budi-santoso"]
    assert guest["identity"] == "guest"
    assert guest["identity_verified"] is False
    assert guest["customer_id"] == 0
    assert guest["visits"] == 2
    dinda = by_key["c:558"]
    assert dinda["visits"] == 1
    assert dinda["slots"] == 2
    assert dinda["play_minutes"] == 60
    assert dinda["habit"]["visits_per_month"] == 1.0


def test_customers_filters_and_pagination(client):
    body = _get(client, "/crm/customers", status="declining", limit=1, offset=0)
    assert body["total"] == 2
    assert body["count"] == 1
    body = _get(client, "/crm/customers", include_guests=False)
    assert body["total"] == 9
    body = _get(client, "/crm/customers", q="sari")
    assert body["total"] == 1
    body = _get(client, "/crm/customers", min_visits=2, sort="name", order="asc")
    assert [row["customer_key"] for row in body["customers"]] == [
        "g:budi-santoso",
        "c:555",
    ]
    body = _get(client, "/crm/customers", segment="inactive")
    assert body["total"] == 1
    assert body["customers"][0]["customer_key"] == "c:557"


def test_customers_invalid_filters(client):
    response = client.get("/crm/customers", headers=HEADERS, params={"q": "a"})
    assert response.status_code == 422
    response = client.get(
        "/crm/customers", headers=HEADERS, params={"sort": "salah"}
    )
    assert response.status_code == 422
    response = client.get(
        "/crm/customers", headers=HEADERS, params={"period": "custom"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_period"


def test_profile_lifetime_and_follow_up(client):
    body = _get(client, "/crm/customers/c:555", period="30d")
    assert body["customer"]["name"] == "Sari Dewi"
    assert body["customer"]["username"] == "sari"
    assert body["customer"]["phone"] is None
    assert body["customer"]["ayo_lifetime"]["total_booking_success"] == 18
    assert body["activity"]["visits"] == 2
    assert body["activity"]["cancelled_slots"] == 2
    assert body["activity"]["upcoming_visits"] == 1
    assert body["revenue"]["total"] == 300000
    assert body["revenue"]["coverage"]["pct"] == 50.0
    assert body["status"] == "new"
    assert body["follow_up"]["recommended"] is False
    assert body["follow_up"]["priority_score"] == 0
    assert body["coaching"]["available"] is False
    assert body["monthly"] == [
        {
            "month": "2026-11",
            "visits": 2,
            "play_minutes": 180,
            "revenue_total": 300000,
            "cancelled_slots": 2,
        }
    ]
    assert len(body["recent_bookings"]) == 2
    assert body["recent_bookings"][0]["date"] == "2026-11-25"


def test_profile_follow_up_reasons(client):
    body = _get(client, "/crm/customers/c:556")
    codes = {reason["code"] for reason in body["follow_up"]["reasons"]}
    assert {"frequency_declined", "play_minutes_declined"} <= codes
    assert body["follow_up"]["priority_band"] in ("medium", "high")
    assert body["status"] == "declining"
    assert "declining" in body["segments"]


def test_profile_contact_when_enabled(make_config, crm_db, tmp_path):
    clock.set_now_fn(lambda: datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc))
    app = _app(make_config, crm_db, tmp_path, expose_customer_contact=True)
    with TestClient(app) as test_client:
        body = _get(test_client, "/crm/customers/c:555")
    assert body["customer"]["phone"] == "081234567890"
    assert body["customer"]["wa_link"] == "https://wa.me/6281234567890"
    assert body["customer"]["email"] == "sari@contoh.test"


def test_profile_unknown_returns_404(client):
    response = client.get("/crm/customers/c:999", headers=HEADERS)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_customer_bookings_contiguous_and_cancelled(client):
    body = _get(client, "/crm/customers/c:555/bookings", limit=200)
    assert body["total"] == 5
    by_date = {visit["date"]: visit for visit in body["visits"]}
    assert by_date["2026-12-05"]["counts_as_visit"] is True
    first = by_date["2026-11-25"]
    assert first["slots"] == 2
    assert first["play_minutes"] == 120
    assert first["counts_as_visit"] is True
    assert [v["counts_as_visit"] for v in body["visits"]].count(False) == 2

    body = _get(
        client, "/crm/customers/c:555/bookings", include_cancelled=False
    )
    assert body["total"] == 3
    assert {v["date"] for v in body["visits"]} == {
        "2026-11-10",
        "2026-11-25",
        "2026-12-05",
    }


def test_customer_activity_points_skip_before_history(client):
    body = _get(client, "/crm/customers/c:555/activity", months=3)
    assert [point["month"] for point in body["points"]] == ["2026-10", "2026-11"]
    assert body["points"][0]["visits"] == 0
    point = body["points"][1]
    assert point["visits"] == 2
    assert point["slots"] == 3
    assert point["cancelled_slots"] == 2
    assert point["upcoming_visits"] == 0


def test_customer_transactions_coverage(client):
    body = _get(client, "/crm/customers/c:555/transactions")
    assert body["summary"]["total"] == 300000
    assert body["summary"]["coverage"] == {
        "visits_with_known_price": 1,
        "visits_total": 2,
        "pct": 50.0,
    }
    assert body["total"] == 2
    body = _get(
        client, "/crm/customers/c:555/transactions", include_unknown=False
    )
    assert body["total"] == 1
    assert body["transactions"][0]["amount"] == 300000


def test_habits_summary_and_quadrants(client):
    body = _get(client, "/crm/habits", period="30d")
    assert body["summary"]["customers_analyzed"] == 7
    assert body["summary"]["total_play_minutes"] == 600
    assert body["summary"]["method"] == "median"
    assert body["total"] == 7
    assert body["quadrants"][0]["customers"] == 7
    assert body["changes"]["frequency_down"] == 3


def test_retention_risk_groups(client):
    body = _get(client, "/crm/retention", period="30d", months=3)
    assert body["summary"]["active_customers"] == 7
    assert body["summary"]["at_risk_customers"] == 4
    assert body["summary"]["retention_pct"] == 66.7
    groups = {group["key"]: group["customers"] for group in body["risk_groups"]}
    assert groups["inactive"] == 1
    assert groups["frequency_declined"] == 2
    assert groups["other"] == 1
    assert sum(groups.values()) == 4
    assert body["trend"]["points"][-1]["month"] == "2026-11"


def test_period_custom_clamped_and_partial(client):
    body = _get(
        client,
        "/crm/summary",
        period="custom",
        **{"from": "2026-01-01", "to": "2026-12-31"},
    )
    assert body["period"]["clamped"] is True
    assert body["period"]["to"] == "2026-11-30"
    assert body["data_window"]["partial"] is True
    assert "history_partial" in {f["code"] for f in body["findings"]}


def test_period_invalid(client):
    response = client.get(
        "/crm/summary",
        headers=HEADERS,
        params={"period": "custom", "from": "2026-11-30", "to": "2026-11-01"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_period"


def test_booking_windows_do_not_double_count_play_minutes(client):
    body = _get(client, "/crm/customers/c:558/bookings")
    visit = body["visits"][0]
    assert visit["slots"] == 2
    assert visit["court_count"] == 2
    assert visit["play_minutes"] == 60
    # court_minutes tidak diekspos di endpoint bookings; dicek lewat summary.
    summary = _get(client, "/crm/summary")
    assert summary["activity"]["court_minutes"] == 660
