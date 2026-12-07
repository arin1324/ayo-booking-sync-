"""Klien AYO payment link (endpoint internal ``venue-owner``, M9).

Rujukan: ``docs/ayo-venue-owner-payment-link-api.md``. Host dan token sama
dengan AVM internal (``AYO_AVM_BASE_URL`` / ``AYO_AVM_TOKEN_FILE``);
``signature`` dikirim kosong.

Yang boleh dipanggil hanya lima endpoint di bawah. Multiple payment link
**belum** termasuk cakupan (PRD OD-13).

Aturan rahasia (AGENTS §4.1/§4.2c): URL dan body permintaan memuat
``mobile_token``; respons dapat memuat ``random_token``, URL pembayaran, dan
nomor telepon pelanggan. Tidak satu pun boleh dicetak atau di-log. Logger
httpx/httpcore/urllib3 dipaksa WARNING+ karena pada level INFO mereka
mencetak URL.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Mapping

import httpx

from .ayo_avm import AvmError, parse_avm_response

for _noisy in ("httpx", "httpcore", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

logger = logging.getLogger("ayo.payment")

PAYMENT_LINKS_PATH = "/api/v2/venue-owner/payment-links"
RECOMMENDED_PRICE_PATH = (
    "/api/v2/venue-owner/reservation-payment/get-recommended-price"
)
EXPIRY_TIME_PATH = "/api/v2/venue-owner/payment-expiry-time"
CHECK_TNC_PATH = "/api/v2/venue-owner/venue-payment-link/check-tnc"
SINGLE_LINK_PATH = "/api/v2/venue-owner/reservation-payment/single-payment-link"
MULTIPLE_LINK_PATH = (
    "/api/v2/venue-owner/reservation-payment/multiple-payment-link"
)
# Detail reservasi (baca) untuk mengambil `order_or_reservation_id`.
CALENDAR_DETAIL_PATH = "/api/v2/venue_booking/path"

# String persis dari dokumen AYO untuk endpoint single; jangan dinormalisasi
# (multiple memakai kapitalisasi berbeda).
SINGLE_LINK_TYPE = "Hanya jadwal ini"
MULTIPLE_LINK_TYPE = "Hanya Jadwal Ini"


class PaymentLinkClient:
    """Klien tipis endpoint payment link internal AYO.

    Satu instance cukup untuk beberapa panggilan. Pemanggil menutup klien via
    :meth:`close`.
    """

    def __init__(
        self,
        *,
        base_url: str,
        token_provider: Callable[[], str],
        venue_id: int,
        timeout: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token_provider = token_provider
        self._venue_id = venue_id
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout, follow_redirects=False
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "PaymentLinkClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _token(self) -> str:
        token = self._token_provider()
        if not token:
            raise AvmError("token_empty")
        return token

    def _get(
        self, path: str, params: Mapping[str, Any], *, with_venue: bool = True
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"mobile_token": self._token()}
        if with_venue:
            query["venue_id"] = self._venue_id
        query.update(params)
        try:
            response = self._client.get(
                f"{self._base_url}{path}",
                params=query,
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise AvmError(type(exc).__name__) from None
        return parse_avm_response(response)

    def list_links(
        self,
        *,
        start_date: str,
        end_date: str,
        status: str = "all",
        start_from: int = 0,
        limit: int = 10,
        is_recurring_schedule: int = 0,
    ) -> list[dict[str, Any]]:
        """Daftar payment link venue pada rentang tanggal (read-only)."""

        body = self._get(
            PAYMENT_LINKS_PATH,
            {
                "start_from": start_from,
                "limit": limit,
                "status": status,
                "is_recurring_schedule": is_recurring_schedule,
                "start_date": start_date,
                "end_date": end_date,
            },
        )
        data = body.get("data")
        if not isinstance(data, list):
            raise AvmError("data_not_array")
        return [item for item in data if isinstance(item, dict)]

    def recommended_price(
        self, reservation_time_id: int, *, is_recurring_schedule: int = 0
    ) -> dict[str, Any]:
        """Harga rekomendasi satu slot; dipakai sebagai nominal default."""

        body = self._get(
            RECOMMENDED_PRICE_PATH,
            {
                "reservation_time_id": reservation_time_id,
                "is_recurring_schedule": is_recurring_schedule,
            },
        )
        data = body.get("data")
        if not isinstance(data, dict):
            raise AvmError("data_not_object")
        return data

    def expiry_options(self) -> list[dict[str, Any]]:
        """Opsi ``expired_in`` dalam jam (urutkan sendiri bila ditampilkan)."""

        body = self._get(EXPIRY_TIME_PATH, {}, with_venue=False)
        data = body.get("data")
        if not isinstance(data, list):
            raise AvmError("data_not_array")
        return [item for item in data if isinstance(item, dict)]

    def check_tnc(self) -> int:
        """Status TnC payment link venue: ``1`` disetujui, ``0`` belum."""

        body = self._get(CHECK_TNC_PATH, {})
        data = body.get("data")
        if isinstance(data, bool):
            return 1 if data else 0
        if not isinstance(data, int):
            raise AvmError("data_not_integer")
        return data

    def create_single(
        self,
        *,
        reservation_time_id: int,
        amount: int,
        expired_in: int,
        is_dp: int = 0,
        note: str = "",
    ) -> dict[str, Any]:
        """Buat satu payment link untuk satu slot reservasi.

        Body JSON memuat ``mobile_token`` (wajib menurut dokumen AYO). Respons
        sukses hanya memuat ``venue_id``, ``payment_link_id``, dan
        ``expired_date``; URL/random_token harus dibaca lewat daftar link.
        """

        payload = {
            "mobile_token": self._token(),
            "venue_id": self._venue_id,
            "reservation_time_id": reservation_time_id,
            "amount": amount,
            "expired_in": expired_in,
            "is_dp": 1 if is_dp else 0,
            "note": note,
            "payment_link_type": SINGLE_LINK_TYPE,
        }
        try:
            response = self._client.post(
                f"{self._base_url}{SINGLE_LINK_PATH}?signature=",
                json=payload,
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise AvmError(type(exc).__name__) from None
        body = parse_avm_response(response)
        data = body.get("data")
        if not isinstance(data, dict):
            raise AvmError("data_not_object")
        return {"body": body, "data": data}

    def reservation_reference(self, reservation_time_id: int) -> dict[str, Any]:
        """Ambil referensi aman dari detail reservasi (tanpa data pribadi).

        Mengembalikan ``order_or_reservation_id`` (nilai ``reservation_id`` untuk
        multiple link), ``field_id``, dan ``payment_link_id`` yang tercatat di
        AYO. Nama/telepon/email pelanggan **tidak** diambil.
        """

        body = self._get(
            CALENDAR_DETAIL_PATH,
            {
                "url_path": (
                    f"venue/{self._venue_id}/reservations-calendar/"
                    f"{reservation_time_id}"
                ),
                "type": "reservation",
            },
            with_venue=False,
        )
        data = body.get("data")
        if not isinstance(data, dict):
            raise AvmError("data_not_object")
        return {
            "reservation_id": data.get("order_or_reservation_id"),
            "field_id": data.get("field_id"),
            "payment_link_id": data.get("payment_link_id"),
        }

    def create_multiple(
        self,
        *,
        reservations: list[dict[str, Any]],
        expired_in: int,
        is_dp: int = 0,
        payment_link_name: str,
    ) -> dict[str, Any]:
        """Buat satu payment link untuk beberapa slot sekaligus.

        Respons sukses hanya memuat ``payment_link_id`` dan ``expired_date``
        (sama seperti single); URL/random_token harus dibaca lewat daftar link.
        """

        payload = {
            "mobile_token": self._token(),
            "venue_id": self._venue_id,
            "payment_link_name": payment_link_name,
            "expired_in": expired_in,
            "is_dp": 1 if is_dp else 0,
            "reservations": reservations,
        }
        try:
            response = self._client.post(
                f"{self._base_url}{MULTIPLE_LINK_PATH}?signature=",
                json=payload,
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise AvmError(type(exc).__name__) from None
        body = parse_avm_response(response)
        data = body.get("data")
        if not isinstance(data, dict):
            raise AvmError("data_not_object")
        return {"body": body, "data": data}
