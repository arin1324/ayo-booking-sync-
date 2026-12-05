"""Klien AYO AVM internal: kelola lapangan (``venue-owner/venue-field``).

Temuan hasil uji di AVM sandbox (``docs/API_CRM.md`` §14.3, 30 Nov 2026):

- ``POST {host}/api/v2/venue-owner/venue-field?signature=``
- Autentikasi cukup ``mobile_token`` (token sesi AVM) di body form;
  ``signature`` **tidak** dipakai (dikirim kosong).
- **Update**: ``application/x-www-form-urlencoded`` (body memuat ``field_id``).
- **Create**: ``multipart/form-data`` dengan file gambar valid pada part
  ``images[0]`` (tanpa file -> "Wajib Upload Gambar").

Aturan rahasia (AGENTS §4.1): body permintaan memuat ``mobile_token`` sehingga
URL, body, dan token **tidak boleh** dicetak atau di-log. Logger httpx/httpcore/
urllib3 dipaksa WARNING+ karena pada level INFO mereka mencetak URL.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from typing import Any, Callable, Mapping

import httpx

from .ayo_client import AyoError, body_status_code

for _noisy in ("httpx", "httpcore", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

logger = logging.getLogger("ayo.avm")

VENUE_FIELD_PATH = "/api/v2/venue-owner/venue-field"
VENUE_BOOKING_PATH = "/api/v2/venue_booking/path"
VENUE_BOOKING_POST_PATH = "/api/v2/venue_booking/path_post"
FIELD_LIST_PATH = "field-list"
FIELD_DETAIL_PATH = "field"
OPERATION_TIMES_PATH = "operation-times"


class AvmError(AyoError):
    """Kesalahan umum saat memanggil AVM."""


class AvmAuthError(AvmError):
    """``mobile_token`` ditolak atau kedaluwarsa (body status 401/403)."""


class AvmAccessError(AvmError):
    """Token sah tetapi tidak punya hak akses ke venue (body status 201)."""


class AvmPayloadError(AvmError):
    """Payload ditolak server (mis. "Wajib Upload Gambar")."""

    def __init__(self, safe_message: str) -> None:
        # Pesan AYO aman ditampilkan ke manusia (bahasa Indonesia, tanpa rahasia).
        super().__init__("payload_rejected")
        self.safe_message = safe_message


def _form_value(value: Any) -> str:
    """Format nilai form: boolean lowercase, list/dict JSON, sisanya string."""

    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if value is None:
        return ""
    return str(value)


def _add_nested(
    pairs: list[tuple[str, str]], prefix: str, value: Any
) -> None:
    """Flatten dict/list menjadi kunci form berindeks (gaya Laravel).

    Dipakai untuk ``holiday_prices`` yang memuat ``holiday_price_data``,
    ``times``, dan ``time_slots`` bertingkat. ``specific_prices`` tetap
    dikirim sebagai satu string JSON.
    """

    if isinstance(value, dict):
        for key, item in value.items():
            _add_nested(pairs, f"{prefix}[{key}]", item)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _add_nested(pairs, f"{prefix}[{index}]", item)
    else:
        pairs.append((prefix, _form_value(value)))


def build_field_form(
    field: Mapping[str, Any], *, mobile_token: str
) -> list[tuple[str, str]]:
    """Susun pasangan form sesuai urutan aplikasi AVM (lihat §14.3).

    ``sport_ids`` dan ``specific_prices`` dikirim sebagai **string JSON**
    (mis. ``[12]``), bukan ``sport_ids[]=12``. Semua gambar yang ada dikirim
    sebagai ``ordered_network_images[n]`` agar update tidak menghapus foto.
    """

    pairs: list[tuple[str, str]] = []

    def add(name: str, value: Any) -> None:
        pairs.append((name, _form_value(value)))

    if field.get("field_id") is not None:
        add("field_id", field["field_id"])
    add("venue_id", field["venue_id"])
    add("name", field.get("name", ""))
    add("description", field.get("description", ""))
    add("sport_ids", json.dumps(list(field.get("sport_ids") or [])))
    add("field_type", field.get("field_type", ""))
    add("field_mat_type", field.get("field_mat_type", ""))
    add("duration_per_session", field.get("duration_per_session", 0))
    add("base_price", field.get("base_price", 0))
    add("strike_price", field.get("strike_price", 0))
    add("specific_prices", json.dumps(field.get("specific_prices") or []))
    add("is_active", 1 if field.get("is_active", True) else 0)
    add("is_duplicate", field.get("is_duplicate", 0))
    add("is_web", "true" if field.get("is_web", True) else "false")
    if field.get("delete_field"):
        add("delete_field", "true")
    for index, item in enumerate(field.get("holiday_prices") or []):
        _add_nested(pairs, f"holiday_prices[{index}]", item)
    image_ids = field.get("image_ids")
    if not isinstance(image_ids, list):
        image_ids = []
        if field.get("image_id") is not None:
            image_ids.append(field["image_id"])
    for index, image_id in enumerate(image_ids):
        add(f"ordered_network_images[{index}][order]", index + 1)
        add(f"ordered_network_images[{index}][id]", image_id)
    add("mobile_token", mobile_token)
    add("special_notes", field.get("special_notes", ""))
    return pairs


def build_operation_times_form(
    payload: Mapping[str, Any], *, mobile_token: str
) -> list[tuple[str, str]]:
    """Susun form ``operation-times`` (jadwal operasional venue).

    ``operation_times`` dan ``deleted_ids`` diratakan menjadi kunci berindeks,
    mis. ``operation_times[0][day]`` dan ``operation_times[0][hours][0][open]``.
    """

    pairs: list[tuple[str, str]] = []
    payload_type = str(payload.get("type") or "regular")
    _add_nested(pairs, "deleted_ids", list(payload.get("deleted_ids") or []))
    _add_nested(pairs, "operation_times", list(payload.get("operation_times") or []))
    pairs.append(("type", payload_type))
    pairs.append(("mobile_token", mobile_token))
    return pairs


class AvmClient:
    """Klien tipis untuk kelola lapangan di AVM internal.

    Satu instance cukup untuk banyak panggilan (mis. di dalam satu request API).
    Pemanggil bertanggung jawab menutup klien via :meth:`close`.
    """

    def __init__(
        self,
        *,
        base_url: str,
        token_provider: Callable[[], str],
        timeout: float = 15.0,
        user_id: int = 0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token_provider = token_provider
        self._user_id = user_id
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout, follow_redirects=False
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "AvmClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _url(self) -> str:
        return f"{self._base_url}{VENUE_FIELD_PATH}?signature="

    def _fetch_booking_path(self, path: str) -> dict[str, Any]:
        """GET ``venue_booking/path`` dengan ``url_path`` tertentu (read-only)."""

        token = self._token_provider()
        if not token:
            raise AvmError("token_empty")

        url = f"{self._base_url}{VENUE_BOOKING_PATH}"
        params = {
            "url_path": path,
            "mobile_token": token,
        }
        if self._user_id > 0:
            # ID akun pemilik (AVM internal). Bukan rahasia.
            params["user_id"] = str(self._user_id)
        try:
            response = self._client.get(
                url, params=params, headers={"Accept": "application/json"}
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise AvmError(type(exc).__name__) from None
        return self._parse(response)

    def fetch_field_list(self, venue_id: int) -> list[dict[str, Any]]:
        """Ambil daftar lapangan venue (read-only) untuk sinkronisasi lokal."""

        body = self._fetch_booking_path(f"venue/{venue_id}/{FIELD_LIST_PATH}")
        data = body.get("data")
        if not isinstance(data, list):
            raise AvmError("data_not_array")
        return data

    def fetch_field_detail(self, venue_id: int, field_id: int) -> dict[str, Any]:
        """Ambil detail satu lapangan (termasuk ``specific_prices``)."""

        body = self._fetch_booking_path(
            f"venue/{venue_id}/{FIELD_DETAIL_PATH}/{field_id}"
        )
        data = body.get("data")
        if not isinstance(data, dict):
            raise AvmError("data_not_object")
        return data

    def fetch_operation_times(self, venue_id: int) -> dict[str, Any]:
        """Ambil jadwal operasional venue (``regular``/``specific``)."""

        body = self._fetch_booking_path(
            f"venue/{venue_id}/{OPERATION_TIMES_PATH}"
        )
        data = body.get("data")
        if isinstance(data, dict):
            return data
        if isinstance(body.get("regular"), list) or isinstance(
            body.get("specific"), list
        ):
            return {
                "regular": body.get("regular") or [],
                "specific": body.get("specific") or [],
            }
        raise AvmError("data_not_object")

    def save_operation_times(
        self, venue_id: int, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Simpan jadwal operasional venue lewat ``path_post``."""

        token = self._token_provider()
        if not token:
            raise AvmError("token_empty")

        pairs = build_operation_times_form(payload, mobile_token=token)
        url = f"{self._base_url}{VENUE_BOOKING_POST_PATH}"
        params = {
            "url_path": f"venue/{venue_id}/{OPERATION_TIMES_PATH}",
            "signature": "",
        }
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            response = self._client.post(
                url,
                params=params,
                content=urllib.parse.urlencode(pairs),
                headers=headers,
            )
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise AvmError(type(exc).__name__) from None
        return self._parse(response)

    def save_field(
        self,
        field: Mapping[str, Any],
        *,
        image: tuple[str, bytes, str] | None = None,
        images: list[tuple[str, bytes, str]] | None = None,
    ) -> dict[str, Any]:
        """Simpan lapangan. ``images`` wajib untuk create, opsional untuk update."""

        token = self._token_provider()
        if not token:
            raise AvmError("token_empty")

        pairs = build_field_form(field, mobile_token=token)
        data = dict(pairs)
        headers = {"Accept": "application/json"}
        uploads = list(images or [])
        if image is not None:
            uploads.insert(0, image)

        try:
            if uploads:
                # multipart/form-data: teks + file gambar images[0], images[1], ...
                files = [
                    (f"images[{index}]", upload)
                    for index, upload in enumerate(uploads)
                ]
                response = self._client.post(
                    self._url(), data=data, files=files, headers=headers
                )
            else:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                response = self._client.post(self._url(), data=data, headers=headers)
        except httpx.HTTPError as exc:  # nama kelas saja, tanpa pesan/URL
            raise AvmError(type(exc).__name__) from None
        return self._parse(response)

    @staticmethod
    def _parse(response: httpx.Response) -> dict[str, Any]:
        return parse_avm_response(response)


