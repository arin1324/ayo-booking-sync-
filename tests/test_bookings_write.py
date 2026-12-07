"""Endpoint tulis booking lewat AYO Open API (mock saja, tanpa AYO asli).

Menguji create, cancel, replace, anti-dobel, pengaman tulis, dan pemetaan error.
Token/private key uji tidak boleh bocor ke respons maupun log.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import api, db
from tests.mock_ayo import MockAyo

API_KEY = "k" * 32
HEADERS = {"X-API-Key": API_KEY}
FIELD_ID = 10479
TS = "2026-12-01T00:00:00Z"

BOOKING_BODY: dict[str, Any] = {
    "field_id": FIELD_ID,
    "date": "2026-12-05",
    "start_time": "10:00",
    "end_time": "11:00",
    "total_price": 150000,
    "user": {
        "name": "Pelanggan Uji",
        "email": "uji@example.com",
        "phone": "081200000000",
    },
    "confirm": True,
}


@pytest.fixture
def mock() -> MockAyo:
    server = MockAyo().start()
    try:
        yield server
    finally:
        server.stop()


def _seed_field(db_path: Any, field_id: int = FIELD_ID) -> None:
    conn = db.connect(str(db_path))
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fields (tenant_id, field_id, name, sport, "
            "session_duration, open_time, close_time, updated_at) "
            "VALUES (1, ?, 'Lapangan A', 'Padel', 60, '07:00', '23:00', ?)",
            (field_id, TS),
        )
    conn.close()


def _seed_booking(
    db_path: Any,
    *,
    booking_id: int,
    source: str = "reservation",
    date: str = "2026-12-05",
    field_id: int = FIELD_ID,
    start: str = "10:30",
    end: str = "11:30",
    status: str = "MANUAL",
    removed_at: str | None = None,
) -> None:
    conn = db.connect(str(db_path))
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO bookings (tenant_id, source, booking_id, "
            "booking_date, field_id, start_time, end_time, customer, customer_id, "
            "status, price, payment_method, payment_rule, addons, created_at, raw, "
            "first_seen_at, updated_at, removed_at) "
            "VALUES (1, ?, ?, ?, ?, ?, ?, '', 0, ?, 0, '', '', '', ?, ?, ?, ?, ?)",
            (
                source,
                booking_id,
                date,
                field_id,
                start,
                end,
                status,
                TS,
                json.dumps({"id": booking_id}),
                TS,
                TS,
                removed_at,
            ),
        )
    conn.close()


def _app(
    make_config,
    mock: MockAyo,
    tmp_path,
    *,
    write: bool = True,
    env: str = "sandbox",
    token: str = "T",
    key: str = "K",
    seed_field: bool = True,
    avm_db_path: Any | None = None,
):
    db_path = tmp_path / "app.db"
    if seed_field:
        _seed_field(db_path)
    extra: dict[str, Any] = {}
    if avm_db_path is not None:
        extra["avm_db_path"] = str(avm_db_path)
    cfg = make_config(
        db_path=str(db_path),
        api_key=API_KEY,
        openapi_base_url=mock.base_url,
        api_token=token,
        private_key=key,
        venue_code="V",
        write_enabled=write,
        env=env,
        **extra,
    )
    return api.create_app(cfg, start_scheduler=False)


def _writes(conn) -> list[Any]:
    return conn.execute(
        "SELECT * FROM booking_writes WHERE tenant_id = 1 ORDER BY source_ref"
    ).fetchall()


def test_write_disabled_returns_403(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "write_disabled"
    assert mock.requests == []


def test_missing_confirm_returns_400(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {k: v for k, v in BOOKING_BODY.items() if k != "confirm"}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "confirm_required"
    assert mock.requests == []


def test_production_requires_confirm_production(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, env="production")
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "confirm_production_required"
    assert mock.requests == []


def test_create_success(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["saved"] is True
        assert body["action"] == "created"
        assert body["field_id"] == FIELD_ID
        assert body["order_detail_id"] == 50586
        assert body["booking_id"] == "MN/1330/261201/0000001"
        assert body["date"] == "2026-12-05"
        assert body["start_time"] == "10:00"
        assert body["end_time"] == "11:00"
        assert body["duplicate"] is False
        # Tanpa scheduler/klien AYO, penyegaran lokal tidak dijalankan.
        assert body["refreshed"] is False

        rows = _writes(client.app.state.db.conn())
        assert len(rows) == 1
        assert rows[0]["action"] == "created"
        assert rows[0]["field_id"] == FIELD_ID
        assert rows[0]["booking_date"] == "2026-12-05"

    assert any("create-reservation" in path for path in mock.requests)
    # Jam dikirim ke AYO dalam format HH:MM:SS sesuai dokumen Open API.
    sent = json.loads(mock.last_body.decode("utf-8"))
    assert sent["start_time"] == "10:00:00"
    assert sent["end_time"] == "11:00:00"
    assert sent["field_id"] == FIELD_ID


def test_dedupe_source_ref_only_calls_ayo_once(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {**BOOKING_BODY, "source_ref": "ORDER-1"}
    with TestClient(app) as client:
        first = client.post("/bookings", json=body, headers=HEADERS)
        second = client.post("/bookings", json=body, headers=HEADERS)
        assert first.status_code == 200 and first.json()["duplicate"] is False
        assert second.status_code == 200 and second.json()["duplicate"] is True
        assert second.json()["booking_id"] == first.json()["booking_id"]
        rows = _writes(client.app.state.db.conn())
        assert len(rows) == 1

    calls = [p for p in mock.requests if "create-reservation" in p]
    assert len(calls) == 1


def test_slot_conflict_returns_409(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    _seed_booking(str(tmp_path / "app.db"), booking_id=999, start="10:30", end="11:30")
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "slot_taken"
    assert mock.requests == []


def test_cancel_success(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/bookings/50586/cancel", json={"confirm": True}, headers=HEADERS
        )
        assert response.status_code == 200
        body = response.json()
        assert body["action"] == "cancelled"
        assert body["order_detail_id"] == 50586
        assert body["booking_id"] == "MN/1330/261201/0000001"
        assert body["refreshed"] is False

        rows = _writes(client.app.state.db.conn())
        assert len(rows) == 1
        assert rows[0]["action"] == "cancelled"
        assert rows[0]["order_detail_id"] == 50586

    assert any("cancel-reservation" in path for path in mock.requests)


def test_replace_cancels_then_creates(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    # Booking yang sedang diganti menempati slot tujuan; harus dikecualikan.
    _seed_booking(
        str(tmp_path / "app.db"), booking_id=50586, start="10:00", end="11:00"
    )
    with TestClient(app) as client:
        response = client.post(
            "/bookings/50586/replace", json=BOOKING_BODY, headers=HEADERS
        )
        assert response.status_code == 200
        body = response.json()
        assert body["action"] == "replaced"
        assert body["duplicate"] is False
        assert body["cancelled"]["order_detail_id"] == 50586
        assert body["created"]["action"] == "created"
        assert body["created"]["field_id"] == FIELD_ID
        assert body["refreshed"] is False

        rows = _writes(client.app.state.db.conn())
        assert len(rows) == 1
        assert rows[0]["action"] == "replaced"

    # Urutan: batal dulu, lalu buat ulang.
    creates = [i for i, p in enumerate(mock.requests) if "create-reservation" in p]
    cancels = [i for i, p in enumerate(mock.requests) if "cancel-reservation" in p]
    assert cancels and creates
    assert cancels[0] < creates[0]


def test_replace_same_slot_not_conflicting(make_config, mock, tmp_path):
    """Tanpa pengecualian, booking lama akan memicu 409; replace harus lolos."""
    app = _app(make_config, mock, tmp_path)
    _seed_booking(
        str(tmp_path / "app.db"), booking_id=50586, start="10:00", end="11:00"
    )
    with TestClient(app) as client:
        conflict = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert conflict.status_code == 409
        replaced = client.post(
            "/bookings/50586/replace", json=BOOKING_BODY, headers=HEADERS
        )
        assert replaced.status_code == 200


def test_ayo_auth_error_maps_to_502(make_config, mock, tmp_path):
    def responder(path: str):
        return (
            401,
            json.dumps({"error": True, "message": "Invalid Signature"}).encode(),
            "application/json",
        )

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "ayo_auth_failed"


def test_ayo_rejected_maps_to_422(make_config, mock, tmp_path):
    def responder(path: str):
        return (
            200,
            json.dumps(
                {"error": True, "message": "Slot tidak tersedia", "status_code": 200}
            ).encode(),
            "application/json",
        )

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ayo_rejected"
        assert response.json()["error"]["message"] == "Slot tidak tersedia"


def test_ayo_403_validation_maps_to_422(make_config, mock, tmp_path):
    """AYO membalas 403 untuk kesalahan validasi (mis. format jam)."""

    def responder(path: str):
        return (
            403,
            json.dumps(
                {
                    "error": True,
                    "message": "The start time does not match the format H:i:s.",
                    "status_code": 403,
                }
            ).encode(),
            "application/json",
        )

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ayo_rejected"
        assert "H:i:s" in response.json()["error"]["message"]


def test_token_key_signature_never_leak(make_config, mock, tmp_path, caplog):
    token = "SECRET-TOKEN-XYZ"
    key = "SECRET-KEY-XYZ-ABCD"

    def responder(path: str):
        # Respons sengaja memantulkan token untuk menguji redaksi penyimpanan.
        payload = {
            "error": False,
            "message": "Success",
            "status_code": 200,
            "data": {
                "order_detail_id": 50586,
                "booking_id": "MN/1330/261201/0000001",
                "status": "SUCCESS",
                "token": "LEAKED-TOKEN",
            },
        }
        return 200, json.dumps(payload).encode(), "application/json"

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path, token=token, key=key)
    with caplog.at_level("DEBUG"):
        with TestClient(app) as client:
            response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
            assert response.status_code == 200
            raw = _writes(client.app.state.db.conn())[0]["raw"]

    assert token not in response.text
    assert key not in response.text
    assert token not in caplog.text
    assert key not in caplog.text
    assert "LEAKED-TOKEN" not in raw


def test_cancelled_booking_does_not_block_slot(make_config, mock, tmp_path):
    """Booking berstatus batal tidak menempati slot (sama seperti ketersediaan)."""

    app = _app(make_config, mock, tmp_path)
    _seed_booking(
        str(tmp_path / "app.db"), booking_id=999, status="CANCELLED"
    )
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["saved"] is True


def test_adjacent_slot_with_seconds_format_not_blocked(make_config, mock, tmp_path):
    """Baris lama berformat HH:MM:SS tidak boleh dianggap bentrok di jam 11:00."""

    app = _app(make_config, mock, tmp_path)
    _seed_booking(
        str(tmp_path / "app.db"),
        booking_id=999,
        start="11:00:00",
        end="12:00:00",
    )
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 200


def test_replace_cancel_rejected_does_not_create(make_config, mock, tmp_path):
    """Bila AYO menolak pembatalan, booking baru tidak boleh dibuat."""

    def responder(path: str):
        if "cancel-reservation" in path:
            return (
                200,
                json.dumps(
                    {"error": True, "message": "Tidak dapat dibatalkan", "status_code": 200}
                ).encode(),
                "application/json",
            )
        return (
            200,
            json.dumps(
                {"error": False, "message": "Success", "data": {"order_detail_id": 1}}
            ).encode(),
            "application/json",
        )

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/bookings/50586/replace", json=BOOKING_BODY, headers=HEADERS
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ayo_rejected"

    assert not any("create-reservation" in path for path in mock.requests)


def test_ayo_not_configured_returns_503(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, token="", key="")
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ayo_not_configured"
    assert mock.requests == []


def test_unknown_field_returns_404(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, seed_field=False)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert mock.requests == []


def test_sandbox_field_in_fields_db_is_accepted(make_config, mock, tmp_path):
    """Lapangan venue uji hanya ada di database lapangan, bukan DB utama."""

    field_id = 1686
    avm_db = tmp_path / "avm-sandbox.db"
    _seed_field(avm_db, field_id)
    app = _app(
        make_config, mock, tmp_path, seed_field=False, avm_db_path=avm_db
    )
    body = {**BOOKING_BODY, "field_id": field_id}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["saved"] is True
        assert response.json()["field_id"] == field_id

    sent = json.loads(mock.last_body.decode("utf-8"))
    assert sent["field_id"] == field_id


def test_replace_accepts_sandbox_field(make_config, mock, tmp_path):
    field_id = 1686
    avm_db = tmp_path / "avm-sandbox.db"
    _seed_field(avm_db, field_id)
    app = _app(
        make_config, mock, tmp_path, seed_field=False, avm_db_path=avm_db
    )
    body = {**BOOKING_BODY, "field_id": field_id}
    with TestClient(app) as client:
        response = client.post(
            "/bookings/50586/replace", json=body, headers=HEADERS
        )
        assert response.status_code == 200
        assert response.json()["action"] == "replaced"
        assert response.json()["created"]["field_id"] == field_id


def test_unknown_field_with_separate_fields_db_returns_404(make_config, mock, tmp_path):
    """Lapangan yang tidak ada di kedua database tetap ditolak."""

    avm_db = tmp_path / "avm-sandbox.db"
    app = _app(
        make_config, mock, tmp_path, seed_field=False, avm_db_path=avm_db
    )
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert mock.requests == []


def test_invalid_time_range_returns_422(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {**BOOKING_BODY, "end_time": "09:00"}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_pesan_error_menyebut_nilai_waktu_yang_dikirim(make_config, mock, tmp_path):
    """Pesan 422 memuat bentuk nilai yang ditolak agar dashboard mudah memperbaiki."""
    app = _app(make_config, mock, tmp_path)
    body = {**BOOKING_BODY, "end_time": "11.00"}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_parameter"
    assert "11.00" in error["message"]
    assert mock.requests == []


def test_pesan_error_memendekkan_nilai_waktu_panjang(make_config, mock, tmp_path):
    """Nilai panjang tidak boleh membanjiri pesan/log."""
    app = _app(make_config, mock, tmp_path)
    body = {**BOOKING_BODY, "end_time": "x" * 500}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
    assert response.status_code == 422
    message = response.json()["error"]["message"]
    assert "..." in message
    assert len(message) < 160
    assert mock.requests == []


def test_durasi_booking_harus_sesuai_sesi_lapangan(make_config, mock, tmp_path):
    """Rentang 5 jam (15:00-20:00) ditolak, bukan dibuat satu reservasi 5 jam."""

    app = _app(make_config, mock, tmp_path)
    body = {**BOOKING_BODY, "end_time": "20:00"}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
    assert "durasi" in response.json()["error"]["message"].lower()
    assert mock.requests == []


def test_durasi_satu_sesi_tetap_diterima(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/bookings", json=BOOKING_BODY, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["saved"] is True


def _seed_write(
    app: Any,
    *,
    source_ref: str,
    order_detail_id: int,
    order_ref: str | None = None,
    action: str = "created",
) -> None:
    conn = app.state.db.conn()
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO booking_writes (tenant_id, source_ref, "
            "action, order_detail_id, booking_id, field_id, booking_date, "
            "start_time, end_time, customer, status, order_ref, created_at, "
            "updated_at, raw) "
            "VALUES (1, ?, ?, ?, 'MN/1', 10479, '2026-12-05', '10:00', "
            "'11:00', '', 'SUCCESS', ?, ?, ?, '{}')",
            (source_ref, action, order_detail_id, order_ref, TS, TS),
        )


def _seed_payment_slot(
    app: Any, *, reservation_time_id: int, amount: int
) -> None:
    conn = app.state.db.conn()
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO payment_link_slots (tenant_id, "
            "payment_link_id, reservation_time_id, reservation_id, field_id, "
            "amount, total_tax, created_at) "
            "VALUES (1, 1951509, ?, 47048, 1686, ?, 0, ?)",
            (reservation_time_id, amount, TS),
        )


def test_order_ref_tersimpan_di_audit(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {**BOOKING_BODY, "order_ref": "ORDER-1", "source_ref": "ORDER-1-S1"}
    with TestClient(app) as client:
        response = client.post("/bookings", json=body, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["order_ref"] == "ORDER-1"
    row = app.state.db.conn().execute(
        "SELECT order_ref FROM booking_writes WHERE tenant_id = 1 "
        "AND source_ref = 'ORDER-1-S1'"
    ).fetchone()
    assert row["order_ref"] == "ORDER-1"


def test_cancel_order_by_order_ref_returns_refund(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    _seed_write(
        app, source_ref="ORDER-1-S1", order_detail_id=50586, order_ref="ORDER-1"
    )
    _seed_write(
        app, source_ref="ORDER-1-S2", order_detail_id=50587, order_ref="ORDER-1"
    )
    _seed_payment_slot(app, reservation_time_id=50586, amount=150000)
    with TestClient(app) as client:
        response = client.post(
            "/bookings/cancel-order",
            json={"order_ref": "ORDER-1", "confirm": True},
            headers=HEADERS,
        )
    assert response.status_code == 200
    body = response.json()
    assert body["cancelled_count"] == 2
    assert body["failed_count"] == 0
    assert body["refund_total"] == 150000
    assert {item["order_detail_id"] for item in body["cancelled"]} == {
        50586,
        50587,
    }


def test_cancel_order_by_ids(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    _seed_write(app, source_ref="X-1", order_detail_id=50586)
    _seed_write(app, source_ref="X-2", order_detail_id=50587)
    with TestClient(app) as client:
        response = client.post(
            "/bookings/cancel-order",
            json={"order_detail_ids": [50586, 50587], "confirm": True},
            headers=HEADERS,
        )
    assert response.status_code == 200
    assert response.json()["cancelled_count"] == 2


def test_cancel_order_butuh_slot_atau_order_ref(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/bookings/cancel-order",
            json={"confirm": True},
            headers=HEADERS,
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
