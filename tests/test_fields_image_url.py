"""URL gambar lapangan: melengkapi path relatif AYO (``AYO_IMAGE_BASE_URL``)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import api, db
from app.api import _apply_image_urls, _image_full_url

API_KEY = "a" * 40
TS = "2026-12-01T00:00:00Z"
BASE = "https://asset.ayo.co.id"


def test_image_full_url_rules() -> None:
    assert (
        _image_full_url("image/venue-field/a.jpg", BASE)
        == f"{BASE}/image/venue-field/a.jpg"
    )
    assert _image_full_url("/image/x.jpg", BASE) == f"{BASE}/image/x.jpg"
    assert _image_full_url("https://cdn/x.jpg", BASE) == "https://cdn/x.jpg"
    # Aset bawaan aplikasi AYO → bukan file server.
    assert _image_full_url("assets/img/field-default.jpg", BASE) is None
    assert _image_full_url("", BASE) is None
    assert _image_full_url(None, BASE) is None
    assert _image_full_url("image/x.jpg", "") is None


def test_apply_image_urls_mixed() -> None:
    images = [
        {"id": 1, "image": "assets/img/field-default.jpg"},
        {"id": 2, "image": "image/venue-field/b.jpg"},
    ]
    enriched, primary = _apply_image_urls(images, 1, BASE)
    assert "url" not in enriched[0]
    assert enriched[1]["url"] == f"{BASE}/image/venue-field/b.jpg"
    # id utama (1) tak punya URL → jatuh ke gambar pertama yang punya URL.
    assert primary == f"{BASE}/image/venue-field/b.jpg"


def test_apply_image_urls_prefers_primary_id() -> None:
    images = [
        {"id": 1, "image": "image/venue-field/a.jpg"},
        {"id": 2, "image": "image/venue-field/b.jpg"},
    ]
    _enriched, primary = _apply_image_urls(images, 2, BASE)
    assert primary == f"{BASE}/image/venue-field/b.jpg"


def test_fields_detail_exposes_image_url(tmp_path, make_config) -> None:
    db_path = tmp_path / "img.db"
    conn = db.connect(str(db_path))
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT INTO fields (field_id, name, sport, session_duration, open_time, "
            "close_time, updated_at, image_id, images, image_ids) VALUES "
            "(1664, 'Padel #1', 'Padel', 60, '08:00', '22:00', ?, 2418, ?, ?)",
            (
                TS,
                json.dumps([{"id": 2418, "image": "image/venue-field/aaa.jpg"}]),
                json.dumps([2418]),
            ),
        )
    conn.close()

    cfg = make_config(db_path=str(db_path), api_key=API_KEY)
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        body = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()
    field = body["fields"][0]
    assert field["image_url"] == f"{BASE}/image/venue-field/aaa.jpg"
    assert field["images"][0]["url"] == f"{BASE}/image/venue-field/aaa.jpg"


def test_image_base_url_can_be_overridden(tmp_path, make_config) -> None:
    db_path = tmp_path / "img2.db"
    conn = db.connect(str(db_path))
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT INTO fields (field_id, name, sport, session_duration, open_time, "
            "close_time, updated_at, image_id, images, image_ids) VALUES "
            "(1664, 'Padel #1', 'Padel', 60, '08:00', '22:00', ?, 9, ?, ?)",
            (TS, json.dumps([{"id": 9, "image": "image/venue-field/x.jpg"}]), json.dumps([9])),
        )
    conn.close()

    cfg = make_config(
        db_path=str(db_path), api_key=API_KEY, image_base_url="https://contoh.test"
    )
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        body = client.get(
            "/fields", params={"detail": "true"}, headers={"X-API-Key": API_KEY}
        ).json()
    assert body["fields"][0]["image_url"] == "https://contoh.test/image/venue-field/x.jpg"
