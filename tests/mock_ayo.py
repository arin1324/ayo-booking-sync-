"""AYO tiruan untuk pengujian (SPECS §11).

Server HTTP lokal berbasis stdlib yang responsnya dapat diubah per test dan
menghitung jumlah request yang diterima. Tidak ada koneksi ke AYO asli.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

Responder = Callable[[str], "tuple[int, bytes, str]"]

# Respons bawaan endpoint tulis Open API (dipakai bila tidak ada ``responder``).
DEFAULT_CREATE_RESERVATION: dict[str, Any] = {
    "error": False,
    "message": "Success",
    "status_code": 200,
    "data": {
        "order_detail_id": 50586,
        "booking_id": "MN/1330/261201/0000001",
        "status": "SUCCESS",
    },
}
DEFAULT_CANCEL_RESERVATION: dict[str, Any] = {
    "error": False,
    "message": "Success",
    "status_code": 200,
    "data": {
        "order_detail_id": 50586,
        "booking_id": "MN/1330/261201/0000001",
        "status": "CANCELLED",
    },
}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _respond(self, body: bytes) -> None:
        mock: "MockAyo" = self.server.mock  # type: ignore[attr-defined]
        if mock.responder is not None:
            status, body_out, content_type = mock.responder(self.path)
        else:
            status, body_out, content_type = mock.status, mock.body, mock.content_type
        self._send(status, body_out, content_type)

    def do_GET(self) -> None:  # noqa: N802 (nama wajib dari BaseHTTPRequestHandler)
        mock: "MockAyo" = self.server.mock  # type: ignore[attr-defined]
        mock.requests.append(self.path)
        self._respond(b"")

    def do_POST(self) -> None:  # noqa: N802 (nama wajib dari BaseHTTPRequestHandler)
        mock: "MockAyo" = self.server.mock  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else b""
        mock.requests.append(self.path)
        mock.last_body = payload
        mock.last_headers = {k.lower(): v for k, v in self.headers.items()}
        if mock.responder is not None:
            status, body_out, content_type = mock.responder(self.path)
        else:
            status, body_out, content_type = mock.default_post(self.path)
        self._send(status, body_out, content_type)

    def log_message(self, *args: Any) -> None:
        """Matikan log bawaan agar tidak berisik dan tidak bocor URL."""


class MockAyo:
    """Server AYO tiruan dengan respons yang dapat diganti kapan saja."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.status: int = 200
        self.content_type: str = "application/json"
        self.body: bytes = b"{}"
        self.responder: Responder | None = None
        self.last_body: bytes = b""
        self.last_headers: dict[str, str] = {}
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def set_responder(self, responder: Responder) -> None:
        """Respons dinamis per request: fn(path) -> (status, body, content_type)."""
        self.responder = responder

    def set_json(self, payload: Any, status: int = 200) -> None:
        self.status = status
        self.content_type = "application/json"
        self.body = json.dumps(payload).encode("utf-8")

    def set_raw(
        self, payload: str | bytes, status: int = 200, content_type: str = "text/plain"
    ) -> None:
        self.status = status
        self.content_type = content_type
        self.body = payload.encode("utf-8") if isinstance(payload, str) else payload

    def default_post(self, path: str) -> tuple[int, bytes, str]:
        """Respons POST bawaan: layani endpoint tulis Open API bila path cocok.

        Selain itu jatuh kembali ke ``status``/``body`` statis seperti semula.
        """
        if "create-reservation" in path:
            return (
                200,
                json.dumps(DEFAULT_CREATE_RESERVATION).encode("utf-8"),
                "application/json",
            )
        if "cancel-reservation" in path:
            return (
                200,
                json.dumps(DEFAULT_CANCEL_RESERVATION).encode("utf-8"),
                "application/json",
            )
        return self.status, self.body, self.content_type

    @property
    def port(self) -> int:
        assert self._httpd is not None, "mock belum dijalankan"
        return self._httpd.server_address[1]

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/v2/venue_booking/path"

    @property
    def root_url(self) -> str:
        """Akar host mock (untuk klien AVM yang menambahkan path sendiri)."""
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "MockAyo":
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

    def __enter__(self) -> "MockAyo":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()
