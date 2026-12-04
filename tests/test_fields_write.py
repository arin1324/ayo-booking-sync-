"""Endpoint kelola lapangan: create (POST /fields) & update (PATCH /fields/{id})."""

from __future__ import annotations

import json
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from app import api
from tests.mock_ayo import MockAyo

API_KEY = "k" * 32
TOKEN = "TOKEN-UJI"
SUCCESS = {"error": False, "message": "Berhasil menyimpan Data", "status_code": 200}
OK_LIST = {"error": False, "message": "Berhasil Mengambil Data", "status_code": 200}
PNG = b"\x89PNG\r\n\x1a\nDUMMY"

FIELD = {
    "id": 1686,
    "name": "Lapangan D",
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


def _responder(state: dict, save_body: dict | None = None, status: int = 200):
    """Responder stateful: simpan memutasi daftar field, field-list membacanya."""

    def responder(path: str):
        if "venue-field" in path:
            if save_body is not None:
                state["save_body"] = save_body
            if state.get("after_save") is not None:
                state["data"] = state["after_save"]
            return (
                status,
                json.dumps(state.get("save_body", SUCCESS)).encode(),
                "application/json",
            )
        if "field-list" in path:
            return (
                200,
                json.dumps({**OK_LIST, "data": state["data"]}).encode(),
                "application/json",
            )
        return 404, b"{}", "application/json"

    return responder


def _app(make_config, mock: MockAyo, tmp_path, *, write: bool = True):
    token_file = tmp_path / "avm_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        api_key=API_KEY,
        avm_base_url=mock.root_url,
        avm_token_file=str(token_file),
        avm_write_enabled=write,
    )
    return api.create_app(cfg, start_scheduler=False)


