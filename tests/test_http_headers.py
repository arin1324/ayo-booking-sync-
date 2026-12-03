"""Header HTTP: respons tidak di-cache dan mencatat durasi."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import api


def test_responses_are_no_store_and_timed(make_config, tmp_path):
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        api_key="k" * 32,
        serve_db_path=str(tmp_path / "app.db"),
        production_db_path=str(tmp_path / "app.db"),
        avm_db_path=str(tmp_path / "app.db"),
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Response-Time-Ms"].isdigit()
    assert response.headers["X-AYO-Env"] == "sandbox"


def test_fields_carry_env_for_dashboard_sync(make_config, tmp_path):
    """Dashboard bisa mencocokkan env /fields dengan /meta sebelum menulis mirror."""
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        api_key="k" * 32,
        env="production",
        serve_db_path=str(tmp_path / "app.db"),
        production_db_path=str(tmp_path / "app.db"),
        avm_db_path=str(tmp_path / "app.db"),
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        response = client.get("/fields", headers={"X-API-Key": "k" * 32})
        unauthorized = client.get("/fields")
    assert response.status_code == 200
    assert response.headers["X-AYO-Env"] == "production"
    assert response.json() == {"env": "production", "fields": []}
    assert unauthorized.status_code == 401
    assert unauthorized.headers["X-AYO-Env"] == "production"
