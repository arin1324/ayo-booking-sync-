"""Sinkronisasi tabel fields lokal dari AVM field-list."""

from __future__ import annotations

import json
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app import api
from app.ayo_avm import AvmClient
from app.fields_sync import (
    normalize_specific_prices,
    sync_field_detail,
    sync_fields,
    upsert_fields,
)
from tests.mock_ayo import MockAyo

API_KEY = "k" * 32
TOKEN = "TOKEN-UJI"
TS = "2026-12-01T00:00:00Z"
TS2 = "2026-12-01T01:00:00Z"

FIELD = {
    "id": 1686,
    "name": "Lapangan D",
    "description": "indoor",
    "base_price": 250000,
    "strike_price": 300000,
    "is_active": 1,
    "field_type": "indoor",
    "field_mat_type": "rumput",
    "sport_ids": [12],
    "duration_per_session": 60,
    "images": [{"id": 2440}],
    "status": "ACTIVE",
}

OK_BODY = {"error": False, "message": "Berhasil Mengambil Data", "status_code": 200}


@pytest.fixture
def mock() -> MockAyo:
    server = MockAyo().start()
    try:
        yield server
    finally:
        server.stop()


def _row(conn, field_id: int = 1686):
    return conn.execute(
        "SELECT * FROM fields WHERE tenant_id = 1 AND field_id = ?", (field_id,)
    ).fetchone()


def test_init_schema_adds_missing_columns_to_old_table(tmp_path):
    import sqlite3

    from app import db

    connection = sqlite3.connect(str(tmp_path / "old.db"))
    connection.execute(
        "CREATE TABLE fields (tenant_id INTEGER NOT NULL DEFAULT 1, "
        "field_id INTEGER NOT NULL, name TEXT NOT NULL, sport TEXT, "
        "session_duration INTEGER NOT NULL DEFAULT 60, open_time TEXT NOT NULL, "
        "close_time TEXT NOT NULL, updated_at TEXT NOT NULL, "
        "PRIMARY KEY (tenant_id, field_id))"
    )
    connection.commit()

    db.init_schema(connection)  # menambah kolom yang belum ada
    db.init_schema(connection)  # idempoten
    columns = {row[1] for row in connection.execute("PRAGMA table_info(fields)")}
    assert {
        "base_price",
        "specific_prices",
        "holiday_prices",
        "special_notes",
        "is_active",
        "is_web",
        "sport_ids",
        "images",
        "image_ids",
        "deleted_at",
        "managed_at",
    } <= columns
    connection.close()


def test_upsert_inserts_management_columns(conn):
    summary = upsert_fields(conn, [FIELD], ts=TS, tenant_id=1)
    assert summary == {"created": 1, "updated": 0, "total": 1}
    row = _row(conn)
    assert row["name"] == "Lapangan D"
    assert row["base_price"] == 250000
    assert row["strike_price"] == 300000
    assert row["is_active"] == 1
    assert row["sport_ids"] == "[12]"
    assert row["image_id"] == 2440
    assert row["managed_at"] == TS


def test_upsert_updates_existing_row(conn):
    upsert_fields(conn, [FIELD], ts=TS, tenant_id=1)
    changed = {**FIELD, "name": "Lapangan D Baru", "base_price": 275000}
    summary = upsert_fields(conn, [changed], ts=TS2, tenant_id=1)
    assert summary == {"created": 0, "updated": 1, "total": 1}
    row = _row(conn)
    assert row["name"] == "Lapangan D Baru"
    assert row["base_price"] == 275000
    assert row["managed_at"] == TS2


def test_upsert_stores_price_details(conn):
    listing = {
        **FIELD,
        "specific_prices": [{"day": 1, "price": 200000}],
        "holiday_prices": [{"date": "2026-12-25", "price": 300000}],
        "special_notes": "catatan harga",
        "is_duplicate": 1,
        "is_web": False,
    }
    upsert_fields(conn, [listing], ts=TS, tenant_id=1)
    row = _row(conn)
    assert row["specific_prices"] == '[{"day":1,"price":200000}]'
    assert row["holiday_prices"] == '[{"date":"2026-12-25","price":300000}]'
    assert row["special_notes"] == "catatan harga"
    assert row["is_duplicate"] == 1
    assert row["is_web"] == 0


