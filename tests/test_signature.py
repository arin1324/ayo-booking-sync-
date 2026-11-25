"""Signature AYO Open API (HMAC-SHA512).

Divalidasi terhadap contoh resmi di ``docs/AYO_API_DOC.md`` (bagian Signature).
Nilai kunci/token di bawah adalah **contoh vendor** dari dokumen tersebut, bukan
kredensial aktif milik pemilik.
"""

from __future__ import annotations

import pytest

from app import ayo_signature

DOC_PRIVATE_KEY = (
    "lM8ZgVG73FK6GY49YWIm4pPWSXR8qsuzBHPPRa0N6D6NTir8FbCmiy8ROFZoqrvoIaIcyoT69"
    "AqChRlE4UpaoHzhPjFgV4vDKoIZNtfp3PXK4wDUdlbrd0RKFsfKprM89ldEXKL8ruLmPDEpP"
    "XKEjEHuFGSGANcRS3Pt8BUx1nZmnJoP8wtkRpfqkxbXFet"
)
DOC_TOKEN = "3qUFjksFEG8U5Xi5aXF2lY2WT8jYRDYCFerLmHjWILrawiVpeyjm0OV6tQrl"
DOC_EXPECTED = (
    "d78f3ed192026799060b68b4531d327110a44b3829382a50e21ee8acc749fba1"
    "201cd42c4fa8fc867b8008cf2debf0902c319dba0dcab08bc1dc0b3ea2c05666"
)


def test_doc_vector_token_only():
    """Kasus flat (body hanya token) harus sama persis dengan kontrak resmi."""
    assert ayo_signature.sign({"token": DOC_TOKEN}, DOC_PRIVATE_KEY) == DOC_EXPECTED


def test_signature_field_is_excluded():
    assert ayo_signature.sign({"token": "t"}, "k") == ayo_signature.sign(
        {"token": "t", "signature": "xx"}, "k"
    )


def test_keys_sorted_ascending():
    assert ayo_signature.signing_string({"b": "2", "a": "1"}) == "a=1&b=2"


def test_nested_keys_flattened_and_sorted():
    payload = {"user": {"name": "Belle Goff", "email": "q@x", "phone": "08"}}
    assert ayo_signature.signing_string(payload) == (
        "user%5Bemail%5D=q%40x&user%5Bname%5D=Belle+Goff&user%5Bphone%5D=08"
    )


def test_bool_and_none_follow_php_convention():
    assert ayo_signature.signing_string({"a": True, "b": False, "c": None}) == "a=1&b=0"


def test_special_characters_encoded_like_http_build_query():
    assert ayo_signature.signing_string(
        {"booking_id": "BK/0042/230228/0000118"}
    ) == "booking_id=BK%2F0042%2F230228%2F0000118"


def test_empty_private_key_rejected():
    with pytest.raises(ValueError):
        ayo_signature.sign({"token": "t"}, "")
