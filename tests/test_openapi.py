"""Klien AYO Open API terhadap server tiruan (bukan AYO asli)."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import pytest

from app import ayo_openapi, ayo_signature
from app.ayo_client import AuthError, FetchError

TOKEN = "TESTTOKEN123"
KEY = "TESTKEY456"
VENUE = "ABCDEFGHIJ"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _record_and_reply(self) -> None:
        mock: "MockOpenApi" = self.server.mock  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        mock.paths.append(self.path)
        mock.methods.append(self.command)
        try:
            mock.bodies.append(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            mock.bodies.append(None)
        status, body, content_type = mock.response
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (nama wajib)
        self._record_and_reply()

    def do_POST(self) -> None:  # noqa: N802 (nama wajib)
        self._record_and_reply()

    def log_message(self, *args: Any) -> None:
        """Matikan log bawaan agar tidak bocor URL/body."""


class MockOpenApi:
    def __init__(self) -> None:
        self.paths: list[str] = []
        self.methods: list[str] = []
        self.bodies: list[Any] = []
        self.response: tuple[int, bytes, str] = (
            200,
            b'{"error": false, "data": []}',
            "application/json",
        )
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def set_json(self, payload: Any, status: int = 200) -> None:
        self.response = (status, json.dumps(payload).encode("utf-8"), "application/json")

    def set_raw(self, payload: str, status: int = 200, content_type: str = "text/plain") -> None:
        self.response = (status, payload.encode("utf-8"), content_type)

    @property
    def base_url(self) -> str:
        assert self._httpd is not None
        return f"http://127.0.0.1:{self._httpd.server_address[1]}/api/v2/third-party"

    def start(self) -> "MockOpenApi":
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._httpd.mock = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def __enter__(self) -> "MockOpenApi":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()


def _client(mock: MockOpenApi) -> ayo_openapi.OpenApiClient:
    return ayo_openapi.OpenApiClient(
        base_url=mock.base_url,
        venue_code=VENUE,
        api_token=TOKEN,
        private_key=KEY,
        timeout=5.0,
    )


def test_list_fields_sends_signed_body():
    with MockOpenApi() as mock:
        mock.set_json({"error": False, "status_code": 200, "data": [{"id": 1}]})
        client = _client(mock)

        async def run():
            try:
                return await client.list_fields()
            finally:
                await client.aclose()

        data = asyncio.run(run())

    assert data == [{"id": 1}]
    assert mock.paths == ["/api/v2/third-party/list-fields"]
    body = mock.bodies[0]
    assert body["token"] == TOKEN
    assert body["signature"] == ayo_signature.sign({"token": TOKEN}, KEY)
    assert "signature" not in ayo_signature.signing_string(body).split("&")[0]


def test_http_200_with_body_403_is_auth_error():
    """AYO membalas HTTP 200 untuk kredensial salah; body 403 harus AuthError."""
    with MockOpenApi() as mock:
        mock.set_json(
            {
                "error": True,
                "message": "Invalid Credential",
                "data": None,
                "status_code": 403,
            }
        )
        client = _client(mock)

        async def run():
            try:
                await client.list_fields()
            except AuthError:
                return "AuthError"
            finally:
                await client.aclose()
            return None

        assert asyncio.run(run()) == "AuthError"


def test_list_bookings_path_and_filters():
    with MockOpenApi() as mock:
        mock.set_json({"error": False, "data": [{"booking_id": "BK/1"}]})
        client = _client(mock)

        async def run():
            try:
                return await client.list_bookings(date="2023-02-06", status="SUCCESS")
            finally:
                await client.aclose()

        asyncio.run(run())

    assert mock.paths[0].endswith(f"/list-bookings/{VENUE}")
    body = mock.bodies[0]
    assert body["date"] == "2023-02-06"
    assert body["status"] == "SUCCESS"
    assert body["signature"] == ayo_signature.sign(
        {"token": TOKEN, "date": "2023-02-06", "status": "SUCCESS"}, KEY
    )


def test_http_401_raises_auth_error():
    with MockOpenApi() as mock:
        mock.set_raw('{"error": true, "message": "Invalid Signature"}', status=401)
        client = _client(mock)

        async def run():
            try:
                await client.list_fields()
            finally:
                await client.aclose()

        with pytest.raises(AuthError):
            asyncio.run(run())


def test_body_error_signature_message_is_auth_error():
    with MockOpenApi() as mock:
        mock.set_json({"error": True, "message": "Invalid Signature"})
        client = _client(mock)

        async def run():
            try:
                await client.list_fields()
            finally:
                await client.aclose()

        with pytest.raises(AuthError):
            asyncio.run(run())


def test_invalid_json_raises_fetch_error():
    with MockOpenApi() as mock:
        mock.set_raw("bukan json")
        client = _client(mock)

        async def run():
            try:
                await client.list_fields()
            finally:
                await client.aclose()

        with pytest.raises(FetchError):
            asyncio.run(run())


def test_empty_credentials_never_send_request():
    with MockOpenApi() as mock:
        client = ayo_openapi.OpenApiClient(
            base_url=mock.base_url, venue_code=VENUE, api_token="", private_key=KEY
        )

        async def run():
            try:
                await client.list_fields()
            except FetchError:
                return "FetchError"
            finally:
                await client.aclose()
            return None

        assert asyncio.run(run()) == "FetchError"
        assert mock.paths == []


def test_unknown_filter_rejected():
    with MockOpenApi() as mock:
        client = _client(mock)

        async def run():
            try:
                await client.list_bookings(unknown="x")
            finally:
                await client.aclose()

        with pytest.raises(ValueError):
            asyncio.run(run())


def test_token_and_key_never_in_logs(caplog):
    with MockOpenApi() as mock:
        mock.set_json({"error": False, "data": []})
        client = _client(mock)

        async def run():
            try:
                return await client.list_fields()
            finally:
                await client.aclose()

        with caplog.at_level("DEBUG"):
            asyncio.run(run())

    assert TOKEN not in caplog.text
    assert KEY not in caplog.text


# --------------------------------------------------------------------------
# create-reservation (endpoint tulis)
# --------------------------------------------------------------------------

CREATE_ARGS = {
    "field_id": 1664,
    "date": "2026-11-26",
    "start_time": "10:00:00",
    "end_time": "11:00:00",
    "total_price": 50000,
    "user": {
        "name": "Uji Sandbox",
        "email": "uji.sandbox@example.com",
        "phone": "081200000001",
    },
}


def test_create_reservation_sends_signed_post_body():
    with MockOpenApi() as mock:
        mock.set_json({"error": False, "data": {"booking_id": "MN/1330/1"}})
        client = _client(mock)

        async def run():
            try:
                return await client.create_reservation(**CREATE_ARGS)
            finally:
                await client.aclose()

        status, body = asyncio.run(run())

    assert status == 200
    assert body["data"]["booking_id"] == "MN/1330/1"
    assert mock.paths == ["/api/v2/third-party/create-reservation"]
    assert mock.methods == ["POST"]

    sent = mock.bodies[0]
    assert sent["token"] == TOKEN
    assert sent["field_id"] == 1664
    assert sent["date"] == "2026-11-26"
    assert sent["user"] == CREATE_ARGS["user"]
    payload = {key: value for key, value in sent.items() if key != "signature"}
    assert sent["signature"] == ayo_signature.sign(payload, KEY)
    # Urutan nested dipertahankan pada query string yang ditandatangani.
    signing = ayo_signature.signing_string(payload)
    assert signing.index("user%5Bname%5D") < signing.index("user%5Bemail%5D")
    assert signing.index("user%5Bemail%5D") < signing.index("user%5Bphone%5D")


def test_create_reservation_error_body_returned_as_is():
    with MockOpenApi() as mock:
        mock.set_json(
            {"error": True, "message": "Invalid Signature"}, status=422
        )
        client = _client(mock)

        async def run():
            try:
                return await client.create_reservation(**CREATE_ARGS)
            finally:
                await client.aclose()

        status, body = asyncio.run(run())

    assert status == 422
    assert body == {"error": True, "message": "Invalid Signature"}


def test_create_reservation_http_401_raises_auth_error():
    with MockOpenApi() as mock:
        mock.set_json({"error": True, "message": "Invalid Signature"}, status=401)
        client = _client(mock)

        async def run():
            try:
                await client.create_reservation(**CREATE_ARGS)
            finally:
                await client.aclose()

        with pytest.raises(AuthError) as excinfo:
            asyncio.run(run())

    assert "Invalid Signature" in str(excinfo.value)


def test_create_reservation_http_403_validation_body_returned():
    """AYO memakai 403 untuk validasi; body validasi dikembalikan apa adanya."""
    with MockOpenApi() as mock:
        mock.set_json(
            {
                "error": True,
                "message": "The start time does not match the format H:i:s.",
                "status_code": 403,
            },
            status=403,
        )
        client = _client(mock)

        async def run():
            try:
                return await client.create_reservation(**CREATE_ARGS)
            finally:
                await client.aclose()

        status, body = asyncio.run(run())

    assert status == 403
    assert body["error"] is True
    assert "H:i:s" in body["message"]


def test_create_reservation_http_403_invalid_credential_is_auth_error():
    with MockOpenApi() as mock:
        mock.set_json({"error": True, "message": "Invalid Credential"}, status=403)
        client = _client(mock)

        async def run():
            try:
                await client.create_reservation(**CREATE_ARGS)
            finally:
                await client.aclose()

        with pytest.raises(AuthError):
            asyncio.run(run())


def _fake_cfg(
    mock: MockOpenApi, *, env: str = "sandbox", write_enabled: bool = True
) -> SimpleNamespace:
    return SimpleNamespace(
        env=env,
        openapi_base_url=mock.base_url,
        venue_code=VENUE,
        api_token=TOKEN,
        private_key=KEY,
        http_timeout=5.0,
        write_enabled=write_enabled,
    )


def _create_argv(*extra: str) -> list[str]:
    return [
        "--create-reservation",
        "--field-id",
        "1664",
        "--date",
        "2026-11-26",
        "--start-time",
        "10:00:00",
        "--end-time",
        "11:00:00",
        "--total-price",
        "50000",
        "--user-name",
        "Uji Sandbox",
        "--user-email",
        "uji.sandbox@example.com",
        "--user-phone",
        "081200000001",
        *extra,
    ]


def test_cli_create_without_confirm_write_sends_nothing(monkeypatch, capsys):
    with MockOpenApi() as mock:
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock)
        )
        code = ayo_openapi.main(_create_argv())

    assert code == 3
    assert mock.paths == []
    out = capsys.readouterr().out
    assert TOKEN not in out
    assert KEY not in out
    assert "--confirm-write" in out


def test_cli_create_with_confirm_write_sends_once(monkeypatch, capsys):
    with MockOpenApi() as mock:
        mock.set_json(
            {"error": False, "data": {"booking_id": "MN/1330/261125/0000001"}}
        )
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock)
        )
        code = ayo_openapi.main(_create_argv("--confirm-write"))

    assert code == 0
    assert mock.methods == ["POST"]
    out = capsys.readouterr().out
    assert "BOOKING_ID: MN/1330/261125/0000001" in out
    assert TOKEN not in out
    assert KEY not in out
    assert mock.bodies[0]["signature"] not in out


def test_cli_create_normalizes_time_to_hms(monkeypatch, capsys):
    """CLI harus mengirim detik (H:i:s); hanya jam:menit ditambah ``:00``."""
    with MockOpenApi() as mock:
        mock.set_json({"error": False, "data": {"booking_id": "MN/1330/1"}})
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock)
        )
        argv = _create_argv("--confirm-write")
        argv[argv.index("--start-time") + 1] = "10:00"
        argv[argv.index("--end-time") + 1] = "11:00"
        code = ayo_openapi.main(argv)

    assert code == 0
    assert mock.bodies[0]["start_time"] == "10:00:00"
    assert mock.bodies[0]["end_time"] == "11:00:00"


def test_cli_create_write_disabled_blocks_even_with_confirm(monkeypatch, capsys):
    with MockOpenApi() as mock:
        monkeypatch.setattr(
            ayo_openapi,
            "load_config",
            lambda **kwargs: _fake_cfg(mock, write_enabled=False),
        )
        code = ayo_openapi.main(_create_argv("--confirm-write"))

    assert code == 3
    assert mock.paths == []
    out = capsys.readouterr().out
    assert "AYO_WRITE_ENABLED" in out
    assert TOKEN not in out


def test_cli_create_production_requires_both_confirmations(monkeypatch, capsys):
    with MockOpenApi() as mock:
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock, env="production")
        )
        code = ayo_openapi.main(_create_argv("--confirm-write"))

    assert code == 3
    assert mock.paths == []
    assert "--confirm-production" in capsys.readouterr().out


def test_cli_create_production_with_both_confirmations_sends(monkeypatch):
    with MockOpenApi() as mock:
        mock.set_json({"error": False, "data": {"booking_id": "MN/1"}})
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock, env="production")
        )
        code = ayo_openapi.main(
            _create_argv("--confirm-write", "--confirm-production")
        )

    assert code == 0
    assert mock.methods == ["POST"]


# --------------------------------------------------------------------------
# cancel-reservation (endpoint tulis)
# --------------------------------------------------------------------------


def test_cancel_reservation_sends_signed_post_body():
    with MockOpenApi() as mock:
        mock.set_json(
            {
                "error": False,
                "data": {
                    "reservation_time_id": 50586,
                    "booking_id": "MN/1330/261125/0000001",
                    "status": "CANCELLED",
                },
            }
        )
        client = _client(mock)

        async def run():
            try:
                return await client.cancel_reservation(order_detail_id=50586)
            finally:
                await client.aclose()

        status, body = asyncio.run(run())

    assert status == 200
    assert body["data"]["status"] == "CANCELLED"
    assert mock.paths == ["/api/v2/third-party/cancel-reservation"]
    assert mock.methods == ["POST"]
    sent = mock.bodies[0]
    assert sent["token"] == TOKEN
    assert sent["order_detail_id"] == 50586
    assert sent["signature"] == ayo_signature.sign(
        {"token": TOKEN, "order_detail_id": 50586}, KEY
    )


def test_cancel_reservation_error_body_returned_as_is():
    with MockOpenApi() as mock:
        mock.set_json(
            {"error": True, "message": "Reservation not found"}, status=422
        )
        client = _client(mock)

        async def run():
            try:
                return await client.cancel_reservation(order_detail_id=1)
            finally:
                await client.aclose()

        status, body = asyncio.run(run())

    assert status == 422
    assert body == {"error": True, "message": "Reservation not found"}


def test_cancel_reservation_http_401_raises_auth_error():
    with MockOpenApi() as mock:
        mock.set_json({"error": True, "message": "Invalid Signature"}, status=401)
        client = _client(mock)

        async def run():
            try:
                await client.cancel_reservation(order_detail_id=1)
            finally:
                await client.aclose()

        with pytest.raises(AuthError):
            asyncio.run(run())


def test_cli_cancel_without_confirm_write_sends_nothing(monkeypatch, capsys):
    with MockOpenApi() as mock:
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock)
        )
        code = ayo_openapi.main(
            ["--cancel-reservation", "--order-detail-id", "50586"]
        )

    assert code == 3
    assert mock.paths == []
    out = capsys.readouterr().out
    assert TOKEN not in out
    assert KEY not in out
    assert "--confirm-write" in out


def test_cli_cancel_with_confirm_write_sends_once(monkeypatch, capsys):
    with MockOpenApi() as mock:
        mock.set_json(
            {
                "error": False,
                "data": {
                    "booking_id": "MN/1330/261125/0000001",
                    "status": "CANCELLED",
                },
            }
        )
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock)
        )
        code = ayo_openapi.main(
            [
                "--cancel-reservation",
                "--order-detail-id",
                "50586",
                "--confirm-write",
            ]
        )

    assert code == 0
    assert mock.methods == ["POST"]
    out = capsys.readouterr().out
    assert "CANCEL OK" in out
    assert "MN/1330/261125/0000001" in out
    assert TOKEN not in out
    assert KEY not in out
    assert mock.bodies[0]["signature"] not in out


def test_cli_cancel_write_disabled_blocks_even_with_confirm(monkeypatch, capsys):
    with MockOpenApi() as mock:
        monkeypatch.setattr(
            ayo_openapi,
            "load_config",
            lambda **kwargs: _fake_cfg(mock, write_enabled=False),
        )
        code = ayo_openapi.main(
            [
                "--cancel-reservation",
                "--order-detail-id",
                "50586",
                "--confirm-write",
            ]
        )

    assert code == 3
    assert mock.paths == []
    out = capsys.readouterr().out
    assert "AYO_WRITE_ENABLED" in out
    assert TOKEN not in out


def test_cli_cancel_production_requires_both_confirmations(monkeypatch, capsys):
    with MockOpenApi() as mock:
        monkeypatch.setattr(
            ayo_openapi, "load_config", lambda **kwargs: _fake_cfg(mock, env="production")
        )
        code = ayo_openapi.main(
            [
                "--cancel-reservation",
                "--order-detail-id",
                "50586",
                "--confirm-write",
            ]
        )

    assert code == 3
    assert mock.paths == []
    assert "--confirm-production" in capsys.readouterr().out

