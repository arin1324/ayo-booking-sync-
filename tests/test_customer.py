"""T23–T31: sinkronisasi daftar pelanggan (M6, SPECS §11).

Semua data pelanggan di sini **rekaan** (Lampiran C). Tidak ada koneksi ke AYO
asli; endpoint pelanggan dilayani ``tests/mock_ayo.py``.
"""

from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import parse_qs, urlparse

import pytest
import httpx
from fastapi.testclient import TestClient

from app import api, clock, db
from app.ayo_client import AuthError, FetchError
from app.ayo_customer import CustomerClient, sign_unsupported
from app.customer_store import apply_customers, normalize_customer
from app.customer_sync import (
    customer_scheduler_loop,
    mark_auth_failed,
    sync_once,
)

from .mock_ayo import MockAyo

API_KEY = "a" * 40
TS = "2026-11-23T02:00:00Z"
CUSTOMER_TOKEN = "CUSTTOKEN123"
TEST_SIGNATURE = "SIG9999"


def _customer(cid: int, name: str) -> dict[str, object]:
    """Objek pelanggan samaran (bukan data asli)."""
    return {
        "avatar": f"upload/contoh-{cid}.png",
        "combined_name": name,
        "credit_balance": 0,
        "deleted_date": None,
        "email": f"pelanggan.{cid}@example.com",
        "first_name": "Pelanggan",
        "last_name": None,
        "id": cid,
        "is_deleted_account": 0,
        "latest_booking_date": "2026-11-23",
        "phone": f"6281200000{cid:03d}",
        "total_booking_cancelled": 1,
        "total_booking_success": 4,
        "username": f"pelanggan.{cid}",
    }


def _page(items, total: int) -> dict[str, object]:
    return {
        "data": items,
        "error": False,
        "message": "Data pelanggan venue",
        "signature": None,
        "status_code": 200,
        "total": total,
    }


def _json(payload, status: int = 200):
    return status, json.dumps(payload).encode("utf-8"), "application/json"


def _paged_responder(rows, page_len: int, fail_on_start: int | None = None):
    """Responder mock: memotong halaman ``page_len`` baris dari ``rows``."""

    def responder(path: str):
        query = parse_qs(urlparse(path).query)
        start = int(query.get("start_from", ["0"])[0])
        if fail_on_start is not None and start == fail_on_start:
            return 500, b"{}", "application/json"
        page = rows[start : start + page_len]
        return _json(_page(page, len(rows)))

    return responder


def make_client(
    mock: MockAyo,
    *,
    page_size: int,
    signer=None,
    token: str = CUSTOMER_TOKEN,
) -> CustomerClient:
    return CustomerClient(
        base_url=f"http://127.0.0.1:{mock.port}/api/v1/venue-owner",
        venue_id=3749,
        owner_user_id=1506075,
        page_size=page_size,
        timeout=5.0,
        token_provider=lambda: token,
        signer=signer or (lambda params: TEST_SIGNATURE),
        page_delay=0.0,
    )


def run_coro(mock: MockAyo, page_size: int, action, *, signer=None, token=CUSTOMER_TOKEN):
    """Jalankan ``action(client)`` dan tutup klien dalam satu event loop."""

    async def main():
        client = make_client(mock, page_size=page_size, signer=signer, token=token)
        try:
            return await action(client)
        finally:
            await client.aclose()

    return asyncio.run(main())


# --------------------------------------------------------------------------
# T23 — parser / pemetaan kolom
# --------------------------------------------------------------------------


def test_t23_parser_maps_fields_and_keeps_raw(conn):
    item = _customer(555, "Pelanggan Dua")
    norm = normalize_customer(item)
    assert norm["customer_id"] == 555
    assert norm["name"] == "Pelanggan Dua"
    assert norm["first_name"] == "Pelanggan"
    assert norm["username"] == "pelanggan.555"
    assert norm["email"] == "pelanggan.555@example.com"
    assert norm["phone"] == item["phone"]
    assert norm["latest_booking_date"] == "2026-11-23"
    assert norm["total_booking_success"] == 4
    assert norm["total_booking_cancelled"] == 1
    assert norm["is_deleted_account"] == 0
    # avatar/credit_balance/last_name hanya di raw.
    assert "avatar" not in norm
    assert "credit_balance" not in norm
    assert "last_name" in norm["raw"]

    stats = apply_customers(conn, [item], now=TS, mark_missing=True, total=1)
    assert stats["created"] == 1
    row = conn.execute("SELECT * FROM customers WHERE customer_id = 555").fetchone()
    assert row["name"] == "Pelanggan Dua"
    assert row["removed_at"] is None
    assert "avatar" in row["raw"] and "credit_balance" in row["raw"]
    # Tidak ada kolom avatar/credit_balance pada tabel.
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(customers)")}
    assert "avatar" not in columns
    assert "credit_balance" not in columns