def test_normalize_specific_prices_read_shape():
    day_slot = json.dumps(
        [
            {"day": "Senin", "is_open": True, "hours": [{"start": "08:00", "end": "10:00"}]},
            {"day": "Selasa", "is_open": False},
        ]
    )
    items = [
        {
            "id": 128,
            "title": "special probe",
            "price": 250000,
            "day_slot": day_slot,
            "day_slot_before": None,
        }
    ]
    normalized = normalize_specific_prices(items)
    assert normalized[0]["special_price_slots"][0]["day"] == "Senin"
    assert normalized[0]["special_price_slots"][0]["hours"] == [
        {"start": "08:00", "end": "10:00"}
    ]
    assert "day_slot" not in normalized[0]
    assert "day_slot_before" not in normalized[0]
    assert len(normalized[0]["days"]) == 7


def test_upsert_stores_all_images_in_priority_order(conn):
    listing = {
        **FIELD,
        "images": [
            {"id": 2441, "priority": 2},
            {"id": 2440, "priority": 1},
            {"id": 2442, "priority": 3},
        ],
    }
    upsert_fields(conn, [listing], ts=TS, tenant_id=1)
    row = _row(conn)
    assert row["image_id"] == 2440
    assert row["image_ids"] == "[2440,2441,2442]"
    assert json.loads(row["images"]) == listing["images"]


def test_upsert_preserves_price_details_when_listing_omits_them(conn):
    listing = {
        **FIELD,
        "specific_prices": [{"day": 1, "price": 200000}],
        "holiday_prices": [{"date": "2026-12-25", "price": 300000}],
        "special_notes": "catatan harga",
        "is_web": False,
    }
    upsert_fields(conn, [listing], ts=TS, tenant_id=1)
    # field-list berikutnya tidak memuat kunci harga khusus; nilai lama harus tetap.
    upsert_fields(conn, [{**FIELD, "name": "Lapangan D Baru"}], ts=TS2, tenant_id=1)
    row = _row(conn)
    assert row["specific_prices"] == '[{"day":1,"price":200000}]'
    assert row["holiday_prices"] == '[{"date":"2026-12-25","price":300000}]'
    assert row["special_notes"] == "catatan harga"
    assert row["is_web"] == 0


def test_sync_field_detail_stores_specific_prices(conn, mock: MockAyo):
    upsert_fields(conn, [FIELD], ts=TS, tenant_id=1)
    detail = {
        **FIELD,
        "specific_prices": [{"title": "Special Price", "price": 135000}],
    }
    mock.set_json({**OK_BODY, "data": detail})
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    summary = sync_field_detail(
        conn, client, 1330, 1686, ts=TS2, tenant_id=1
    )
    assert summary == {"created": 0, "updated": 1, "total": 1}
    row = _row(conn)
    assert row["specific_prices"] == '[{"title":"Special Price","price":135000}]'


def test_sync_fields_with_detail_fetches_each_field(conn, mock: MockAyo):
    detail = {
        **FIELD,
        "specific_prices": [{"title": "Special Price", "price": 135000}],
    }

    def responder(path: str):
        route = unquote(path)
        if "field-list" in route:
            return (
                200,
                json.dumps({**OK_BODY, "data": [FIELD]}).encode(),
                "application/json",
            )
        if "/field/1686" in route:
            return (
                200,
                json.dumps({**OK_BODY, "data": detail}).encode(),
                "application/json",
            )
        return 404, b"{}", "application/json"

    mock.set_responder(responder)
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    summary = sync_fields(
        conn, client, 1330, ts=TS, tenant_id=1, with_detail=True
    )
    assert summary["detail_ok"] == 1
    assert summary["detail_failed"] == 0
    assert _row(conn)["specific_prices"] == (
        '[{"title":"Special Price","price":135000}]'
    )


