"""Pemisahan DB serve (dashboard) dan DB sync produksi per mode.

Mode sandbox: dashboard membaca DB serve (sandbox) sementara sync produksi
menulis DB produksi. Mode production: keduanya satu database.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import api


def test_sandbox_separates_serve_from_production(make_config, tmp_path):
    cfg = make_config(
        env="sandbox",
        db_path=str(tmp_path / "prod.db"),
        serve_db_path=str(tmp_path / "serve.db"),
        production_db_path=str(tmp_path / "prod.db"),
        avm_db_path=str(tmp_path / "avm.db"),
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app):
        assert app.state.db.path == str(tmp_path / "serve.db")
        assert app.state.prod_db.path == str(tmp_path / "prod.db")
        assert app.state.avm_db.path == str(tmp_path / "avm.db")
        assert app.state.prod_db is not app.state.db


def test_production_uses_single_database(make_config, tmp_path):
    shared = str(tmp_path / "bookings.db")
    cfg = make_config(
        env="production",
        db_path=shared,
        serve_db_path=shared,
        production_db_path=shared,
        avm_db_path=shared,
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app):
        assert app.state.db.path == shared
        assert app.state.prod_db is app.state.db
        assert app.state.avm_db is app.state.db