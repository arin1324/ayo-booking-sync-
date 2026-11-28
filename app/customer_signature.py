"""Signature daftar pelanggan internal AYO.

Mengikuti **pola yang sama dengan Open API resmi** (``app/ayo_signature.py``):
query string ter-urlencode, key top-level diurutkan, HMAC-SHA512 hex, field
``signature`` tidak ikut ditandatangani. Signature dihitung ulang untuk setiap
halaman, sehingga perubahan ``start_from``/``limit`` otomatis mengubah
signature.

Batas aman: modul ini memakai pola yang **didokumentasikan** AYO (dikonfirmasi
pemilik 2026-11-28). Tidak ada reverse engineering atau pemakaian ulang
signature hasil sadapan. Kunci tanda tangan dibaca dari berkas rahasia atau
``AYO_PRIVATE_KEY``; tidak pernah di-log.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from . import ayo_signature
from .ayo_client import FetchError


def sign_customer(params: Mapping[str, Any], private_key: str) -> str:
    """Hitung signature daftar pelanggan; gagal tertutup bila kunci kosong."""
    if not private_key:
        raise FetchError("signature_key_missing")
    try:
        return ayo_signature.sign(params, private_key)
    except ValueError:  # private_key kosong (pertahanan berlapis)
        raise FetchError("signature_key_missing") from None


def make_signer(
    key_provider: Callable[[], str],
) -> Callable[[Mapping[str, str]], str]:
    """Bungkus penyedia kunci menjadi penanda tangan ``CustomerClient``."""

    def _sign(params: Mapping[str, str]) -> str:
        return sign_customer(params, key_provider())

    return _sign