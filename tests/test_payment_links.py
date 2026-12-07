"""Payment link single lewat endpoint internal AYO (mock, tanpa AYO asli).

Menguji baca daftar/harga/expiry/TnC, gate tulis berlapis, nominal default dari
harga rekomendasi, anti-dobel ``source_ref``, pemetaan penolakan AYO, dan agar
token/URL/random_token tidak bocor ke log maupun tabel audit.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import api, db
from tests.mock_ayo import MockAyo

API_KEY = "k" * 32
TOKEN = "TOKEN-UJI-PAYMENT"
HEADERS = {"X-API-Key": API_KEY}
RESERVATION_TIME_ID = 1295911
PAYMENT_LINK_ID = 1951499
MULTIPLE_LINK_ID = 1951501
TS = "2026-12-05T08:00:00Z"

LIST_ITEM: dict[str, Any] = {
    "id": PAYMENT_LINK_ID,
    "transaction_number": "AVMDEV2612050000002",
    "amount": 150000,
    "status": "PENDING",
    "transaction_status": "",
    "is_dp": 0,
    "is_multiple": 0,
    "payment_name": "Latihan",
    "note": "ERERE",
    "total_fields": 1,
    "total_slots": 1,
    "venue_id": 3749,
    "transaction_date": "2026-12-05 15:48:48",
    "expired_date": "2026-12-06 15:48:48",
    "created_at": "2026-12-05 15:48:48",
    "updated_at": "2026-12-05T08:48:48Z",
    "url": "https://pay.contoh/rahasia",
    "random_token": "AVMDEV2612050000002-RAHASIA",
    "phone": "6281200000000",
}


@pytest.fixture
def mock() -> MockAyo:
    server = MockAyo().start()
    try:
        yield server
    finally:
        server.stop()


def _json(payload: dict[str, Any], status: int = 200) -> tuple[int, bytes, str]:
    return status, json.dumps(payload).encode("utf-8"), "application/json"


def _ok(data: Any, message: str = "Berhasil") -> dict[str, Any]:
    return {
        "error": False,
        "message": message,
        "data": data,
        "status_code": 200,
        "signature": None,
    }


def _recommended(price: int = 150000) -> dict[str, Any]:
    return _ok(
        {
            "field_price": {
                "reservation_time_id": RESERVATION_TIME_ID,
                "venue_id": 3749,
                "field_id": 10479,
                "field_name": "Lapangan A",
                "sport_name": "Padel",
                "date": "2026-12-05",
                "start_time": "20:00:00",
                "end_time": "21:00:00",
                "price": price,
                "price_before_tax": price,
                "total_tax": 0,
                "total_slot": 1,
            },
            "add_on_prices": [],
        },
        "Recommended price succesfully fetched",
    )


def _created() -> dict[str, Any]:
    return _ok(
        {
            "venue_id": 3749,
            "payment_link_id": PAYMENT_LINK_ID,
            "expired_date": "2026-12-06 15:48:48",
        },
        "Berhasil membuat link pembayaran",
    )


def _multiple_created() -> dict[str, Any]:
    return _ok(
        {
            "venue_id": 3749,
            "payment_link_id": MULTIPLE_LINK_ID,
            "expired_date": "2026-12-06 15:48:48",
        },
        "Berhasil membuat link pembayaran",
    )


def _responder(**overrides: Any):
    """Responder standar; tiap endpoint dapat ditimpa lewat ``overrides``."""

    def responder(path: str):
        if "multiple-payment-link" in path:
            return overrides.get("multiple", _json(_multiple_created()))
        if "single-payment-link" in path:
            return overrides.get("create", _json(_created()))
        if "reservations-calendar" in path:
            return overrides.get(
                "slot",
                _json(
                    _ok(
                        {
                            "order_or_reservation_id": 47050,
                            "field_id": 1686,
                            "payment_link_id": 0,
                        }
                    )
                ),
            )
        if "recommended-price" in path:
            return overrides.get("recommended", _json(_recommended()))
        if "payment-expiry-time" in path:
            return overrides.get(
                "expiry",
                _json(
                    _ok(
                        [
                            {"id": 6, "name": "1 Jam", "value": 1},
                            {"id": 2, "name": "24 Jam", "value": 24},
                            {"id": 1, "name": "12 Jam", "value": 12},
                        ]
                    )
                ),
            )
        if "check-tnc" in path:
            return overrides.get("tnc", _json(_ok(1)))
        if "payment-links" in path:
            return overrides.get("list", _json(_ok([LIST_ITEM])))
        return 404, b"{}", "application/json"

    return responder


def _seed_payment_link(db_path: Any, status: str = "CREATED") -> None:
    conn = db.connect(str(db_path))
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT INTO payment_links (tenant_id, payment_link_id, "
            "reservation_time_id, source_ref, amount, expired_in, status, "
            "expired_date, booking_date, created_at, updated_at, raw) "
            "VALUES (1, ?, ?, NULL, 150000, 24, ?, ?, ?, ?, ?, '{}')",
            (
                PAYMENT_LINK_ID,
                RESERVATION_TIME_ID,
                status,
                "2026-12-06 15:48:48",
                "2026-12-05",
                TS,
                TS,
            ),
        )
    conn.close()


def _seed_booking(
    db_path: Any,
    *,
    booking_id: int = RESERVATION_TIME_ID,
    day: str = "2026-12-05",
) -> None:
    conn = db.connect(str(db_path))
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO bookings (tenant_id, source, booking_id, "
            "booking_date, field_id, start_time, end_time, customer, customer_id, "
            "status, price, payment_method, payment_rule, addons, created_at, raw, "
            "first_seen_at, updated_at, removed_at) "
            "VALUES (1, 'reservation', ?, ?, 10479, '20:00', '21:00', '', 0, "
            "'MANUAL', 1, '', '', '', ?, '{}', ?, ?, NULL)",
            (booking_id, day, TS, TS, TS),
        )
    conn.close()


def _app(
    make_config,
    mock: MockAyo,
    tmp_path,
    *,
    write: bool = True,
    env: str = "sandbox",
    allow_production: bool = False,
    expose_contact: bool = False,
    payment_link_base: str = "",
):
    token_file = tmp_path / "avm_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        api_key=API_KEY,
        avm_base_url=mock.root_url,
        avm_token_file=str(token_file),
        avm_venue_id=3749,
        payment_write_enabled=write,
        payment_allow_production=allow_production,
        env=env,
        expose_customer_contact=expose_contact,
        payment_link_base=payment_link_base,
    )
    return api.create_app(cfg, start_scheduler=False)


CREATE_BODY: dict[str, Any] = {
    "reservation_time_id": RESERVATION_TIME_ID,
    "amount": 150000,
    "expired_in": 24,
    "is_dp": 0,
    "note": "Latihan",
    "confirm": True,
}


def test_read_endpoints_work_without_write_gate(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        listing = client.get(
            "/payment-links",
            params={"start_date": "2026-12-05", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
        assert listing.status_code == 200
        item = listing.json()["links"][0]
        assert item["payment_link_id"] == PAYMENT_LINK_ID
        assert item["status"] == "PENDING"
        assert item["url"] == "https://pay.contoh/rahasia"
        assert item["random_token"] == "AVMDEV2612050000002-RAHASIA"
        assert "phone" not in item
        # Timestamp lokal AYO (WIB) ditampilkan dalam WITA (+1 jam).
        assert listing.json()["timezone"] == "Asia/Makassar"
        assert item["transaction_date"] == "2026-12-05 16:48:48"
        assert item["expired_date"] == "2026-12-06 16:48:48"
        assert item["created_at"] == "2026-12-05 16:48:48"

        price = client.get(
            "/payment-links/recommended-price",
            params={"reservation_time_id": RESERVATION_TIME_ID},
            headers=HEADERS,
        )
        assert price.status_code == 200
        assert price.json()["field_price"]["price"] == 150000
        assert price.json()["timezone"] == "Asia/Makassar"

        expiry = client.get("/payment-links/expiry-options", headers=HEADERS)
        assert expiry.status_code == 200
        assert [o["value"] for o in expiry.json()["options"]] == [1, 12, 24]
        assert expiry.json()["timezone"] == "Asia/Makassar"

        tnc = client.get("/payment-links/tnc", headers=HEADERS)
        assert tnc.status_code == 200
        assert tnc.json()["approved"] is True
        assert tnc.json()["timezone"] == "Asia/Makassar"

    paths = mock.requests
    assert any("venue_id=3749" in p and "start_date=2026-12-05" in p for p in paths)
    assert any("reservation_time_id=1295911" in p for p in paths)


def test_list_includes_phone_only_when_allowed(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path, write=False, expose_contact=True)
    with TestClient(app) as client:
        response = client.get(
            "/payment-links",
            params={"start_date": "2026-12-05", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
        assert response.status_code == 200
        assert response.json()["links"][0]["phone"] == "6281200000000"


def test_list_updates_local_status(make_config, mock, tmp_path):
    _seed_payment_link(tmp_path / "app.db", status="CREATED")
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.get(
            "/payment-links",
            params={"start_date": "2026-12-05", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
        assert response.status_code == 200
        row = client.app.state.db.conn().execute(
            "SELECT status FROM payment_links WHERE tenant_id = 1 "
            "AND payment_link_id = ?",
            (PAYMENT_LINK_ID,),
        ).fetchone()
        assert row["status"] == "PENDING"


def test_list_rejects_inverted_range(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.get(
            "/payment-links",
            params={"start_date": "2026-12-06", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_write_disabled_returns_403(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "write_disabled"
    assert mock.requests == []


def test_missing_confirm_returns_400(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {k: v for k, v in CREATE_BODY.items() if k != "confirm"}
    with TestClient(app) as client:
        response = client.post("/payment-links", json=body, headers=HEADERS)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "confirm_required"
    assert mock.requests == []


def test_production_requires_allow_and_confirm_production(
    make_config, mock, tmp_path
):
    app = _app(make_config, mock, tmp_path, env="production")
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "payment_production_disabled"

    app = _app(
        make_config, mock, tmp_path, env="production", allow_production=True
    )
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "confirm_production_required"
    assert mock.requests == []


def test_create_uses_explicit_amount(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["saved"] is True
        assert body["duplicate"] is False
        assert body["payment_link_id"] == PAYMENT_LINK_ID
        assert body["reservation_time_id"] == RESERVATION_TIME_ID
        assert body["amount"] == 150000
        assert body["amount_source"] == "explicit"
        assert body["status"] == "CREATED"
        assert body["payment_link_type"] == "Hanya jadwal ini"
        assert body["timezone"] == "Asia/Makassar"
        # AYO mengembalikan 15:48:48 WIB; respons layanan memakai WITA.
        assert body["expired_date"] == "2026-12-06 16:48:48"

        row = client.app.state.db.conn().execute(
            "SELECT * FROM payment_links WHERE tenant_id = 1"
        ).fetchone()
        assert row["payment_link_id"] == PAYMENT_LINK_ID
        assert row["reservation_time_id"] == RESERVATION_TIME_ID
        assert row["amount"] == 150000
        assert row["status"] == "CREATED"
        # Audit menyimpan nilai mentah AYO (WIB).
        assert row["expired_date"] == "2026-12-06 15:48:48"

    assert not any("recommended-price" in p for p in mock.requests)
    creates = [p for p in mock.requests if "single-payment-link" in p]
    assert len(creates) == 1
    sent = json.loads(mock.last_body.decode("utf-8"))
    assert sent["reservation_time_id"] == RESERVATION_TIME_ID
    assert sent["amount"] == 150000
    assert sent["expired_in"] == 24
    assert sent["is_dp"] == 0
    assert sent["payment_link_type"] == "Hanya jadwal ini"
    assert sent["venue_id"] == 3749
    assert sent["mobile_token"] == TOKEN


def test_create_requires_amount(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {key: value for key, value in CREATE_BODY.items() if key != "amount"}
    with TestClient(app) as client:
        response = client.post("/payment-links", json=body, headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_explicit_amount_skips_recommended(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    body = {**CREATE_BODY, "amount": 50000, "is_dp": 1}
    with TestClient(app) as client:
        response = client.post("/payment-links", json=body, headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["amount"] == 50000
        assert response.json()["amount_source"] == "explicit"

    assert not any("recommended-price" in p for p in mock.requests)
    sent = json.loads(mock.last_body.decode("utf-8"))
    assert sent["amount"] == 50000
    assert sent["is_dp"] == 1


def test_source_ref_prevents_duplicate(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    body = {**CREATE_BODY, "source_ref": "ORDER-1"}
    with TestClient(app) as client:
        first = client.post("/payment-links", json=body, headers=HEADERS)
        second = client.post("/payment-links", json=body, headers=HEADERS)
        assert first.status_code == 200 and first.json()["duplicate"] is False
        assert second.status_code == 200 and second.json()["duplicate"] is True
        assert second.json()["payment_link_id"] == PAYMENT_LINK_ID

    assert len([p for p in mock.requests if "single-payment-link" in p]) == 1
    assert not any("recommended-price" in p for p in mock.requests)


def test_pending_link_rejection_maps_to_409(make_config, mock, tmp_path):
    rejected = _json(
        {
            "error": True,
            "message": "Masih terdapat payment link yang belum dilunasi!",
            "data": None,
            "status_code": 403,
            "signature": None,
        }
    )
    mock.set_responder(_responder(create=rejected))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "payment_link_pending"
        assert "belum dilunasi" in response.json()["error"]["message"]
        count = client.app.state.db.conn().execute(
            "SELECT COUNT(*) AS n FROM payment_links"
        ).fetchone()["n"]
        assert count == 0


def test_sandbox_pending_message_maps_to_409(make_config, mock, tmp_path):
    """Pesan sandbox nyata 6 Des 2026 berbeda dari contoh dokumen."""

    rejected = _json(
        {
            "error": True,
            "message": (
                "Terdapat pembayaran jadwal reservasi yang masih pending."
            ),
            "data": None,
            "status_code": 403,
            "signature": None,
        }
    )
    mock.set_responder(_responder(create=rejected))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "payment_link_pending"
        assert "masih pending" in response.json()["error"]["message"]
        count = client.app.state.db.conn().execute(
            "SELECT COUNT(*) AS n FROM payment_links"
        ).fetchone()["n"]
        assert count == 0


def test_auth_error_maps_to_502(make_config, mock, tmp_path):
    def responder(path: str):
        return 401, b'{"error": true, "message": "Invalid Credential"}', (
            "application/json"
        )

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "ayo_auth_failed"


def test_http_422_maps_to_ayo_rejected(make_config, mock, tmp_path):
    def responder(path: str):
        return 422, b'{"error": true, "message": "The given data was invalid."}', (
            "application/json"
        )

    mock.set_responder(responder)
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ayo_rejected"


def test_booking_hint_fills_date_without_claiming_mapping(
    make_config, mock, tmp_path
):
    _seed_booking(tmp_path / "app.db")
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["booking_date"] == "2026-12-05"


def test_secrets_never_leak_to_log_or_audit(
    make_config, mock, tmp_path, caplog
):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    with caplog.at_level("DEBUG"):
        with TestClient(app) as client:
            response = client.post("/payment-links", json=CREATE_BODY, headers=HEADERS)
            assert response.status_code == 200
            raw = client.app.state.db.conn().execute(
                "SELECT raw FROM payment_links WHERE tenant_id = 1"
            ).fetchone()["raw"]

    assert TOKEN not in response.text
    assert TOKEN not in caplog.text
    assert "RAHASIA" not in raw
    assert "https://pay.contoh" not in raw
    assert "6281200000000" not in raw
    assert json.loads(raw)["payment_link_id"] == PAYMENT_LINK_ID


def test_invalid_expired_in_rejected_without_calling_ayo(
    make_config, mock, tmp_path
):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links",
            json={**CREATE_BODY, "expired_in": 0},
            headers=HEADERS,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


MULTIPLE_BODY: dict[str, Any] = {
    "reservation_time_ids": [RESERVATION_TIME_ID, 1295912],
    "amounts": [150000, 150000],
    "expired_in": 24,
    "is_dp": 0,
    "payment_link_name": "Uji Multi",
    "confirm": True,
}


def test_multiple_requires_min_two_slots(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple",
            json={**MULTIPLE_BODY, "reservation_time_ids": [RESERVATION_TIME_ID]},
            headers=HEADERS,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_multiple_rejects_duplicate_slots(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple",
            json={
                **MULTIPLE_BODY,
                "reservation_time_ids": [RESERVATION_TIME_ID, RESERVATION_TIME_ID],
            },
            headers=HEADERS,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_multiple_write_disabled_returns_403(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=MULTIPLE_BODY, headers=HEADERS
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "write_disabled"
    assert mock.requests == []


def test_multiple_create_success(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=MULTIPLE_BODY, headers=HEADERS
        )
        assert response.status_code == 200
        body = response.json()
        assert body["is_multiple"] is True
        assert body["payment_link_id"] == MULTIPLE_LINK_ID
        assert body["total_slots"] == 2
        assert body["amount"] == 300000
        assert body["amounts"] == [150000, 150000]
        assert body["reservation_time_ids"] == [RESERVATION_TIME_ID, 1295912]
        assert body["payment_link_type"] == "Hanya Jadwal Ini"
        assert body["timezone"] == "Asia/Makassar"
        assert body["expired_date"] == "2026-12-06 16:48:48"

        conn = client.app.state.db.conn()
        link = conn.execute(
            "SELECT amount, reservation_time_id FROM payment_links "
            "WHERE tenant_id = 1 AND payment_link_id = ?",
            (MULTIPLE_LINK_ID,),
        ).fetchone()
        assert link["amount"] == 300000
        assert link["reservation_time_id"] is None
        slots = conn.execute(
            "SELECT reservation_time_id, reservation_id FROM payment_link_slots "
            "WHERE tenant_id = 1 AND payment_link_id = ? "
            "ORDER BY reservation_time_id",
            (MULTIPLE_LINK_ID,),
        ).fetchall()
        assert [row["reservation_time_id"] for row in slots] == [
            RESERVATION_TIME_ID,
            1295912,
        ]
        assert slots[0]["reservation_id"] == 47050

    assert len([p for p in mock.requests if "reservations-calendar" in p]) == 2
    assert len([p for p in mock.requests if "recommended-price" in p]) == 2
    creates = [p for p in mock.requests if "multiple-payment-link" in p]
    assert len(creates) == 1
    sent = json.loads(mock.last_body.decode("utf-8"))
    assert sent["payment_link_name"] == "Uji Multi"
    assert sent["expired_in"] == 24
    assert sent["venue_id"] == 3749
    assert sent["mobile_token"] == TOKEN
    assert sent["reservations"][0]["reservation_id"] == 47050
    assert sent["reservations"][0]["payment_link_type"] == "Hanya Jadwal Ini"
    assert sent["reservations"][0]["amount"] == 150000


def test_multiple_recommended_price_unavailable(make_config, mock, tmp_path):
    mock.set_responder(
        _responder(recommended=_json(_ok({"field_price": {}})))
    )
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=MULTIPLE_BODY, headers=HEADERS
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "recommended_price_unavailable"
    assert not any("multiple-payment-link" in p for p in mock.requests)


def test_multiple_pending_message_maps_to_409(make_config, mock, tmp_path):
    rejected = _json(
        {
            "error": True,
            "message": "Terdapat pembayaran jadwal reservasi yang masih pending.",
            "data": None,
            "status_code": 403,
            "signature": None,
        }
    )
    mock.set_responder(_responder(multiple=rejected))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=MULTIPLE_BODY, headers=HEADERS
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "payment_link_pending"


def test_multiple_source_ref_prevents_duplicate(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    body = {**MULTIPLE_BODY, "source_ref": "ORDER-9"}
    with TestClient(app) as client:
        first = client.post(
            "/payment-links/multiple", json=body, headers=HEADERS
        )
        second = client.post(
            "/payment-links/multiple", json=body, headers=HEADERS
        )
        assert first.status_code == 200 and first.json()["duplicate"] is False
        assert second.status_code == 200 and second.json()["duplicate"] is True
        assert second.json()["payment_link_id"] == MULTIPLE_LINK_ID

    assert len([p for p in mock.requests if "multiple-payment-link" in p]) == 1
    assert len([p for p in mock.requests if "recommended-price" in p]) == 2


def test_multiple_explicit_amounts(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(make_config, mock, tmp_path)
    body = {**MULTIPLE_BODY, "amounts": [50000, 60000]}
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=body, headers=HEADERS
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["amount"] == 110000
    assert payload["amounts"] == [50000, 60000]
    assert payload["amount_source"] == "explicit"
    sent = json.loads(mock.last_body.decode("utf-8"))
    assert [item["amount"] for item in sent["reservations"]] == [50000, 60000]


def test_multiple_requires_amounts(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {key: value for key, value in MULTIPLE_BODY.items() if key != "amounts"}
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=body, headers=HEADERS
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_multiple_amounts_length_mismatch(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {**MULTIPLE_BODY, "amounts": [1000]}
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=body, headers=HEADERS
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_multiple_amounts_must_be_positive(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    body = {**MULTIPLE_BODY, "amounts": [1000, 0]}
    with TestClient(app) as client:
        response = client.post(
            "/payment-links/multiple", json=body, headers=HEADERS
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_list_url_dibentuk_dari_random_token_bila_url_ayo_kosong(
    make_config, mock, tmp_path
):
    """AYO kadang hanya mengirim random_token (sandbox 8 Des 2026).

    Layanan menyusun URL dari base config; bukan menebak dan bukan mengosongkan.
    """

    item = {
        **LIST_ITEM,
        "url": "",
        "random_token": "AVMDEV2612080000001-ABC",
    }
    mock.set_responder(_responder(list=_json(_ok([item]))))
    app = _app(
        make_config,
        mock,
        tmp_path,
        write=False,
        payment_link_base="https://beta-4.ayodev.xyz/venue-payment-link",
    )
    with TestClient(app) as client:
        response = client.get(
            "/payment-links",
            params={"start_date": "2026-12-05", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
    assert response.status_code == 200
    assert response.json()["links"][0]["url"] == (
        "https://beta-4.ayodev.xyz/venue-payment-link/AVMDEV2612080000001-ABC"
    )


def test_list_url_kosong_tanpa_base_tidak_ditebak(make_config, mock, tmp_path):
    item = {**LIST_ITEM, "url": "", "random_token": "AVMDEV2612080000001-ABC"}
    mock.set_responder(_responder(list=_json(_ok([item]))))
    app = _app(make_config, mock, tmp_path, write=False, payment_link_base="")
    with TestClient(app) as client:
        response = client.get(
            "/payment-links",
            params={"start_date": "2026-12-05", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
    assert response.status_code == 200
    assert response.json()["links"][0]["url"] == ""


def test_list_url_ayo_dipakai_bila_ada(make_config, mock, tmp_path):
    mock.set_responder(_responder())
    app = _app(
        make_config,
        mock,
        tmp_path,
        write=False,
        payment_link_base="https://beta-4.ayodev.xyz/venue-payment-link",
    )
    with TestClient(app) as client:
        response = client.get(
            "/payment-links",
            params={"start_date": "2026-12-05", "end_date": "2026-12-05"},
            headers=HEADERS,
        )
    assert response.status_code == 200
    assert response.json()["links"][0]["url"] == "https://pay.contoh/rahasia"


def test_config_payment_link_base_default_sandbox(monkeypatch):
    from app.config import load_config

    monkeypatch.setenv("AYO_ENV", "sandbox")
    monkeypatch.setenv("AYO_API_KEY", "k" * 32)
    cfg = load_config()
    assert cfg.payment_link_base == (
        "https://beta-4.ayodev.xyz/venue-payment-link"
    )


def test_config_payment_link_base_production_kosong(monkeypatch):
    from app.config import load_config

    monkeypatch.setenv("AYO_ENV", "production")
    monkeypatch.setenv("AYO_API_KEY", "k" * 32)
    monkeypatch.setenv("AYO_API_TOKEN", "x")
    monkeypatch.setenv("AYO_PRIVATE_KEY", "y")
    monkeypatch.setenv("AYO_VENUE_CODE", "3749")
    cfg = load_config()
    assert cfg.payment_link_base == ""