# --------------------------------------------------------------------------
# T24 — paginasi
# --------------------------------------------------------------------------


def test_t24_pagination_advances_by_received_and_dedupes(conn):
    rows = [_customer(cid, f"Pelanggan {cid}") for cid in (555, 556, 557, 558, 559)]
    with MockAyo() as mock:
        # Server memotong 2 baris walau kita minta 5 -> start harus maju 2.
        mock.set_responder(_paged_responder(rows, page_len=2))
        fetched, total = run_coro(mock, 5, lambda c: c.fetch_all())

    assert total == 5
    assert sorted(int(r["id"]) for r in fetched) == [555, 556, 557, 558, 559]
    # 3 halaman (0->2->4); berhenti karena jumlah unik sudah mencapai total.
    assert len(mock.requests) == 3


def test_t24_duplicate_rows_are_deduped(conn):
    rows = [
        _customer(555, "Pelanggan Dua"),
        _customer(555, "Pelanggan Dua"),
        _customer(556, "Pelanggan Lima"),
    ]
    with MockAyo() as mock:
        mock.set_responder(_paged_responder(rows, page_len=3))
        fetched, total = run_coro(mock, 3, lambda c: c.fetch_all())
    assert total == 3  # 'total' dari AYO (bukan jumlah unik)
    assert sorted(int(r["id"]) for r in fetched) == [555, 556]


def test_t24_max_pages_guard(monkeypatch):
    import app.ayo_customer as mod

    monkeypatch.setattr(mod, "MAX_PAGES", 3)
    rows = [_customer(cid, f"Pelanggan {cid}") for cid in range(1, 100)]
    with MockAyo() as mock:
        # Total dilaporkan besar supaya loop bergantung pada batas halaman.
        mock.set_responder(
            lambda path: _json(_page(rows[:2], 10_000))
        )
        fetched, _ = run_coro(mock, 2, lambda c: c.fetch_all())
    assert len(mock.requests) == 3
    # Baris yang sama berulang -> tetap terdedup.
    assert len(fetched) == 2


# --------------------------------------------------------------------------
# T25 — satu halaman gagal: tidak ada perubahan database
# --------------------------------------------------------------------------


def test_t25_page_failure_leaves_db_unchanged(conn, make_config):
    rows = [_customer(cid, f"Pelanggan {cid}") for cid in (555, 556, 557)]
    cfg = make_config()
    with MockAyo() as mock:
        mock.set_responder(_paged_responder(rows, page_len=1, fail_on_start=1))
        with pytest.raises(FetchError):
            run_coro(mock, 1, lambda c: sync_once(conn, c, cfg, full=True))

    assert conn.execute("SELECT COUNT(*) AS c FROM customers").fetchone()["c"] == 0
    assert db.get_state(conn, "customers_last_full_at") is None


# --------------------------------------------------------------------------
# T26 — penandaan hilang (dua kali berturut-turut)
# --------------------------------------------------------------------------


def test_t26_missing_marking(conn):
    a, b = _customer(555, "Pelanggan Dua"), _customer(556, "Pelanggan Lima")
    apply_customers(conn, [a, b], now=TS, mark_missing=True, total=2)

    apply_customers(conn, [a], now="2026-11-24T02:00:00Z", mark_missing=True, total=1)
    row_b = conn.execute("SELECT * FROM customers WHERE customer_id=556").fetchone()
    assert row_b["missed_syncs"] == 1
    assert row_b["removed_at"] is None

    apply_customers(conn, [a], now="2026-11-25T02:00:00Z", mark_missing=True, total=1)
    row_b = conn.execute("SELECT * FROM customers WHERE customer_id=556").fetchone()
    assert row_b["missed_syncs"] == 2
    assert row_b["removed_at"] == "2026-11-25T02:00:00Z"

    stats = apply_customers(conn, [a, b], now="2026-11-26T02:00:00Z", mark_missing=True, total=2)
    row_b = conn.execute("SELECT * FROM customers WHERE customer_id=556").fetchone()
    assert row_b["missed_syncs"] == 0
    assert row_b["removed_at"] is None
    assert stats["restored"] >= 1


