"""Klien read-only AYO Open API (docs/AYO_API_DOC.md).

Cakupan saat ini sengaja hanya endpoint baca yang berisiko rendah:

- ``GET {base}/list-fields``                -> daftar lapangan aktif
- ``GET {base}/list-bookings/{venue_code}`` -> daftar booking venue

``create-reservation`` dan ``cancel-reservation`` **belum** diimplementasikan
di modul ini. Signature body bersarang sudah divalidasi di sandbox lewat skrip
sekali pakai (satu request ``create-reservation`` dengan data dummy); endpoint
penulis production belum dipakai.

Aturan rahasia (AGENTS §4.1): body permintaan memuat ``token`` dan
``signature``. URL, body, token, dan signature **tidak boleh** dicetak atau
di-log. Logger httpx/httpcore/urllib3 dipaksa WARNING+ karena pada level INFO
mereka mencetak URL.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from typing import Any, Mapping

import httpx

from .ayo_client import AuthError, AyoError, FetchError
from .ayo_signature import sign
from .config import ConfigError, load_config, mode_banner

for _noisy in ("httpx", "httpcore", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

logger = logging.getLogger("ayo.openapi")

LIST_FIELDS_PATH = "list-fields"
LIST_BOOKINGS_PATH = "list-bookings"

# Filter list-bookings yang didukung kontrak (docs/AYO_API_DOC.md). Semua
# opsional. Nilai ``None`` tidak dikirim.
BOOKING_FILTERS = (
    "booking_id",
    "field_name",
    "date",
    "start_time",
    "end_time",
    "booking_source",
    "status",
    "start_date",
    "end_date",
)


class OpenApiClient:
    """Klien tipis Open API untuk endpoint baca."""

    def __init__(
        self,
        *,
        base_url: str,
        venue_code: str,
        api_token: str,
        private_key: str,
        timeout: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._venue_code = venue_code
        self._api_token = api_token
        self._private_key = private_key
        self._client = client or httpx.AsyncClient(
            timeout=timeout, follow_redirects=False
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # --- endpoint publik -------------------------------------------------
    async def list_fields(self) -> list[dict[str, Any]]:
        return await self._get(f"{self._base_url}/{LIST_FIELDS_PATH}", {})

    async def list_bookings(self, **filters: Any) -> list[dict[str, Any]]:
        unknown = set(filters) - set(BOOKING_FILTERS)
        if unknown:
            raise ValueError(f"filter tidak dikenal: {', '.join(sorted(unknown))}")
        url = f"{self._base_url}/{LIST_BOOKINGS_PATH}/{self._venue_code}"
        return await self._get(url, filters)

    # --- internal --------------------------------------------------------
    def _body(self, filters: Mapping[str, Any]) -> dict[str, Any]:
        if not self._api_token or not self._private_key:
            raise FetchError("credentials_empty")
        payload: dict[str, Any] = {"token": self._api_token}
        for key, value in filters.items():
            if value is not None:
                payload[key] = value
        payload["signature"] = sign(payload, self._private_key)
        return payload

    async def _get(self, url: str, filters: Mapping[str, Any]) -> list[dict[str, Any]]:
        body = self._body(filters)
        try:
            response = await self._client.request(
                "GET",
                url,
                json=body,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise FetchError(type(exc).__name__) from None
        return self._parse(response)

    @staticmethod
    def _parse(response: httpx.Response) -> list[dict[str, Any]]:
        status = response.status_code
        if status in (401, 403):
            raise AuthError(f"http_{status}")

        try:
            body = response.json()
        except ValueError:
            raise FetchError("invalid_json") from None

        if status != 200:
            raise FetchError(f"http_{status}")
        if not isinstance(body, dict):
            raise FetchError("invalid_body")

        if body.get("error") is True:
            message = str(body.get("message") or "").lower()
            if "signature" in message or "unauth" in message or "token" in message:
                raise AuthError("signature_rejected")
            raise FetchError("error_true")

        data = body.get("data")
        if not isinstance(data, list):
            raise FetchError("data_not_array")
        return data


# --------------------------------------------------------------------------
# Mode CLI untuk validasi signature/koneksi (mulai dari sandbox)
# --------------------------------------------------------------------------


async def _probe(cfg: Any, args: argparse.Namespace) -> int:
    client = OpenApiClient(
        base_url=cfg.openapi_base_url,
        venue_code=cfg.venue_code,
        api_token=cfg.api_token,
        private_key=cfg.private_key,
        timeout=cfg.http_timeout,
    )
    try:
        if args.list_fields:
            fields = await client.list_fields()
            print(f"OK list-fields count={len(fields)}")
            for field in fields[:5]:
                # Nama lapangan bukan data pribadi.
                print(
                    f"  id={field.get('id')} name={field.get('name')} "
                    f"sport={field.get('sport_name')} active={field.get('is_active')}"
                )
        if args.list_bookings:
            filters = {name: getattr(args, name) for name in BOOKING_FILTERS}
            bookings = await client.list_bookings(**filters)
            print(f"OK list-bookings count={len(bookings)}")
            for booking in bookings[:5]:
                # JANGAN cetak booker_name/booker_phone/booker_email (data pribadi).
                print(
                    f"  booking_id={booking.get('booking_id')} "
                    f"date={booking.get('date')} "
                    f"time={booking.get('start_time')}-{booking.get('end_time')} "
                    f"field={booking.get('field_name')} "
                    f"status={booking.get('status')}"
                )
    finally:
        await client.aclose()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="app.ayo_openapi",
        description="Probe baca AYO Open API (sandbox/production)",
    )
    parser.add_argument("--list-fields", action="store_true", help="ambil daftar lapangan")
    parser.add_argument(
        "--list-bookings", action="store_true", help="ambil daftar booking"
    )
    for name in BOOKING_FILTERS:
        parser.add_argument(f"--{name.replace('_', '-')}", dest=name, default=None)
    parser.add_argument(
        "--confirm-production",
        action="store_true",
        help="wajib bila AYO_ENV=production",
    )
    args = parser.parse_args(argv)

    if not (args.list_fields or args.list_bookings):
        parser.error("pilih minimal satu: --list-fields atau --list-bookings")

    try:
        cfg = load_config(require_api_key=False, load_env_files=True)
    except ConfigError as exc:
        print(f"ERROR config {exc}")
        return 1

    print(mode_banner(cfg))

    missing = [
        name
        for name, value in (
            ("AYO_API_TOKEN", cfg.api_token),
            ("AYO_PRIVATE_KEY", cfg.private_key),
        )
        if not value
    ]
    if args.list_bookings and not cfg.venue_code:
        missing.append("AYO_VENUE_CODE")
    if missing:
        print(f"ERROR kredensial belum diisi: {', '.join(missing)}")
        return 1

    if cfg.env == "production" and not args.confirm_production:
        print(
            "ERROR mode production: tambahkan --confirm-production untuk "
            "menjalankan operasi terhadap data production."
        )
        return 3

    try:
        return asyncio.run(_probe(cfg, args))
    except AuthError as exc:
        print(
            f"ERROR openapi AuthError: {exc} "
            "(signature/token ditolak; periksa kredensial)"
        )
        return 2
    except AyoError as exc:
        # Pesan exception hanya berisi kode aman (mis. http_422, invalid_body),
        # tidak pernah URL/body/token.
        print(f"ERROR openapi {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
