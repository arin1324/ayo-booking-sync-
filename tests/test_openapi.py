"""Klien read-only AYO Open API terhadap server tiruan (bukan AYO asli)."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app import ayo_openapi, ayo_signature
from app.ayo_client import AuthError, FetchError

TOKEN = "TESTTOKEN123"
KEY = "TESTKEY456"
VENUE = "ABCDEFGHIJ"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 (nama wajib)
        mock: "MockOpenApi" = self.server.mock  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        mock.paths.append(self.path)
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

    def log_message(self, *args: Any) -> None:
        """Matikan log bawaan agar tidak bocor URL/body."""


class MockOpenApi:
    def __init__(self) -> None:
        self.paths: list[str] = []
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