def test_upsert_reads_sports_and_desc_points(conn):
    """field-list menaruh olahraga di ``sports`` dan jenis di ``desc_points``."""

    listing = {
        "id": 1664,
        "name": "Padel #1",
        "description": "indoor",
        "base_price": 200000,
        "strike_price": 0,
        "is_active": 1,
        "duration_per_session": 60,
        "sports": [{"id": 12, "name": "Padel"}],
        "desc_points": [
            {"id": 1, "title": "Jenis lapangan", "content": "indoor"},
            {"id": 2, "title": "Jenis Alas", "content": "sintetis"},
        ],
        "images": [{"id": 2440}],
        "status": "ACTIVE",
    }
    upsert_fields(conn, [listing], ts=TS, tenant_id=1)
    row = _row(conn, 1664)
    assert row["sport"] == "Padel"
    assert row["sport_ids"] == "[12]"
    assert row["field_type"] == "indoor"
    assert row["field_mat_type"] == "sintetis"
    assert row["image_id"] == 2440


def test_sync_does_not_overwrite_schedule_times(conn):
    conn.execute(
        "INSERT INTO fields (tenant_id, field_id, name, sport, session_duration, "
        "open_time, close_time, updated_at) VALUES (1, 1686, 'Lama', 'Padel', 60, "
        "'08:00', '23:00', ?)",
        (TS,),
    )
    conn.commit()
    upsert_fields(conn, [FIELD], ts=TS2, tenant_id=1)
    row = _row(conn)
    assert row["open_time"] == "08:00"
    assert row["close_time"] == "23:00"


def test_sync_fields_calls_field_list(conn, mock: MockAyo):
    mock.set_json({**OK_BODY, "data": [FIELD]})
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    summary = sync_fields(conn, client, 1330, ts=TS, tenant_id=1)
    assert summary["created"] == 1
    path = mock.requests[-1]
    assert "/api/v2/venue_booking/path" in path
    assert "field-list" in path
    assert "mobile_token=" in path


def test_sync_marks_missing_fields_deleted(conn, mock: MockAyo):
    other = {**FIELD, "id": 1687, "name": "Lapangan E"}
    upsert_fields(conn, [FIELD, other], ts=TS, tenant_id=1)
    mock.set_json({**OK_BODY, "data": [FIELD]})
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    summary = sync_fields(conn, client, 1330, ts=TS2, tenant_id=1)
    assert summary["deleted"] == 1
    row = _row(conn, 1687)
    assert row["deleted_at"] == TS2
    assert row["is_active"] == 0
    # Lapangan yang masih ada tidak ikut ditandai.
    assert _row(conn, 1686)["deleted_at"] is None


def test_sync_empty_list_does_not_mark_all_deleted(conn, mock: MockAyo):
    upsert_fields(conn, [FIELD], ts=TS, tenant_id=1)
    mock.set_json({**OK_BODY, "data": []})
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    summary = sync_fields(conn, client, 1330, ts=TS2, tenant_id=1)
    assert summary["deleted"] == 0
    assert _row(conn)["deleted_at"] is None


def _app(make_config, mock: MockAyo, tmp_path, **overrides):
    token_file = tmp_path / "avm_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        api_key=API_KEY,
        avm_base_url=mock.root_url,
        avm_token_file=str(token_file),
        **overrides,
    )
    return api.create_app(cfg, start_scheduler=False)


def test_endpoint_sync_success_and_detail(make_config, mock, tmp_path):
    mock.set_json({**OK_BODY, "data": [FIELD]})
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        assert response.status_code == 200
        body = response.json()
        assert body["synced"] is True
        assert body["created"] == 1
        assert body["total"] == 1

        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert detail[0]["field_id"] == 1686
        assert detail[0]["base_price"] == 250000
        assert detail[0]["sport_ids"] == [12]
        assert detail[0]["image_id"] == 2440

        plain = client.get("/fields", headers={"X-API-Key": API_KEY}).json()["fields"]
        assert plain[0] == {
            "field_id": 1686,
            "name": "Lapangan D",
            "sport": None,
            "session_duration": 60,
            "open_time": "00:00",
            "close_time": "23:59",
        }