# --------------------------------------------------------------------------
# T27 — sinkronisasi ringan tidak menandai hilang
# --------------------------------------------------------------------------


def test_t27_light_never_marks_missing(conn):
    a, b = _customer(555, "Pelanggan Dua"), _customer(556, "Pelanggan Lima")
    apply_customers(conn, [a, b], now=TS, mark_missing=True, total=2)
    apply_customers(conn, [a], now="2026-11-24T02:00:00Z", mark_missing=False)
    row_b = conn.execute("SELECT * FROM customers WHERE customer_id=556").fetchone()
    assert row_b["missed_syncs"] == 0
    assert row_b["removed_at"] is None
    assert db.get_state(conn, "customers_last_light_at") == "2026-11-24T02:00:00Z"
    # Ringan tidak menyentuh penanda sinkronisasi penuh.
    assert db.get_state(conn, "customers_last_full_at") == TS


# --------------------------------------------------------------------------
# T28 — isolasi status autentikasi pelanggan vs kalender
# --------------------------------------------------------------------------


def test_t28_auth_failed_is_isolated(conn):
    with conn:
        db.set_state(conn, "auth_ok", "1")
    mark_auth_failed(conn, None, clock.now(), "AuthError")
    assert db.get_state(conn, "customers_auth_ok") == "0"
    assert db.get_state(conn, "customers_last_error") == "AuthError"
    # Status kalender tidak tersentuh.
    assert db.get_state(conn, "auth_ok") == "1"


def test_t28_health_shows_customers_block_separately(tmp_path, make_config):
    db_path = tmp_path / "h.db"
    connection = db.connect(str(db_path))
    db.init_schema(connection)
    with connection:
        db.set_state(connection, "customers_auth_ok", "0")
        db.set_state(connection, "customers_last_full_at", TS)
    connection.close()

    cfg = make_config(db_path=str(db_path), api_key=API_KEY, customer_enabled=True)
    app = api.create_app(cfg, start_scheduler=False)
    with TestClient(app) as client:
        body = client.get("/health").json()
    assert body["customers"] == {
        "enabled": True,
        "auth_ok": False,
        "last_full_sync_at": TS,
    }
    # Blok kalender tetap independen.
    assert body["auth_ok"] is True


# --------------------------------------------------------------------------
# T29 — tidak ada rahasia/data pribadi di log; /health bersih
# --------------------------------------------------------------------------


def test_t29_no_secrets_or_contact_in_logs(conn, make_config, caplog):
    cfg = make_config()
    row = _customer(555, "Pelanggan Dua")
    with MockAyo() as mock:
        mock.set_responder(lambda path: _json(_page([row], 1)))
        stop = asyncio.Event()

        async def main():
            client = make_client(mock, page_size=10)
            task = asyncio.create_task(
                customer_scheduler_loop(
                    conn, client, cfg, stop_event=stop, tick_seconds=0.01
                )
            )
            await asyncio.sleep(0.2)
            stop.set()
            await asyncio.wait_for(task, timeout=2)
            await client.aclose()

        with caplog.at_level(logging.DEBUG):
            asyncio.run(main())

    text = caplog.text
    for secret in (
        CUSTOMER_TOKEN,
        TEST_SIGNATURE,
        "pelanggan.555@example.com",
        row["phone"],
    ):
        assert secret not in text
    # Data benar-benar tersimpan.
    assert conn.execute("SELECT COUNT(*) AS c FROM customers").fetchone()["c"] == 1


# --------------------------------------------------------------------------
# T31 — fitur mati: tidak ada request ke host pelanggan
# --------------------------------------------------------------------------