def test_write_disabled_returns_403(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.post(
            "/fields", json={"name": "X", "image_id": 2440}, headers={"X-API-Key": API_KEY}
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "write_disabled"
    assert mock.requests == []


def test_create_with_multipart_image(make_config, mock, tmp_path):
    state = {
        "data": [FIELD],
        "after_save": [
            FIELD,
            {**FIELD, "id": 1690, "name": "Lapangan E", "images": [{"id": 2450}]},
        ],
    }
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/fields",
            headers={"X-API-Key": API_KEY},
            data={
                "name": "Lapangan E",
                "base_price": "150000",
                "duration_per_session": "60",
                "sport_ids": "[12]",
            },
            files={"image": ("lap.png", PNG, "image/png")},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["action"] == "created"
        assert body["field_id"] == 1690
        assert body["synced"] is True

        # Body ke AVM memakai part images[0].
        assert b'name="images[0]"' in mock.last_body

        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert {f["field_id"] for f in detail} == {1686, 1690}


def test_create_json_with_existing_image_id(make_config, mock, tmp_path):
    state = {
        "data": [FIELD],
        "after_save": [FIELD, {**FIELD, "id": 1691, "name": "Lapangan F"}],
    }
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/fields",
            headers={"X-API-Key": API_KEY},
            json={"name": "Lapangan F", "image_id": 2440, "base_price": 150000},
        )
        assert response.status_code == 200
        assert response.json()["action"] == "created"
        assert response.json()["field_id"] == 1691


def test_create_without_image_is_rejected(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/fields", json={"name": "Tanpa Gambar"}, headers={"X-API-Key": API_KEY}
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "image_required"
    assert mock.requests == []


def test_update_sends_full_body_and_refreshes(make_config, mock, tmp_path):
    updated = {**FIELD, "name": "Lapangan D Baru", "base_price": 275000}
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        # Isi baris lokal dulu lewat sinkron.
        assert (
            client.post("/fields/sync", headers={"X-API-Key": API_KEY}).status_code
            == 200
        )

        state["after_save"] = [updated]
        response = client.patch(
            "/fields/1686",
            headers={"X-API-Key": API_KEY},
            json={"name": "Lapangan D Baru", "base_price": 275000},
        )
        assert response.status_code == 200
        assert response.json()["action"] == "updated"
        assert response.json()["synced"] is True

        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["field_id"] == ["1686"]
        assert sent["name"] == ["Lapangan D Baru"]
        assert sent["sport_ids"] == ["[12]"]
        assert sent["ordered_network_images[0][id]"] == ["2440"]

        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert detail[0]["name"] == "Lapangan D Baru"
        assert detail[0]["base_price"] == 275000


def test_update_sends_all_images_in_order(make_config, mock, tmp_path):
    multi = {
        **FIELD,
        "images": [
            {"id": 2440, "priority": 1},
            {"id": 2441, "priority": 2},
        ],
    }
    state = {"data": [multi]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        state["after_save"] = [{**multi, "name": "Lapangan D Baru"}]
        response = client.patch(
            "/fields/1686",
            headers={"X-API-Key": API_KEY},
            json={"name": "Lapangan D Baru"},
        )
        assert response.status_code == 200
        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["ordered_network_images[0][order]"] == ["1"]
        assert sent["ordered_network_images[0][id]"] == ["2440"]
        assert sent["ordered_network_images[1][order]"] == ["2"]
        assert sent["ordered_network_images[1][id]"] == ["2441"]


def test_update_accepts_image_ids_reorder(make_config, mock, tmp_path):
    multi = {
        **FIELD,
        "images": [
            {"id": 2440, "priority": 1},
            {"id": 2441, "priority": 2},
        ],
    }
    state = {"data": [multi]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        state["after_save"] = [multi]
        response = client.patch(
            "/fields/1686",
            headers={"X-API-Key": API_KEY},
            json={"name": "Lapangan D Baru", "image_ids": [2441, 2440]},
        )
        assert response.status_code == 200
        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["ordered_network_images[0][id]"] == ["2441"]
        assert sent["ordered_network_images[1][id]"] == ["2440"]

        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"][0]
        assert detail["image_ids"] == [2441, 2440]


def test_create_with_multiple_images(make_config, mock, tmp_path):
    state = {
        "data": [FIELD],
        "after_save": [
            FIELD,
            {
                **FIELD,
                "id": 1690,
                "name": "Lapangan E",
                "images": [{"id": 2450}, {"id": 2451}],
            },
        ],
    }
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/fields",
            headers={"X-API-Key": API_KEY},
            data={"name": "Lapangan E", "base_price": "150000"},
            files=[
                ("images[0]", ("satu.png", PNG, "image/png")),
                ("images[1]", ("dua.png", PNG, "image/png")),
            ],
        )
        assert response.status_code == 200
        assert response.json()["field_id"] == 1690
        assert b'name="images[0]"' in mock.last_body
        assert b'name="images[1]"' in mock.last_body

        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        created = next(item for item in detail if item["field_id"] == 1690)
        assert created["image_ids"] == [2450, 2451]


def test_update_with_new_image_uses_multipart(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        state["after_save"] = [
            {**FIELD, "images": [{"id": 2440}, {"id": 2452}]}
        ]
        response = client.patch(
            "/fields/1686",
            headers={"X-API-Key": API_KEY},
            data={"name": "Lapangan D Baru"},
            files={"images[0]": ("baru.png", PNG, "image/png")},
        )
        assert response.status_code == 200
        assert mock.last_headers["content-type"].startswith("multipart/form-data")
        assert b'name="images[0]"' in mock.last_body
        assert b'name="ordered_network_images[0][id]"' in mock.last_body


def test_update_remembers_specific_prices_and_notes(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        state["after_save"] = [{**FIELD, "name": "Lapangan D Baru"}]
        response = client.patch(
            "/fields/1686",
            headers={"X-API-Key": API_KEY},
            json={
                "name": "Lapangan D Baru",
                "specific_prices": [{"day": 1, "price": 200000}],
                "special_notes": "catatan harga",
            },
        )
        assert response.status_code == 200
        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        expected_prices = [
            {"day": 1, "price": 200000, "venue_id": 3749, "field_id": 1686}
        ]
        assert sent["specific_prices"] == [json.dumps(expected_prices)]
        assert sent["special_notes"] == ["catatan harga"]

        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"][0]
        assert detail["specific_prices"] == expected_prices
        assert detail["special_notes"] == "catatan harga"

        # Update berikutnya tanpa kunci harga harus memakai nilai lokal, bukan
        # mengirim daftar kosong ke AVM.
        state["after_save"] = [{**FIELD, "name": "Lapangan D Baru 2"}]
        response = client.patch(
            "/fields/1686",
            headers={"X-API-Key": API_KEY},
            json={"name": "Lapangan D Baru 2"},
        )
        assert response.status_code == 200
        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["specific_prices"] == [
            json.dumps(
                [{"day": 1, "price": 200000, "venue_id": 3749, "field_id": 1686}]
            )
        ]
        assert sent["special_notes"] == ["catatan harga"]


def test_create_remembers_specific_prices(make_config, mock, tmp_path):
    state = {
        "data": [FIELD],
        "after_save": [
            FIELD,
            {**FIELD, "id": 1690, "name": "Lapangan E", "images": [{"id": 2450}]},
        ],
    }
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/fields",
            headers={"X-API-Key": API_KEY},
            data={
                "name": "Lapangan E",
                "base_price": "150000",
                "specific_prices": '[{"day": 2, "price": 175000}]',
                "special_notes": "harga akhir pekan",
            },
            files={"image": ("lap.png", PNG, "image/png")},
        )
        assert response.status_code == 200
        assert response.json()["field_id"] == 1690
        detail = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        created = next(item for item in detail if item["field_id"] == 1690)
        assert created["specific_prices"] == [
            {"day": 2, "price": 175000, "venue_id": 3749, "field_id": 0}
        ]
        assert created["special_notes"] == "harga akhir pekan"


def test_update_unknown_field_is_404(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.patch(
            "/fields/9999", headers={"X-API-Key": API_KEY}, json={"name": "X"}
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


def test_delete_sends_flag_and_hides_local_field(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        state["after_save"] = []
        response = client.delete("/fields/1686", headers={"X-API-Key": API_KEY})
        assert response.status_code == 200
        body = response.json()
        assert body["deleted"] is True
        assert body["local_marked"] is True

        sent = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
        assert sent["field_id"] == ["1686"]
        assert sent["delete_field"] == ["true"]
        assert sent["ordered_network_images[0][id]"] == ["2440"]

        listing = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert all(item["field_id"] != 1686 for item in listing)
        assert (
            client.get("/fields/1686", headers={"X-API-Key": API_KEY}).status_code
            == 404
        )
        assert (
            client.patch(
                "/fields/1686",
                headers={"X-API-Key": API_KEY},
                json={"name": "X"},
            ).status_code
            == 404
        )


def test_delete_active_schedule_maps_to_409(make_config, mock, tmp_path):
    message = (
        "Tidak dapat menghapus lapangan karena masih memiliki jadwal aktif "
        "pada 2026-12-05 12:00 - 13:00 (reservation)"
    )
    state = {"data": [FIELD]}
    mock.set_responder(
        _responder(
            state,
            save_body={"error": True, "message": message, "status_code": 403},
        )
    )
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        response = client.delete("/fields/1686", headers={"X-API-Key": API_KEY})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "field_has_active_schedule"
        assert "jadwal aktif" in response.json()["error"]["message"]
        # Gagal hapus: lapangan tetap tampil di daftar lokal.
        listing = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert any(item["field_id"] == 1686 for item in listing)


def test_delete_write_disabled_returns_403(make_config, mock, tmp_path):
    app = _app(make_config, mock, tmp_path, write=False)
    with TestClient(app) as client:
        response = client.delete("/fields/1686", headers={"X-API-Key": API_KEY})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "write_disabled"
    assert mock.requests == []


def test_delete_unknown_field_is_404(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        response = client.delete("/fields/9999", headers={"X-API-Key": API_KEY})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert mock.requests == []


def test_sync_restores_field_that_still_exists_in_avm(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        state["after_save"] = []
        client.delete("/fields/1686", headers={"X-API-Key": API_KEY})
        # AVM masih mengembalikan lapangan (mis. hapus gagal di sisi lain):
        # sinkron berikutnya harus memunculkannya kembali.
        state["data"] = [FIELD]
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        listing = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()["fields"]
        assert any(item["field_id"] == 1686 for item in listing)


def test_ayo_payload_rejection_maps_to_422(make_config, mock, tmp_path):
    rejected = {"error": False, "message": "Wajib Upload Gambar", "status_code": 201}
    state = {"data": [FIELD]}
    mock.set_responder(_responder(state, save_body=rejected))
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        response = client.patch(
            "/fields/1686", headers={"X-API-Key": API_KEY}, json={"name": "X"}
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ayo_rejected"
        assert response.json()["error"]["message"] == "Wajib Upload Gambar"


def test_ayo_auth_failure_maps_to_502(make_config, mock, tmp_path):
    state = {"data": [FIELD]}
    mock.set_responder(
        _responder(
            state,
            save_body={"error": True, "message": "The Credential is Invalid", "status_code": 403},
        )
    )
    app = _app(make_config, mock, tmp_path)
    with TestClient(app) as client:
        client.post("/fields/sync", headers={"X-API-Key": API_KEY})
        response = client.patch(
            "/fields/1686", headers={"X-API-Key": API_KEY}, json={"name": "X"}
        )
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "ayo_auth_failed"