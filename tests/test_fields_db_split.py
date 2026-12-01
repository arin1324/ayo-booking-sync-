"""Pemisahan database kelola lapangan (sandbox) dari database utama.

Data lapangan venue uji (AVM sandbox, venue 1330) tidak boleh masuk tabel
``fields`` di database utama (``bookings.db``) yang dipakai CRM/jadwal.
"""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import api
from tests.mock_ayo import MockAyo

API_KEY = "k" * 32
TOKEN = "TOKEN-UJI"
OK_LIST = {"error": False, "message": "Berhasil Mengambil Data", "status_code": 200}
OK_SAVE = {"error": False, "message": "Berhasil menyimpan Data", "status_code": 200}
PNG = b"\x89PNG\r\n\x1a\nDUMMY"

FIELD = {
    "id": 1686,
    "name": "Lapangan Uji",
    "description": "indoor",
    "base_price": 250000,
    "strike_price": 0,
    "is_active": 1,
    "field_type": "indoor",
    "field_mat_type": "rumput",
    "sport_ids": [12],
    "duration_per_session": 60,
    "images": [{"id": 2440}],
    "status": "ACTIVE",
}


@pytest.fixture
def mock() -> MockAyo:
    server = MockAyo().start()
    try:
        yield server
    finally:
        server.stop()


def _cfg(make_config, mock: MockAyo, tmp_path, *, main: str, avm: str, write=False):
    token_file = tmp_path / "avm_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    return make_config(
        env="sandbox",
        db_path=str(tmp_path / main),
        avm_db_path=str(tmp_path / avm),
        api_key=API_KEY,
        avm_base_url=mock.root_url,
        avm_token_file=str(token_file),
        avm_write_enabled=write,
    )


def _count(path, table: str = "fields") -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_sandbox_sync_writes_only_fields_db(make_config, mock, tmp_path):
    mock.set_json({**OK_LIST, "data": [FIELD]})
    cfg = _cfg(
        make_config, mock, tmp_path, main="bookings.db", avm="avm-sandbox.db"
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        response = client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        assert response.status_code == 200
        assert response.json()["created"] == 1

        listed = client.get("/fields", headers={"X-API-Key": API_KEY}).json()
        assert [item["field_id"] for item in listed["fields"]] == [1686]

    assert _count(tmp_path / "avm-sandbox.db") == 1
    # Database utama tidak boleh menerima data lapangan venue uji.
    assert _count(tmp_path / "bookings.db") == 0


def test_sandbox_create_writes_only_fields_db(make_config, mock, tmp_path):
    state = {
        "data": [FIELD],
        "after_save": [
            FIELD,
            {**FIELD, "id": 1690, "name": "Lapangan Uji 2", "images": [{"id": 2450}]},
        ],
    }

    def responder(path: str):
        if "venue-field" in path:
            if state.get("after_save") is not None:
                state["data"] = state["after_save"]
            return 200, json.dumps(OK_SAVE).encode(), "application/json"
        if "field-list" in path:
            return (
                200,
                json.dumps({**OK_LIST, "data": state["data"]}).encode(),
                "application/json",
            )
        return 404, b"{}", "application/json"

    mock.set_responder(responder)
    cfg = _cfg(
        make_config,
        mock,
        tmp_path,
        main="bookings.db",
        avm="avm-sandbox.db",
        write=True,
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        response = client.post(
            "/fields",
            headers={"X-API-Key": API_KEY},
            data={
                "name": "Lapangan Uji 2",
                "base_price": "150000",
                "duration_per_session": "60",
                "sport_ids": "[12]",
            },
            files={"image": ("lap.png", PNG, "image/png")},
        )
        assert response.status_code == 200
        assert response.json()["action"] == "created"
        assert response.json()["field_id"] == 1690

    assert _count(tmp_path / "avm-sandbox.db") == 2
    # Penulisan lapangan sandbox tidak menyentuh tabel fields database utama.
    assert _count(tmp_path / "bookings.db") == 0


def test_same_path_keeps_single_database(make_config, mock, tmp_path):
    """Bila path sama (production), lapangan tetap memakai database utama."""

    mock.set_json({**OK_LIST, "data": [FIELD]})
    cfg = _cfg(
        make_config, mock, tmp_path, main="bookings.db", avm="bookings.db"
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        response = client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        assert response.status_code == 200
        assert response.json()["created"] == 1

    assert _count(tmp_path / "bookings.db") == 1
    assert sorted(p.name for p in tmp_path.glob("*.db")) == ["bookings.db"]