def test_endpoint_detail_exposes_price_details(make_config, mock, tmp_path):
    field = {
        **FIELD,
        "specific_prices": [{"day": 1, "price": 200000}],
        "special_notes": "catatan harga",
        "is_web": False,
    }
    mock.set_json({**OK_BODY, "data": [field]})
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"][0]
        assert detail["specific_prices"] == [{"day": 1, "price": 200000}]
        assert detail["special_notes"] == "catatan harga"
        assert detail["is_web"] == 0


def test_endpoint_field_detail_fetches_avm(make_config, mock, tmp_path):
    detail = {
        **FIELD,
        "specific_prices": [{"title": "Special Price", "price": 135000}],
    }

    def responder(path: str):
        route = unquote(path)
        if "field-list" in route:
            return (
                200,
                json.dumps({**OK_BODY, "data": [FIELD]}).encode(),
                "application/json",
            )
        if "/field/1686" in route:
            return (
                200,
                json.dumps({**OK_BODY, "data": detail}).encode(),
                "application/json",
            )
        return 404, b"{}", "application/json"

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        response = client.get(
            "/fields/1686",
            params={"refresh": "true"},
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["fresh"] is True
        assert body["source"] == "avm"
        assert body["field"]["specific_prices"] == [
            {"title": "Special Price", "price": 135000}
        ]
        local = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"][0]
        assert local["specific_prices"] == [
            {"title": "Special Price", "price": 135000}
        ]

        before = len(mock.requests)
        missing = client.get("/fields/9999", headers={"X-API-Key": API_KEY})
        assert missing.status_code == 404
        assert len(mock.requests) == before


def test_endpoint_field_detail_defaults_to_cache(make_config, mock, tmp_path):
    field = {
        **FIELD,
        "specific_prices": [{"title": "Cache Price", "price": 120000}],
    }
    mock.set_json({**OK_BODY, "data": [field]})
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        before = len(mock.requests)
        response = client.get("/fields/1686", headers={"X-API-Key": API_KEY})
        assert response.status_code == 200
        body = response.json()
        assert body["fresh"] is False
        assert body["source"] == "cache"
        assert body["field"]["specific_prices"] == [
            {"title": "Cache Price", "price": 120000}
        ]
        # Tanpa refresh=true, detail AVM tidak dipanggil.
        assert len(mock.requests) == before


def test_endpoint_sync_with_detail_counts(make_config, mock, tmp_path):
    detail = {
        **FIELD,
        "specific_prices": [{"title": "Special Price", "price": 135000}],
    }

    def responder(path: str):
        route = unquote(path)
        if "field-list" in route:
            return (
                200,
                json.dumps({**OK_BODY, "data": [FIELD]}).encode(),
                "application/json",
            )
        if "/field/1686" in route:
            return (
                200,
                json.dumps({**OK_BODY, "data": detail}).encode(),
                "application/json",
            )
        return 404, b"{}", "application/json"

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/fields/sync",
            params={"detail": "true"},
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 200
        assert response.json()["details"] == {"ok": 1, "failed": 0}
        local = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"][0]
        assert local["specific_prices"] == [
            {"title": "Special Price", "price": 135000}
        ]


def test_endpoint_sync_marks_missing_field_deleted(make_config, mock, tmp_path):
    other = {**FIELD, "id": 1687, "name": "Lapangan E"}
    mock.set_json({**OK_BODY, "data": [FIELD, other]})
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        mock.set_json({**OK_BODY, "data": [FIELD]})
        response = client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        assert response.status_code == 200
        assert response.json()["deleted"] == 1

        listing = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert [item["field_id"] for item in listing] == [1686]


def test_endpoint_sync_requires_api_key(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        assert client.post("/fields/sync").status_code == 401


def test_endpoint_sync_auth_failed(make_config, mock, tmp_path):
    mock.set_json(
        {"error": True, "message": "The Credential is Invalid", "status_code": 403}
    )
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "ayo_auth_failed"


def test_endpoint_sync_token_missing(make_config, tmp_path):
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        api_key=API_KEY,
        avm_base_url="http://127.0.0.1:9",
        avm_token_file=str(tmp_path / "tidak-ada"),
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        response = client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ayo_token_missing"