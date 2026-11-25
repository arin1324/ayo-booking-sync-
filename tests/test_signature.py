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


def test_nested_keys_flattened_in_insertion_order():
    """Key bersarang dipertahankan urutannya, bukan diurutkan alfabetis."""
    payload = {"user": {"name": "Belle Goff", "email": "q@x", "phone": "08"}}
    assert ayo_signature.signing_string(payload) == (
        "user%5Bname%5D=Belle+Goff&user%5Bemail%5D=q%40x&user%5Bphone%5D=08"
    )


def test_top_level_sorted_nested_order_preserved():
    payload = {"b": "2", "a": {"y": "1", "x": "2"}}
    assert ayo_signature.signing_string(payload) == "a%5By%5D=1&a%5Bx%5D=2&b=2"


def test_bool_and_none_follow_php_convention():
    assert ayo_signature.signing_string({"a": True, "b": False, "c": None}) == "a=1&b=0"


def test_special_characters_encoded_like_http_build_query():
    assert ayo_signature.signing_string(
        {"booking_id": "BK/0042/230228/0000118"}
    ) == "booking_id=BK%2F0042%2F230228%2F0000118"


def test_empty_private_key_rejected():
    with pytest.raises(ValueError):
        ayo_signature.sign({"token": "t"}, "")


# Contoh body bersarang dari docs/AYO_API_DOC.md (bagian Signature).
DOC_NESTED_PAYLOAD = {
    "token": DOC_TOKEN,
    "booking_id": "BK/0042/230228/0000118",
    "field_name": "Lapangan Utama",
    "date": "2023-03-04",
    "start_time": "12:00:00",
    "end_time": "14:00:00",
    "total_price": 2800000,
    "user": {
        "name": "Belle Goff",
        "email": "quwi@mailinator.com",
        "phone": "0894819341",
    },
}
DOC_NESTED_QUERY = (
    "booking_id=BK%2F0042%2F230228%2F0000118&date=2023-03-04"
    "&end_time=14%3A00%3A00&field_name=Lapangan+Utama"
    "&start_time=12%3A00%3A00&token="
    + DOC_TOKEN
    + "&total_price=2800000&user%5Bname%5D=Belle+Goff"
    "&user%5Bemail%5D=quwi%40mailinator.com&user%5Bphone%5D=0894819341"
)
DOC_NESTED_SIGNATURE_IN_DOC = (
    "87592e1033c0fc65767ead30b02aca0002f0e43ebb3904b3689dbed8a2033b6a0"
    "9234ebde2536b0a9de495ea0c48265be768eda2684f9e1f0f211add51c839a3"
)
DOC_NESTED_COMPUTED = (
    "4f21e65c04c3e3ad527ef5ac4477befc9c285ae07a2ae8812e978c1c9d444df0"
    "46b7cbce57d48f2db4c74e2d1696a68569fcbae78deedaba8da1c28b06e858ad"
)


def test_doc_nested_query_string_matches_exactly():
    """Query string yang kita bentuk sama persis dengan langkah 2 dokumen."""
    assert ayo_signature.signing_string(DOC_NESTED_PAYLOAD) == DOC_NESTED_QUERY


def test_doc_nested_signature_example_is_inconsistent():
    """Contoh tanda tangan bersarang di dokumen tidak dapat direproduksi.

    Dokumen menampilkan ``87592e...``, tetapi HMAC-SHA512 dari query string
    yang ditampilkan (dengan kunci contoh yang sama) menghasilkan
    ``4f21e6...``. Kasus token-only cocok persis. Perlu konfirmasi AYO
    sebelum memakai endpoint tulis.
    """
    computed = ayo_signature.sign(DOC_NESTED_PAYLOAD, DOC_PRIVATE_KEY)
    assert computed == DOC_NESTED_COMPUTED
    assert computed != DOC_NESTED_SIGNATURE_IN_DOC