def test_t31_disabled_never_calls_customer_endpoint(tmp_path, make_config, lampiran_a):
    token_path = tmp_path / "mobile_token"
    token_path.write_text("TESTTOKEN123", encoding="utf-8")
    with MockAyo() as mock:
        mock.set_json(lampiran_a)
        cfg = make_config(
            mock=mock,
            db_path=str(tmp_path / "d.db"),
            api_key=API_KEY,
            token_file=str(token_path),
            customer_enabled=False,
        )
        app = api.create_app(cfg, start_scheduler=True)
        with TestClient(app) as client:
            client.get("/health")
        paths = mock.requests
    assert paths, "scheduler kalender seharusnya memanggil mock"
    assert not any("customer-lists" in p for p in paths)


def test_od10_signature_not_configured_blocks_request():
    """Tanpa penanda tangan resmi, tidak ada request yang dikirim ke AYO."""
    with MockAyo() as mock:
        with pytest.raises(FetchError):
            run_coro(
                mock, 10, lambda c: c.fetch_page(0), signer=sign_unsupported
            )
    assert mock.requests == []


# --------------------------------------------------------------------------
# Konfigurasi: pemilih sumber & validasi nilai wajib
# --------------------------------------------------------------------------


def test_config_rejects_unavailable_openapi_source():
    from app.config import ConfigError, load_config

    env = {"AYO_API_KEY": "a" * 40}
    with pytest.raises(ConfigError):
        load_config({**env, "AYO_CALENDAR_SOURCE": "openapi"})
    with pytest.raises(ConfigError):
        load_config({**env, "AYO_CUSTOMER_SOURCE": "openapi"})


def test_config_requires_customer_ids_when_enabled():
    from app.config import ConfigError, load_config

    base = {"AYO_API_KEY": "a" * 40, "AYO_CUSTOMER_ENABLED": "true"}
    with pytest.raises(ConfigError):
        load_config(base)
    with pytest.raises(ConfigError):
        load_config({**base, "AYO_CUSTOMER_OWNER_USER_ID": "1506075"})
    cfg = load_config(
        {
            **base,
            "AYO_CUSTOMER_OWNER_USER_ID": "1506075",
            "AYO_CUSTOMER_VENUE_ID": "3749",
            "AYO_CUSTOMER_PAGE_SIZE": "10",
        }
    )
    assert cfg.customer_owner_user_id == 1506075
    assert cfg.customer_venue_id == 3749
    assert cfg.customer_page_size == 10


# --------------------------------------------------------------------------
# Signature (pola Open API resmi, dihitung ulang per halaman)
# --------------------------------------------------------------------------


def test_config_customer_token_defaults_to_calendar_token():
    from app.config import load_config

    base = {"AYO_API_KEY": "a" * 40}
    # Tanpa penimpaan: memakai berkas token kalender (mobile_token).
    assert load_config(base).customer_token_file == "/etc/ayo-sync/mobile_token"
    assert (
        load_config({**base, "AYO_TOKEN_FILE": "/tmp/mobile_token"}).customer_token_file
        == "/tmp/mobile_token"
    )
    # Penimpaan khusus pelanggan tetap dihormati.
    assert (
        load_config(
            {
                **base,
                "AYO_TOKEN_FILE": "/tmp/mobile_token",
                "AYO_CUSTOMER_TOKEN_FILE": "/tmp/customer_token",
            }
        ).customer_token_file
        == "/tmp/customer_token"
    )


def test_customer_signature_follows_openapi_pattern():
    from app import ayo_signature
    from app.customer_signature import sign_customer

    params = {
        "token": "tok",
        "user_id": "1506075",
        "venue_id": "3749",
        "start_from": "0",
        "limit": "10",
        "with_trashed": "true",
        "sort_by": "latest_desc",
    }
    assert sign_customer(params, "kunci-uji") == ayo_signature.sign(params, "kunci-uji")


def test_customer_signature_changes_with_start_from_and_limit():
    from app.customer_signature import sign_customer

    base = {
        "token": "tok",
        "user_id": "1506075",
        "venue_id": "3749",
        "start_from": "0",
        "limit": "10",
        "with_trashed": "true",
        "sort_by": "latest_desc",
    }
    s0 = sign_customer(base, "kunci-uji")
    s_start = sign_customer({**base, "start_from": "10"}, "kunci-uji")
    s_limit = sign_customer({**base, "limit": "20"}, "kunci-uji")
    assert len({s0, s_start, s_limit}) == 3


