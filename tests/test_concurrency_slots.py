"""Kunci per lapangan+tanggal menyerialkan cek bentrok + tulis booking.

Dua permintaan bersamaan untuk lapangan dan tanggal yang sama tidak boleh
berjalan berbarengan; lapangan berbeda boleh paralel.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from app import api, db

API_KEY = "k" * 32
HEADERS = {"X-API-Key": API_KEY}


def _seed_field(app: Any, field_id: int) -> None:
    conn = app.state.db.conn()
    db.init_schema(conn)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO fields (tenant_id, field_id, name, sport, "
            "session_duration, open_time, close_time, updated_at) "
            "VALUES (1, ?, 'Lapangan Uji', 'Padel', 60, '07:00', '23:00', ?)",
            (field_id, "2026-12-01T00:00:00Z"),
        )


def _body(
    field_id: int,
    start: str = "10:00",
    end: str = "11:00",
    day: str = "2026-12-05",
) -> dict[str, Any]:
    return {
        "field_id": field_id,
        "date": day,
        "start_time": start,
        "end_time": end,
        "total_price": 150000,
        "user": {"name": "Pelanggan Uji"},
        "confirm": True,
    }


def _fake_perform_factory(peak: dict[str, int]):
    active = 0

    async def fake_perform(
        cfg: Any,
        provider: Any,
        lock: Any,
        payload: dict[str, Any],
        **kwargs: Any,
    ) -> dict[str, Any]:
        nonlocal active
        active += 1
        peak["max"] = max(peak["max"], active)
        try:
            await asyncio.sleep(0.05)
        finally:
            active -= 1
        return {"saved": True, "duplicate": False, "date": payload["date"]}

    return fake_perform


def _app(make_config, tmp_path: Any) -> Any:
    cfg = make_config(
        db_path=str(tmp_path / "app.db"),
        serve_db_path=str(tmp_path / "app.db"),
        production_db_path=str(tmp_path / "prod.db"),
        avm_db_path=str(tmp_path / "app.db"),
        api_key=API_KEY,
        api_rate_limit=1000,
        write_enabled=True,
        api_token="T",
        private_key="K",
        venue_code="V",
    )
    return api.create_app(cfg, start_scheduler=False)


def test_same_field_and_date_is_serialized(make_config, tmp_path, monkeypatch):
    app = _app(make_config, tmp_path)
    _seed_field(app, 10479)
    peak = {"max": 0}
    monkeypatch.setattr(api, "_perform_create", _fake_perform_factory(peak))

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await asyncio.gather(
                client.post("/bookings", json=_body(10479, "10:00", "11:00"), headers=HEADERS),
                client.post("/bookings", json=_body(10479, "11:00", "12:00"), headers=HEADERS),
            )

    responses = asyncio.run(scenario())
    assert [r.status_code for r in responses] == [200, 200]
    assert peak["max"] == 1


def test_date_is_normalized_in_lock_key(make_config, tmp_path, monkeypatch):
    """Tanggal dengan spasi harus memakai kunci yang sama setelah validasi."""
    app = _app(make_config, tmp_path)
    _seed_field(app, 10479)
    peak = {"max": 0}
    monkeypatch.setattr(api, "_perform_create", _fake_perform_factory(peak))

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await asyncio.gather(
                client.post("/bookings", json=_body(10479, day="2026-12-05"), headers=HEADERS),
                client.post("/bookings", json=_body(10479, day=" 2026-12-05 "), headers=HEADERS),
            )

    responses = asyncio.run(scenario())
    assert [r.status_code for r in responses] == [200, 200]
    assert peak["max"] == 1


def test_different_fields_run_in_parallel(make_config, tmp_path, monkeypatch):
    app = _app(make_config, tmp_path)
    _seed_field(app, 10479)
    _seed_field(app, 10480)
    peak = {"max": 0}
    monkeypatch.setattr(api, "_perform_create", _fake_perform_factory(peak))

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await asyncio.gather(
                client.post("/bookings", json=_body(10479), headers=HEADERS),
                client.post("/bookings", json=_body(10480), headers=HEADERS),
            )

    responses = asyncio.run(scenario())
    assert [r.status_code for r in responses] == [200, 200]
    assert peak["max"] == 2


def test_slot_lock_key_includes_tenant(make_config, tmp_path):
    app = _app(make_config, tmp_path)
    state = app.state
    first = api._slot_lock(state, (1, 10479, "2026-12-05"))
    second = api._slot_lock(state, (2, 10479, "2026-12-05"))
    assert first is not second
    assert api._slot_lock(state, (1, 10479, "2026-12-05")) is first
