"""Pembuat signature AYO Open API (HMAC-SHA512).

Sumber aturan: ``docs/AYO_API_DOC.md`` (Technical Documentation API v1.0),
bagian **Signature**. Ringkas:

1. Urutkan key **top-level** secara alfabet menaik.
2. Flatten key bersarang: ``user.name`` -> ``user[name]``; urutan key
   bersarang dipertahankan (perilaku ``http_build_query`` PHP).
3. Bentuk query string ter-urlencode (gaya ``http_build_query`` PHP: spasi
   menjadi ``+``, ``/`` menjadi ``%2F``, dst.).
4. ``signature = HMAC_SHA512(query_string, private_key)`` dalam bentuk hex.
5. Field ``signature`` sendiri tidak ikut ditandatangani.

Modul ini murni (tanpa I/O) agar mudah diuji. Tidak pernah menulis rahasia ke
log atau pesan error.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any, Mapping
from urllib.parse import quote_plus, urlencode

# Field yang tidak ikut ditandatangani (nilai tanda tangan itu sendiri).
EXCLUDED_KEYS = frozenset({"signature"})


def _scalar(value: Any) -> str | None:
    """Ubah nilai skalar mengikuti konvensi ``http_build_query`` PHP.

    ``None`` dilewati; boolean menjadi ``1``/``0``; sisanya ``str()``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def flatten(payload: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Ratakan body menjadi pasangan ``(key, value)`` tanpa mengurutkan.

    Key bersarang memakai tanda kurung: ``{"user": {"name": "A"}}`` ->
    ``[("user[name]", "A")]``. List diberi indeks seperti PHP: ``a[0]``, dst.
    """
    pairs: list[tuple[str, str]] = []

    def _walk(prefix: str, value: Any) -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                name = f"{prefix}[{key}]" if prefix else str(key)
                _walk(name, child)
            return
        if isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                name = f"{prefix}[{index}]" if prefix else str(index)
                _walk(name, item)
            return
        text = _scalar(value)
        if text is not None and prefix:
            pairs.append((prefix, text))

    _walk("", payload)
    return pairs


def signing_string(payload: Mapping[str, Any]) -> str:
    """Query string yang ditandatangani.

    Key **top-level** diurutkan menaik; urutan key bersarang **dipertahankan**
    (perilaku ``ksort`` + ``http_build_query`` PHP yang dicontohkan dokumen).
    Field top-level ``signature`` tidak ikut ditandatangani.
    """
    pairs: list[tuple[str, str]] = []
    for key in sorted(payload, key=str):
        if key in EXCLUDED_KEYS:
            continue
        pairs.extend(flatten({key: payload[key]}))
    return urlencode(pairs, quote_via=quote_plus)


def sign(payload: Mapping[str, Any], private_key: str) -> str:
    """HMAC-SHA512 hex atas :func:`signing_string` memakai ``private_key``."""
    if not private_key:
        raise ValueError("private_key kosong")
    digest = hmac.new(
        private_key.encode("utf-8"),
        signing_string(payload).encode("utf-8"),
        hashlib.sha512,
    )
    return digest.hexdigest()
