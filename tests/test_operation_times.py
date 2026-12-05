"""Endpoint jadwal operasional venue (operation-times) terhadap mock lokal."""

from __future__ import annotations

import json
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from app import api
from tests.mock_ayo import MockAyo

API_KEY = "k" * 32
TOKEN = "TOKEN-UJI-OPERATION"

REGULAR = [
    {
        "day": "Senin",
        "is_open": True,
        "hours": [{"id": 3647, "open": "08:00", "close": "22:00"}],
    },
    {
        "day": "Selasa",
        "is_open": True,
        "hours": [{"id": 3648, "open": "08:00", "close": "22:00"}],
    },
    {
        "day": "Rabu",
        "is_open": True,
        "hours": [{"id": 3649, "open": "08:00", "close": "22:00"}],
    },
    {
        "day": "Kamis",
        "is_open": True,
        "hours": [{"id": 3650, "open": "08:00", "close": "22:00"}],
    },
    {
        "day": "Jum'at",
        "is_open": True,
        "hours": [{"id": 3651, "open": "08:00", "close": "22:00"}],
    },
    {
        "day": "Sabtu",
        "is_open": True,
        "hours": [{"id": 3652, "open": "08:00", "close": "22:00"}],
    },
    {
        "day": "Minggu",
        "is_open": True,
        "hours": [{"id": 3653, "open": "08:00", "close": "21:00"}],
    },
]


@pytest.fixture
def mock() -> MockAyo:
    server = MockAyo().start()
    try:
        yield server
    finally:
        server.stop()


def _responder(state: dict, save_body: dict | None = None):
    def responder(path: str):
        if "path_post" in path:
            if save_body is not None:
                state["save_body"] = save_body
            return (
                200,
                json.dumps(state.get("save_body", {
                    "error": False,
                    "message": "Berhasil menyimpan Data",
                    "status_code": 200,
                })).encode(),
                "application/json",
            )
        if "operation-times" in path:
            return (
                200,
                json.dumps(state.get("get_body", {"regular": REGULAR, "specific": []})).encode(),
                "application/json",
            )
        return 404, b"{}", "application/json"

    return responder


def _app(make_config, mock: MockAyo, tmp_path, **overrides):
    token_file = tmp_path / "avm_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    values = {
        "db_path": str(tmp_path / "app.db"),
        "api_key": API_KEY,
        "avm_base_url": mock.root_url,
        "avm_token_file": str(token_file),
        "avm_schedule_write_enabled": True,
    }
    values.update(overrides)
    cfg = make_config(**values)
    return api.create_app(cfg, start_scheduler=False)


def _payload() -> dict:
    return {"type": "regular", "deleted_ids": [], "operation_times": REGULAR}


def test_get_operation_times_caches_first_fetch(make_config, mock, tmp_path):
    mock.set_responder(_responder({"get_body": {"regular": REGULAR, "specific": []}}))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.get(
            "/operation-times", headers={"X-API-Key": API_KEY}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["env"] == "sandbox"
        assert body["fresh"] is True
        assert body["regular"] == REGULAR
        assert body["specific"] == []
        assert TOKEN not in response.text
        first_count = len(mock.requests)

        # Panggilan kedua dari cache, tanpa request AVM baru.
        cached = client.get("/operation-times", headers={"X-API-Key": API_KEY})
        assert cached.status_code == 200
        assert cached.json()["fresh"] is False
        assert cached.json()["regular"] == REGULAR
        assert len(mock.requests) == first_count

        # refresh=true memaksa request AVM lagi.
        refreshed = client.get(
            "/operation-times",
            params={"refresh": "true"},
            headers={"X-API-Key": API_KEY},
        )
        assert refreshed.status_code == 200
        assert refreshed.json()["fresh"] is True
        assert len(mock.requests) == first_count + 1


def test_sync_operation_times_endpoint(make_config, mock, tmp_path):
    mock.set_responder(_responder({"get_body": {"regular": REGULAR, "specific": []}}))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/operation-times/sync", headers={"X-API-Key": API_KEY}
        )
        assert response.status_code == 200
        assert response.json()["synced"] is True
        assert response.json()["regular"] == REGULAR

        before = len(mock.requests)
        cached = client.get("/operation-times", headers={"X-API-Key": API_KEY})
        assert cached.json()["fresh"] is False
        assert cached.json()["regular"] == REGULAR
        assert len(mock.requests) == before


def test_get_operation_times_requires_api_key(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        assert client.get("/operation-times").status_code == 401


def test_post_schedule_write_disabled(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, avm_schedule_write_enabled=False)
    with TestClient(app) as client:
        response = client.post(
            "/operation-times",
            json=_payload(),
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "schedule_write_disabled"
    assert mock.requests == []


def test_post_operation_times_sends_nested_form(make_config, mock, tmp_path):
    state: dict = {}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/operation-times",
            json=_payload(),
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["saved"] is True
        assert body["type"] == "regular"
        assert body["regular"] == REGULAR

        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["type"] == ["regular"]
        assert sent["operation_times[0][day]"] == ["Senin"]
        assert sent["operation_times[0][is_open]"] == ["true"]
        assert sent["operation_times[0][hours][0][id]"] == ["3647"]
        assert sent["operation_times[0][hours][0][open]"] == ["08:00"]
        assert sent["operation_times[0][hours][0][close]"] == ["22:00"]
        assert "mobile_token=" in mock.last_body.decode("utf-8")
        assert TOKEN not in response.text


def test_post_operation_times_deleted_ids(make_config, mock, tmp_path):
    state: dict = {}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        payload = _payload()
        payload["deleted_ids"] = [3647, 3648]
        response = client.post(
            "/operation-times",
            json=payload,
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 200
        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["deleted_ids[0]"] == ["3647"]
        assert sent["deleted_ids[1]"] == ["3648"]


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "regular", "operation_times": REGULAR[:6]},
        {
            "type": "regular",
            "operation_times": [
                {**REGULAR[0], "hours": [{"open": "22:00", "close": "08:00"}]},
                *REGULAR[1:],
            ],
        },
        {
            "type": "regular",
            "operation_times": [
                {**REGULAR[0], "hours": [{"open": "8:00", "close": "22:00"}]},
                *REGULAR[1:],
            ],
        },
        {
            "type": "regular",
            "operation_times": [
                {**REGULAR[0], "is_open": "yes"},
                *REGULAR[1:],
            ],
        },
    ],
)
def test_post_operation_times_validation_errors(make_config, mock, tmp_path, payload):
    mock.set_responder(_responder({}))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/operation-times",
            json=payload,
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_parameter"
    assert mock.requests == []


def test_post_operation_times_auth_error_maps_502(make_config, mock, tmp_path):
    mock.set_responder(
        _responder(
            {},
            save_body={
                "error": True,
                "message": "The Credential is Invalid",
                "status_code": 403,
            },
        )
    )
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/operation-times",
            json=_payload(),
            headers={"X-API-Key": API_KEY},
        )
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "ayo_auth_failed"
