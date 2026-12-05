"""Endpoint /meta: identitas lingkungan aktif untuk dashboard."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app import api, db

API_KEY = "k" * 32
HEADERS = {"X-API-Key": API_KEY}
TS = "2026-12-01T00:00:00Z"


def _app(make_config, tmp_path: Any, *, env: str, venue_id: int) -> Any:
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        serve_db_path=str(tmp_path / "app.db"),
        production_db_path=str(tmp_path / "prod.db"),
        avm_db_path=str(tmp_path / "app.db"),
        api_key=API_KEY,
        env=env,
        avm_venue_id=venue_id,
    )
    return api.create_app(cfg, start_scheduler=False)


def _seed_field(app: Any, field_id: int) -> None:
    conn = app.state.avm_db.conn()
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fields (tenant_id, field_id, name, sport, "
            "session_duration, open_time, close_time, updated_at) "
            "VALUES (1, ?, 'Lapangan Uji', 'Padel', 60, '07:00', '23:00', ?)",
            (field_id, TS),
        )


def test_meta_requires_api_key(make_config, tmp_path):
    app = _app(make_config, tmp_path, env="sandbox", venue_id=1330)
    with TestClient(app) as client:
        response = client.get("/meta")
    assert response.status_code == 401


def test_meta_reports_sandbox_mode(make_config, tmp_path):
    app = _app(make_config, tmp_path, env="sandbox", venue_id=1330)
    _seed_field(app, 1664)
    with TestClient(app) as client:
        response = client.get("/meta", headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["env"] == "sandbox"
    assert body["venue_id"] == 1330
    assert body["fields_count"] == 1
    assert body["booking_write_enabled"] is False
    assert body["field_write_enabled"] is False
    assert body["payment_write_enabled"] is False


def test_meta_reports_production_mode(make_config, tmp_path):
    app = _app(make_config, tmp_path, env="production", venue_id=3749)
    _seed_field(app, 10479)
    with TestClient(app) as client:
        response = client.get("/meta", headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["env"] == "production"
    assert body["venue_id"] == 3749
    assert body["fields_count"] == 1