def parse_avm_response(response: httpx.Response) -> dict[str, Any]:
    """Validasi respons AVM/AYO internal dan petakan error dengan aman.

    Dipakai bersama oleh klien lapangan (AVM) dan klien payment link karena
    keduanya memakai host, token, dan pola status yang sama.
    """

    status = response.status_code
    if status in (401, 403):
        raise AvmAuthError(f"http_{status}")

    try:
        body = response.json()
    except ValueError:
        content_type = response.headers.get("content-type", "")
        text = response.text[:1000]
        lowered = text.lower()
        if "failed to decode data from file" in lowered:
            raise AvmPayloadError(
                "File gambar tidak valid atau tidak dapat dibaca AVM."
            ) from None
        if "wajib upload gambar" in lowered:
            raise AvmPayloadError("Wajib upload gambar.") from None
        raise AvmError(
            f"invalid_json_http_{status}_{content_type}"
        ) from None

    if not isinstance(body, dict):
        raise AvmError("invalid_body")

    if status != 200:
        raise AvmError(f"http_{status}")

    code = body_status_code(body)
    message = str(body.get("message") or "")
    lowered = message.lower()
    if "hak akses" in lowered:
        # Token sah, tetapi tidak punya akses ke venue tsb (status 201).
        raise AvmAccessError("no_venue_access")
    if "credential" in lowered or "token" in lowered:
        raise AvmAuthError("token_rejected")
    if code in (401, 403):
        # Body 401/403 dengan pesan bisnis (mis. "Tidak dapat menghapus
        # lapangan karena masih memiliki jadwal aktif") bukan auth error.
        if message and lowered not in (
            "forbidden",
            "unauthorized",
            "unauthenticated",
        ):
            raise AvmPayloadError(message)
        raise AvmAuthError(f"body_{code}")
    # AVM memakai ``error:false`` + ``status_code:201`` untuk penolakan
    # (mis. "Wajib Upload Gambar", "Terjadi kesalahan dengan sistem"),
    # jadi sukses HANYA bila ``error`` bukan true dan status 200.
    if body.get("error") is True or (code is not None and code != 200):
        raise AvmPayloadError(message or "rejected")

    return body
