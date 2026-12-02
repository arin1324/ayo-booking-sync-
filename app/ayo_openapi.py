"""Klien AYO Open API (docs/AYO_API_DOC.md).

Endpoint baca:

- ``GET {base}/list-fields``                -> daftar lapangan aktif
- ``GET {base}/list-bookings/{venue_code}`` -> daftar booking venue

Endpoint tulis (hanya dipakai lewat CLI dengan pengaman ``--confirm-write``):

- ``POST {base}/create-reservation``
- ``POST {base}/cancel-reservation``

Signature body bersarang sudah divalidasi di sandbox lewat satu request
``create-reservation`` dengan data dummy; ``cancel-reservation`` juga sudah
divalidasi di sandbox pada booking dummy yang sama.

Aturan rahasia (AGENTS §4.1): body permintaan memuat ``token`` dan
``signature``. URL, body, token, dan signature **tidak boleh** dicetak atau
di-log. Logger httpx/httpcore/urllib3 dipaksa WARNING+ karena pada level INFO
mereka mencetak URL.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from typing import Any, Mapping

import httpx

from .ayo_client import (
    AuthError,
    AyoError,
    FetchError,
    body_status_code,
    message_mentions_auth,
    raise_for_body,
)
from .ayo_signature import sign, signing_string
from .config import ConfigError, load_config, mode_banner

for _noisy in ("httpx", "httpcore", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

logger = logging.getLogger("ayo.openapi")

LIST_FIELDS_PATH = "list-fields"
LIST_BOOKINGS_PATH = "list-bookings"
CREATE_RESERVATION_PATH = "create-reservation"
CANCEL_RESERVATION_PATH = "cancel-reservation"

# Key yang wajib diredaksi saat body/respons ditampilkan ke manusia.
REDACT_KEYS = frozenset({"token", "signature"})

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
    """Klien tipis Open API untuk endpoint baca dan create-reservation."""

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

    async def create_reservation(
        self,
        *,
        field_id: int,
        date: str,
        start_time: str,
        end_time: str,
        total_price: int,
        user: Mapping[str, str],
    ) -> tuple[int, dict[str, Any]]:
        """Kirim ``POST /create-reservation``; kembalikan ``(status, body)``.

        Body dikembalikan apa adanya (termasuk ``error: true``) agar pemanggil
        dapat menampilkan pesan API. Status 401/403 tetap diangkat sebagai
        ``AuthError``. Tidak ada URL/body/token yang dicetak di sini.
        """
        payload: dict[str, Any] = {
            "field_id": field_id,
            "date": date,
            "start_time": start_time,
            "end_time": end_time,
            "total_price": total_price,
            "user": dict(user),
        }
        return await self._post_json(
            f"{self._base_url}/{CREATE_RESERVATION_PATH}", payload
        )

    async def cancel_reservation(
        self, *, order_detail_id: int
    ) -> tuple[int, dict[str, Any]]:
        """Kirim ``POST /cancel-reservation``; kembalikan ``(status, body)``.

        Hanya berlaku untuk booking dengan ``booking_source=reservation``.
        Body respons dikembalikan apa adanya; 401/403 diangkat sebagai
        ``AuthError``.
        """
        payload: dict[str, Any] = {"order_detail_id": order_detail_id}
        return await self._post_json(
            f"{self._base_url}/{CANCEL_RESERVATION_PATH}", payload
        )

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

    async def _post_json(
        self, url: str, payload: Mapping[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        body = self._body(payload)
        try:
            response = await self._client.post(
                url,
                json=body,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise FetchError(type(exc).__name__) from None
        return self._parse_write(response)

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

        raise_for_body(body)

        data = body.get("data")
        if not isinstance(data, list):
            raise FetchError("data_not_array")
        return data

    @staticmethod
    def _parse_write(response: httpx.Response) -> tuple[int, dict[str, Any]]:
        """Parse respons endpoint tulis; pesan error API dikembalikan apa adanya."""
        status = response.status_code
        try:
            body = response.json()
        except ValueError:
            if status in (401, 403):
                raise AuthError(f"http_{status}") from None
            raise FetchError("invalid_json") from None

        if status in (401, 403):
            if not isinstance(body, dict):
                raise AuthError(f"http_{status}")
            message = str(body.get("message") or "").strip()
            # AYO memakai 403 juga untuk kesalahan validasi (mis. format jam).
            # Hanya perlakukan sebagai AuthError bila status 401, pesannya
            # menyebut kredensial/token, atau body bukan penolakan eksplisit.
            if (
                status == 401
                or message_mentions_auth(message)
                or body.get("error") is not True
            ):
                if message:
                    raise AuthError(f"http_{status}: {message[:200]}")
                raise AuthError(f"http_{status}")
            return status, body

        if not isinstance(body, dict):
            raise FetchError("invalid_body")
        # Untuk endpoint tulis, pesan error non-auth dikembalikan apa adanya
        # agar bisa ditampilkan pemanggil. Hanya status kredensial yang diangkat.
        body_status = body_status_code(body)
        if body_status in (401, 403):
            raise AuthError(f"body_{body_status}")
        return status, body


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


def _redact(value: Any, secrets: list[str]) -> Any:
    """Samarkan token/signature pada struktur JSON untuk ditampilkan."""
    if isinstance(value, dict):
        return {
            key: ("<redacted>" if key in REDACT_KEYS else _redact(child, secrets))
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_redact(item, secrets) for item in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, "<redacted>")
        return value
    return value


def _hhmmss(value: str) -> str:
    """AYO menuntut ``H:i:s``; tambahkan ``:00`` bila detik belum ada."""
    return value if value.count(":") >= 2 else f"{value}:00"


async def _create(cfg: Any, args: argparse.Namespace) -> int:
    """Tampilkan body (teredaksi) lalu kirim create-reservation bila dikonfirmasi."""
    payload: dict[str, Any] = {
        "field_id": args.field_id,
        "date": args.date,
        "start_time": _hhmmss(args.start_time),
        "end_time": _hhmmss(args.end_time),
        "total_price": args.total_price,
        "user": {
            "name": args.user_name,
            "email": args.user_email,
            "phone": args.user_phone,
        },
    }
    signature = sign(payload, cfg.private_key)
    body = {**payload, "signature": signature}

    print("BODY (redacted):")
    print(
        json.dumps(
            _redact(body, [cfg.api_token, signature]),
            indent=2,
            ensure_ascii=False,
        )
    )
    print("SIGNING STRING (redacted):")
    print(signing_string(payload).replace(cfg.api_token, "<AYO_API_TOKEN>"))

    if not cfg.write_enabled:
        print(
            "ERROR: endpoint tulis dimatikan (AYO_WRITE_ENABLED=false). "
            "Set AYO_WRITE_ENABLED=true untuk mengizinkan create-reservation."
        )
        return 3
    if not args.confirm_write:
        print(
            "ERROR: body belum dikirim. Tambahkan --confirm-write untuk "
            "benar-benar mengirim create-reservation."
        )
        return 3

    client = OpenApiClient(
        base_url=cfg.openapi_base_url,
        venue_code=cfg.venue_code,
        api_token=cfg.api_token,
        private_key=cfg.private_key,
        timeout=cfg.http_timeout,
    )
    try:
        status, response = await client.create_reservation(
            field_id=payload["field_id"],
            date=payload["date"],
            start_time=payload["start_time"],
            end_time=payload["end_time"],
            total_price=payload["total_price"],
            user=payload["user"],
        )
    finally:
        await client.aclose()

    print("HTTP STATUS:", status)
    print("RESPONSE (redacted):")
    print(
        json.dumps(
            _redact(response, [cfg.api_token, signature]),
            indent=2,
            ensure_ascii=False,
        )
    )
    if response.get("error") is False:
        data = response.get("data")
        if isinstance(data, dict):
            print("BOOKING_ID:", data.get("booking_id"))
        return 0
    return 1


async def _cancel(cfg: Any, args: argparse.Namespace) -> int:
    """Tampilkan body (teredaksi) lalu kirim cancel-reservation bila dikonfirmasi."""
    payload: dict[str, Any] = {
        "token": cfg.api_token,
        "order_detail_id": args.order_detail_id,
    }
    signature = sign(payload, cfg.private_key)
    body = {**payload, "signature": signature}

    print("BODY (redacted):")
    print(
        json.dumps(
            _redact(body, [cfg.api_token, signature]),
            indent=2,
            ensure_ascii=False,
        )
    )
    print("SIGNING STRING (redacted):")
    print(signing_string(payload).replace(cfg.api_token, "<AYO_API_TOKEN>"))

    if not cfg.write_enabled:
        print(
            "ERROR: endpoint tulis dimatikan (AYO_WRITE_ENABLED=false). "
            "Set AYO_WRITE_ENABLED=true untuk mengizinkan cancel-reservation."
        )
        return 3
    if not args.confirm_write:
        print(
            "ERROR: body belum dikirim. Tambahkan --confirm-write untuk "
            "benar-benar mengirim cancel-reservation."
        )
        return 3

    client = OpenApiClient(
        base_url=cfg.openapi_base_url,
        venue_code=cfg.venue_code,
        api_token=cfg.api_token,
        private_key=cfg.private_key,
        timeout=cfg.http_timeout,
    )
    try:
        status, response = await client.cancel_reservation(
            order_detail_id=payload["order_detail_id"]
        )
    finally:
        await client.aclose()

    print("HTTP STATUS:", status)
    print("RESPONSE (redacted):")
    print(
        json.dumps(
            _redact(response, [cfg.api_token, signature]),
            indent=2,
            ensure_ascii=False,
        )
    )
    if response.get("error") is False:
        data = response.get("data")
        if isinstance(data, dict):
            print("CANCEL OK booking_id=", data.get("booking_id"))
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="app.ayo_openapi",
        description=(
            "Probe AYO Open API: baca + create/cancel-reservation "
            "(sandbox/production)"
        ),
    )
    parser.add_argument("--list-fields", action="store_true", help="ambil daftar lapangan")
    parser.add_argument(
        "--list-bookings", action="store_true", help="ambil daftar booking"
    )
    for name in BOOKING_FILTERS:
        parser.add_argument(f"--{name.replace('_', '-')}", dest=name, default=None)
    parser.add_argument(
        "--create-reservation",
        action="store_true",
        help="siapkan (dan dengan --confirm-write kirim) create-reservation",
    )
    parser.add_argument(
        "--cancel-reservation",
        action="store_true",
        help="siapkan (dan dengan --confirm-write kirim) cancel-reservation",
    )
    parser.add_argument("--field-id", type=int, help="field_id untuk create-reservation")
    parser.add_argument(
        "--order-detail-id",
        type=int,
        help="order_detail_id booking reservation untuk cancel-reservation",
    )
    parser.add_argument("--total-price", type=int, help="total_price")
    parser.add_argument("--user-name", help="nama pemesan (dummy saat uji)")
    parser.add_argument("--user-email", help="email pemesan (dummy saat uji)")
    parser.add_argument("--user-phone", help="telepon pemesan (dummy saat uji)")
    parser.add_argument(
        "--confirm-write",
        action="store_true",
        help="wajib untuk benar-benar mengirim endpoint tulis",
    )
    parser.add_argument(
        "--confirm-production",
        action="store_true",
        help="wajib bila AYO_ENV=production",
    )
    args = parser.parse_args(argv)

    if not (
        args.list_fields
        or args.list_bookings
        or args.create_reservation
        or args.cancel_reservation
    ):
        parser.error(
            "pilih minimal satu: --list-fields, --list-bookings, "
            "--create-reservation, atau --cancel-reservation"
        )
    writes = [args.create_reservation, args.cancel_reservation]
    if sum(writes) > 1 or (any(writes) and (args.list_fields or args.list_bookings)):
        parser.error("opsi tulis tidak dapat digabung dengan opsi lain")
    if args.create_reservation:
        required = [
            name
            for name, value in (
                ("--field-id", args.field_id),
                ("--date", args.date),
                ("--start-time", args.start_time),
                ("--end-time", args.end_time),
                ("--total-price", args.total_price),
                ("--user-name", args.user_name),
                ("--user-email", args.user_email),
                ("--user-phone", args.user_phone),
            )
            if value is None or value == ""
        ]
        if required:
            parser.error(
                "--create-reservation membutuhkan: " + ", ".join(required)
            )
    if args.cancel_reservation and args.order_detail_id is None:
        parser.error("--cancel-reservation membutuhkan: --order-detail-id")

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
        if args.create_reservation:
            return asyncio.run(_create(cfg, args))
        if args.cancel_reservation:
            return asyncio.run(_cancel(cfg, args))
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
