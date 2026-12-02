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