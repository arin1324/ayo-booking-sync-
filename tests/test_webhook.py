"""Webhook Notify Booking AYO: autentikasi, validasi, penyimpanan, dan log.

Semua test memakai ``TestClient`` dan database sementara; tidak ada jaringan
ke AYO. Data pelanggan di sini adalah data dummy.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import api, db, webhook

SECRET = "TESTWEBHOOKSECRET0123456789abcdef"  # 36 karakter, aman URL
API_KEY = "a" * 40
TS = "2026-11-26T10:00:00Z"
PATH = "/webhooks/ayo/booking"


def _payload(**overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "order_detail_id": 14875,
        "booking_id": "BK/0042/261127/0000001",
        "field_id": 1664,
        "field_name": "Padel #1",
        "date": "2026-11-27",
        "start_time": "12:00:00",
        "end_time": "13:00:00",
        "total_price": 50000,
        "status": "SUCCESS",
        "booker_name": "Uji Webhook",
        "booker_phone": "081200000002",
        "booker_email": "uji.webhook@example.com",
        "booking_source": "order",
        "created_at": "2026-11-26T10:00:00.000000Z",
    }
    item.update(overrides)
    return item


def _raw(items: Any) -> bytes:
    return json.dumps(items).encode("utf-8")


def _sign(raw: bytes) -> str:
    return hmac.new(SECRET.encode("utf-8"), raw, hashlib.sha512).hexdigest()


def _headers(raw: bytes) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "X-AYO-Signature": _sign(raw),
    }


@pytest.fixture
def webhook_env(tmp_path, make_config):
    """Factory aplikasi webhook dengan database terpisah per pemanggilan."""

    counter = {"n": 0}

    def _make(
        *,
        auth: str = "signature",
        enabled: bool = True,
        secret: str = SECRET,
        rate_limit: int = 1000,
        max_body: int = 65536,
        baseline: bool = False,
        db_path=None,
    ):
        if db_path is None:
            counter["n"] += 1
            db_path = tmp_path / f"webhook-{counter['n']}.db"
        if baseline:
            conn = db.connect(str(db_path))
            db.init_schema(conn)
            with conn:
                db.set_state(conn, "baseline_done", "1")
            conn.close()
        cfg = make_config(
            db_path=str(db_path),
            api_key=API_KEY,
            webhook_enabled=enabled,
            webhook_auth=auth,
            webhook_secret=secret,
            webhook_max_body_bytes=max_body,
            webhook_rate_limit=rate_limit,
            webhook_rate_window=60,
        )
        app = api.create_app(cfg, start_scheduler=False)
        return app, cfg, db_path

    return _make


def _rows(db_path) -> list[sqlite3.Row]:
    conn = db.connect(str(db_path))
    try:
        return conn.execute("SELECT * FROM bookings ORDER BY booking_id").fetchall()
    finally:
        conn.close()


def test_valid_signature_stores_booking_and_health(webhook_env):
    app, cfg, db_path = webhook_env()
    raw = _raw([_payload()])

    with TestClient(app) as client:
        response = client.post(PATH, content=raw, headers=_headers(raw))
        assert response.status_code == 200
        assert response.json() == {
            "error": False,
            "status_code": 200,
            "message": "Success",
        }
        health = client.get("/health").json()
        assert health["webhook"]["enabled"] is True
        assert health["webhook"]["last_count"] == 1
        assert health["webhook"]["last_received_at"] is not None

    rows = _rows(db_path)
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "order"
    assert row["booking_id"] == 14875
    assert row["booking_date"] == "2026-11-27"
    assert row["field_id"] == 1664
    assert row["start_time"] == "12:00"
    assert row["end_time"] == "13:00"
    assert row["customer"] == "Uji Webhook"
    assert row["status"] == "SUCCESS"
    assert row["price"] == 50000
    assert row["created_at"] == "2026-11-26T10:00:00.000000Z"
    assert row["removed_at"] is None
    raw_saved = json.loads(row["raw"])
    assert raw_saved["booking_id"] == "BK/0042/261127/0000001"


def test_signature_is_computed_over_raw_body(webhook_env):
    """Spasi/indentasi body ikut ditandatangani, bukan hasil serialisasi ulang."""
    app, _, db_path = webhook_env()
    raw = json.dumps([_payload()], indent=2).encode("utf-8")

    with TestClient(app) as client:
        response = client.post(PATH, content=raw, headers=_headers(raw))
        assert response.status_code == 200

    assert len(_rows(db_path)) == 1


def test_invalid_or_missing_signature_is_rejected(webhook_env):
    app, _, db_path = webhook_env()
    raw = _raw([_payload()])

    with TestClient(app) as client:
        bad = client.post(
            PATH,
            content=raw,
            headers={"Content-Type": "application/json", "X-AYO-Signature": "0" * 128},
        )
        missing = client.post(
            PATH, content=raw, headers={"Content-Type": "application/json"}
        )

    assert bad.status_code == 401
    assert missing.status_code == 401
    assert _rows(db_path) == []


def test_disabled_webhook_returns_404(webhook_env):
    app, _, db_path = webhook_env(enabled=False)
    raw = _raw([_payload()])

    with TestClient(app) as client:
        response = client.post(PATH, content=raw, headers=_headers(raw))

    assert response.status_code == 404
    assert _rows(db_path) == []


def test_path_mode_uses_secret_path(webhook_env):
    app, _, db_path = webhook_env(auth="path")
    raw = _raw([_payload()])

    with TestClient(app) as client:
        ok = client.post(
            f"/webhooks/ayo/{SECRET}",
            content=raw,
            headers={"Content-Type": "application/json"},
        )
        wrong = client.post(
            f"/webhooks/ayo/{SECRET}wrong",
            content=raw,
            headers={"Content-Type": "application/json"},
        )
        fixed_path = client.post(
            PATH, content=raw, headers={"Content-Type": "application/json"}
        )

    assert ok.status_code == 200
    assert wrong.status_code == 401
    assert fixed_path.status_code == 401
    assert len(_rows(db_path)) == 1


def test_malformed_and_non_array_payloads_are_rejected(webhook_env):
    app, _, db_path = webhook_env()
    cases = [
        b"bukan json",
        _raw({"order_detail_id": 1}),
        _raw([_payload(), _payload(order_detail_id=999, date="2026-13-01")]),
    ]

    with TestClient(app) as client:
        for raw in cases:
            response = client.post(PATH, content=raw, headers=_headers(raw))
            assert response.status_code == 422

    assert _rows(db_path) == []


def test_batch_is_all_or_nothing(webhook_env):
    app, _, db_path = webhook_env()
    raw = _raw(
        [
            _payload(order_detail_id=111),
            _payload(order_detail_id=222, start_time="25:00:00"),
        ]
    )

    with TestClient(app) as client:
        response = client.post(PATH, content=raw, headers=_headers(raw))

    assert response.status_code == 422
    assert _rows(db_path) == []


def test_duplicate_delivery_is_idempotent(webhook_env):
    app, _, db_path = webhook_env(baseline=True)
    raw = _raw([_payload()])

    with TestClient(app) as client:
        assert client.post(PATH, content=raw, headers=_headers(raw)).status_code == 200
        assert client.post(PATH, content=raw, headers=_headers(raw)).status_code == 200

    conn = db.connect(str(db_path))
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM bookings").fetchone()["n"] == 1
        events = conn.execute("SELECT event FROM booking_events").fetchall()
    finally:
        conn.close()
    assert [event["event"] for event in events] == ["created"]


def test_cancelled_status_does_not_set_removed_at(webhook_env):
    app, _, db_path = webhook_env()
    raw = _raw([_payload(status="CANCELLED")])

    with TestClient(app) as client:
        assert client.post(PATH, content=raw, headers=_headers(raw)).status_code == 200

    row = _rows(db_path)[0]
    assert row["status"] == "CANCELLED"
    assert row["removed_at"] is None


def test_update_preserves_fields_not_sent_by_webhook(webhook_env, tmp_path):
    db_path = tmp_path / "preserve.db"
    app, _, _ = webhook_env(db_path=db_path, baseline=True)
    conn = db.connect(str(db_path))
    with conn:
        conn.execute(
            "INSERT INTO bookings (source, booking_id, booking_date, field_id, "
            "start_time, end_time, customer, customer_id, status, price, "
            "payment_method, payment_rule, addons, created_at, raw, "
            "first_seen_at, updated_at, removed_at) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "order",
                14875,
                "2026-11-27",
                1664,
                "12:00",
                "13:00",
                "Nama Lama",
                555,
                "SUCCESS",
                75000,
                "TRANSFER",
                "MANUAL",
                "Raket",
                TS,
                json.dumps({"id": 14875}),
                TS,
                TS,
                TS,
            ),
        )
        db.set_state(conn, "baseline_done", "1")
    conn.close()

    raw = _raw([_payload(status="CANCELLED", total_price=0, booker_name="-")])
    with TestClient(app) as client:
        assert client.post(PATH, content=raw, headers=_headers(raw)).status_code == 200

    row = _rows(db_path)[0]
    assert row["customer"] == "Nama Lama"
    assert row["customer_id"] == 555
    assert row["payment_method"] == "TRANSFER"
    assert row["payment_rule"] == "MANUAL"
    assert row["addons"] == "Raket"
    assert row["status"] == "CANCELLED"
    assert row["removed_at"] is None


def test_oversized_body_is_rejected(webhook_env):
    app, _, db_path = webhook_env(max_body=1024)
    raw = b"x" * 2048

    with TestClient(app) as client:
        response = client.post(PATH, content=raw, headers=_headers(raw))

    assert response.status_code == 413
    assert _rows(db_path) == []


def test_rate_limit_is_enforced(webhook_env):
    app, _, db_path = webhook_env(rate_limit=1)
    raw = _raw([_payload()])

    with TestClient(app) as client:
        first = client.post(PATH, content=raw, headers=_headers(raw))
        second = client.post(PATH, content=raw, headers=_headers(raw))

    assert first.status_code == 200
    assert second.status_code == 429
    assert "Retry-After" in second.headers
    assert len(_rows(db_path)) == 1


def test_database_error_returns_503(webhook_env, monkeypatch):
    app, _, db_path = webhook_env()
    raw = _raw([_payload()])

    async def _boom(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(db, "run_blocking", _boom)

    with TestClient(app) as client:
        response = client.post(PATH, content=raw, headers=_headers(raw))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
    assert _rows(db_path) == []


def test_content_type_must_be_json(webhook_env):
    app, _, db_path = webhook_env()
    raw = _raw([_payload()])

    with TestClient(app) as client:
        response = client.post(
            PATH,
            content=raw,
            headers={
                "Content-Type": "text/plain",
                "X-AYO-Signature": _sign(raw),
            },
        )

    assert response.status_code == 415
    assert _rows(db_path) == []


def test_logs_do_not_contain_secret_or_customer_data(webhook_env, caplog):
    app, _, _ = webhook_env()
    raw = _raw([_payload()])

    with caplog.at_level(logging.DEBUG):
        with TestClient(app) as client:
            assert client.post(PATH, content=raw, headers=_headers(raw)).status_code == 200

    assert "webhook received" in caplog.text
    assert SECRET not in caplog.text
    assert "Uji Webhook" not in caplog.text
    assert "081200000002" not in caplog.text
    assert "uji.webhook@example.com" not in caplog.text


def test_access_log_filter_redacts_path_secret():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        (
            "127.0.0.1:1234",
            "POST",
            f"/webhooks/ayo/{SECRET}",
            "1.1",
            200,
        ),
        None,
    )
    redactor = webhook._SecretRedactionFilter(SECRET)
    assert redactor.filter(record) is True
    message = record.getMessage()
    assert SECRET not in message
    assert "/webhooks/ayo/<redacted>" in message

    webhook.install_access_log_redaction(SECRET)
    access_logger = logging.getLogger("uvicorn.access")
    assert any(
        getattr(existing, "_ayo_webhook_redactor", False)
        for existing in access_logger.filters
    )
    webhook.install_access_log_redaction("")
