"""Klien daftar pelanggan internal AYO (SPECS §3.6, milestone M6).

Endpoint ini **production, tanpa sandbox** dan memuat DATA PRIBADI pelanggan.
Aturan rahasia §3.1 berlaku sama: URL (memuat ``token`` dan ``signature``),
token, signature, telepon, dan email **tidak boleh** pernah dicetak atau
di-log. Hanya metode GET yang boleh dipakai.

``signature`` mengikuti pola Open API resmi (lihat :mod:`app.customer_signature`
dan :mod:`app.ayo_signature`): query string ter-urlencode, ``HMAC_SHA512`` hex,
dihitung ulang tiap halaman karena ``start_from``/``limit`` ikut ditandatangani
(dikonfirmasi pemilik 2026-11-28). Penanda tangan **bawaan** tetap
:func:`sign_unsupported` yang menolak, sebagai pengaman agar klien tanpa
penanda tangan resmi tidak pernah mengirim request.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Mapping

import httpx

from .ayo_client import AuthError, FetchError

# URL memuat token/signature; logger httpx/httpcore mencetak URL pada INFO.
for _noisy in ("httpx", "httpcore", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

CUSTOMER_LISTS_PATH = "customer-lists"

# Batas pengaman paginasi (SPECS §5.7 langkah 1).
MAX_PAGES = 500


def sign_unsupported(params: Mapping[str, str]) -> str:
    """Penanda tangan cadangan yang **selalu menolak**.

    Dipakai bila tidak ada penanda tangan resmi yang dipasang; memastikan
    request tidak pernah dikirim ke AYO tanpa signature. Implementasi sebenarnya
    ada di :func:`app.customer_signature.sign_customer`.
    """
    raise FetchError("signature_not_configured")


class CustomerClient:
    """Klien tipis daftar pelanggan. Satu request = satu halaman."""

    def __init__(
        self,
        *,
        base_url: str,
        venue_id: int,
        owner_user_id: int,
        page_size: int,
        timeout: float,
        token_provider: Callable[[], str],
        signer: Callable[[Mapping[str, str]], str] = sign_unsupported,
        client: httpx.AsyncClient | None = None,
        page_delay: float = 1.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._venue_id = venue_id
        self._owner_user_id = owner_user_id
        self._page_size = page_size
        self._token_provider = token_provider
        self._signer = signer
        self._client = client or httpx.AsyncClient(
            timeout=timeout, follow_redirects=False
        )
        self._page_delay = page_delay

    async def aclose(self) -> None:
        await self._client.aclose()

    def _url(self) -> str:
        return f"{self._base_url}/venue/{self._venue_id}/{CUSTOMER_LISTS_PATH}"

    def _unsigned_params(self, start_from: int, token: str) -> dict[str, str]:
        return {
            "token": token,
            "user_id": str(self._owner_user_id),
            "venue_id": str(self._venue_id),
            "start_from": str(start_from),
            "limit": str(self._page_size),
            "with_trashed": "true",
            "sort_by": "latest_desc",
        }

    async def fetch_page(self, start_from: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Ambil satu halaman; kembalikan ``(rows, total)``."""
        token = self._token_provider()
        if not token:
            # Token belum diisi pemilik: jangan pernah mengirim request kosong.
            raise FetchError("token_empty")
        unsigned = self._unsigned_params(start_from, token)
        signature = self._signer(unsigned)  # menolak bila belum dikonfigurasi
        params = {**unsigned, "signature": signature}
        try:
            response = await self._client.get(
                self._url(),
                params=params,
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise FetchError(type(exc).__name__) from None
        return self._parse(response)

    async def fetch_all(self) -> tuple[list[dict[str, Any]], int]:
        """Ambil seluruh halaman (sinkronisasi penuh), dengan deduplikasi.

        ``start_from`` berikutnya maju sesuai jumlah baris yang **benar-benar
        diterima** (bukan ``limit``) agar tidak ada baris terlewat bila AYO
        memotong ``limit``. Berhenti saat halaman kosong, jumlah ID unik ≥
        ``total``, atau batas :data:`MAX_PAGES` tercapai.
        """
        by_id: dict[int, dict[str, Any]] = {}
        total = 0
        start = 0
        for _ in range(MAX_PAGES):
            page, page_total = await self.fetch_page(start)
            total = page_total
            if not page:
                break
            for item in page:
                by_id[int(item["id"])] = item
            start += len(page)
            if len(by_id) >= total:
                break
            await asyncio.sleep(self._page_delay)
        return list(by_id.values()), (total or len(by_id))

    @staticmethod
    def _parse(response: httpx.Response) -> tuple[list[dict[str, Any]], int]:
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

        body_status = body.get("status_code")
        if body_status in (401, 403):
            raise AuthError(f"body_{body_status}")

        is_error = bool(body.get("error"))
        message = str(body.get("message") or "").lower()
        if is_error and ("unauth" in message or "token" in message):
            raise AuthError("token_rejected")
        if is_error:
            raise FetchError("error_true")
        if body_status is not None and body_status != 200:
            raise FetchError(f"body_status_{body_status}")

        data = body.get("data")
        if not isinstance(data, list):
            raise FetchError("data_not_array")
        total = body.get("total")
        if not isinstance(total, int) or isinstance(total, bool):
            raise FetchError("total_not_int")
        for item in data:
            if not isinstance(item, dict) or "id" not in item:
                raise FetchError("row_invalid")
        return data, total