def test_customer_signature_missing_key_fails_closed():
    from app.customer_signature import sign_customer

    with pytest.raises(FetchError):
        sign_customer({"a": "1"}, "")


def test_customer_client_resigns_each_page_and_uses_limit_10():
    from app.customer_signature import make_signer

    rows = [_customer(cid, f"Pelanggan {cid}") for cid in range(1, 13)]
    with MockAyo() as mock:
        mock.set_responder(_paged_responder(rows, page_len=10))
        signer = make_signer(lambda: "KUNCIUJI")
        fetched, total = run_coro(mock, 10, lambda c: c.fetch_all(), signer=signer)

    assert total == 12 and len(fetched) == 12
    queries = [parse_qs(urlparse(p).query) for p in mock.requests]
    assert len(queries) == 2
    assert all(q["limit"][0] == "10" for q in queries)
    assert queries[0]["start_from"][0] == "0"
    assert queries[1]["start_from"][0] == "10"
    # Signature berbeda karena start_from berbeda.
    assert queries[0]["signature"][0] != queries[1]["signature"][0]


# --------------------------------------------------------------------------
# T30 — /customer gabungan + flag kontak
# --------------------------------------------------------------------------


def _seed_customer_app(tmp_path, make_config, *, contact: bool):
    db_path = tmp_path / f"cust-{contact}.db"
    connection = db.connect(str(db_path))
    db.init_schema(connection)
    with connection:
        connection.execute(
            "INSERT INTO bookings (source, booking_id, booking_date, field_id, "
            "start_time, end_time, customer, customer_id, status, price, "
            "payment_method, payment_rule, addons, created_at, raw, first_seen_at, "
            "updated_at, removed_at) VALUES "
            "('order',1001,'2026-11-23',10479,'08:00','09:00','Pelanggan Dua',555,"
            "'FINISHED',150000,'','MANUAL','',?, '{}', ?, ?, NULL),"
            "('reservation',2002,'2026-11-24',10480,'07:00','08:00','Tamu Manual',0,"
            "'MANUAL',1,'','MANUAL','',?, '{}', ?, ?, NULL)",
            (TS, TS, TS, TS, TS, TS),
        )
        apply_customers(
            connection, [_customer(555, "Pelanggan Dua")], now=TS, mark_missing=True, total=1
        )
    connection.close()
    cfg = make_config(
        db_path=str(db_path),
        api_key=API_KEY,
        expose_customer=True,
        expose_customer_contact=contact,
    )
    return api.create_app(cfg, start_scheduler=False)


def test_t30_customer_merged_and_contact_flag(tmp_path, make_config):
    headers = {"X-API-Key": API_KEY}

    app_no = _seed_customer_app(tmp_path, make_config, contact=False)
    with TestClient(app_no) as client:
        body = client.get("/customer", headers=headers).json()
    by_id = {c["customer_id"]: c for c in body["customers"]}
    assert 555 in by_id and by_id[555]["type"] == "account"
    assert by_id[555]["username"] == "pelanggan.555"
    assert "phone" not in by_id[555] and "email" not in by_id[555]
    assert by_id[0]["type"] == "guest" and by_id[0]["name"] == "Tamu Manual"

    app_yes = _seed_customer_app(tmp_path, make_config, contact=True)
    with TestClient(app_yes) as client:
        body = client.get("/customer", headers=headers).json()
    by_id = {c["customer_id"]: c for c in body["customers"]}
    assert by_id[555]["phone"] == "6281200000555"
    assert by_id[555]["email"] == "pelanggan.555@example.com"


def test_customer_http_200_body_403_is_auth_error():
    """AYO membalas HTTP 200 untuk kredensial salah; body 403 harus AuthError."""
    response = httpx.Response(
        200,
        json={
            "error": True,
            "message": "Invalid Credential",
            "data": None,
            "status_code": 403,
        },
    )
    with pytest.raises(AuthError):
        CustomerClient._parse(response)
