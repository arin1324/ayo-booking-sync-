"""Klien AYO AVM internal (venue-owner/venue-field) terhadap mock lokal."""

from __future__ import annotations

import urllib.parse

import pytest

from app.ayo_avm import (
    AvmAccessError,
    AvmAuthError,
    AvmClient,
    AvmError,
    AvmPayloadError,
    build_field_form,
)
from tests.mock_ayo import MockAyo

TOKEN = "RAHASIA-TOKEN-UJI"


@pytest.fixture
def mock() -> MockAyo:
    server = MockAyo().start()
    try:
        yield server
    finally:
        server.stop()


def _client(base_url: str) -> AvmClient:
    return AvmClient(base_url=base_url, token_provider=lambda: TOKEN)


UPDATE_FIELD = {
    "field_id": 1686,
    "venue_id": 1330,
    "name": "ffffxxx",
    "description": "fffff",
    "sport_ids": [12],
    "field_type": "indoor",
    "field_mat_type": "yuuyuyu",
    "duration_per_session": 60,
    "base_price": 200000,
    "strike_price": 0,
    "specific_prices": [],
    "is_active": 1,
    "is_duplicate": 0,
    "is_web": True,
    "holiday_prices": [
        {"field_id": 1686, "venue_id": 1330, "is_deleted_all": False}
    ],
    "image_id": 2440,
}

CREATE_FIELD = {k: v for k, v in UPDATE_FIELD.items() if k != "field_id"}


def test_build_field_form_shape():
    pairs = build_field_form(UPDATE_FIELD, mobile_token=TOKEN)
    form = dict(pairs)
    assert form["sport_ids"] == "[12]"
    assert form["specific_prices"] == "[]"
    assert form["holiday_prices[0][field_id]"] == "1686"
    assert form["ordered_network_images[0][id]"] == "2440"
    assert form["mobile_token"] == TOKEN
    # Urutan mengikuti aplikasi: field_id paling depan, mobile_token sebelum special_notes.
    assert pairs[0] == ("field_id", "1686")
    assert [k for k, _ in pairs][-1] == "special_notes"


def test_update_sends_urlencoded(mock: MockAyo):
    mock.set_json({"error": False, "message": "Berhasil menyimpan Data", "status_code": 200})
    body = _client(mock.root_url).save_field(UPDATE_FIELD)

    assert body["error"] is False
    assert "/api/v2/venue-owner/venue-field" in mock.requests[-1]
    assert "signature=" in mock.requests[-1]
    assert mock.last_headers["content-type"].startswith(
        "application/x-www-form-urlencoded"
    )
    parsed = urllib.parse.parse_qs(mock.last_body.decode("utf-8"))
    assert parsed["sport_ids"] == ["[12]"]
    assert parsed["mobile_token"] == [TOKEN]
    assert parsed["field_id"] == ["1686"]


def test_build_field_form_sends_all_ordered_images():
    field = {**UPDATE_FIELD, "image_ids": [2440, 2441]}
    form = dict(build_field_form(field, mobile_token=TOKEN))
    assert form["ordered_network_images[0][order]"] == "1"
    assert form["ordered_network_images[0][id]"] == "2440"
    assert form["ordered_network_images[1][order]"] == "2"
    assert form["ordered_network_images[1][id]"] == "2441"


def test_build_field_form_writes_holiday_boolean_lowercase():
    form = dict(build_field_form(UPDATE_FIELD, mobile_token=TOKEN))
    assert form["holiday_prices[0][is_deleted_all]"] == "false"


def test_build_field_form_flattens_holiday_price_data():
    field = {
        **UPDATE_FIELD,
        "holiday_prices": [
            {
                "field_id": 1669,
                "venue_id": 1330,
                "is_deleted_all": False,
                "holiday_price_data": [
                    {
                        "title": "Harga Libur",
                        "duration": 60,
                        "price": "150.000",
                        "strike_price": "250.000",
                        "holiday_price_history_id": 0,
                        "times": [
                            {
                                "duration": 60,
                                "price": 150000,
                                "strike_price": 250000,
                                "start_time": "00:00",
                                "end_time": "00:00",
                            }
                        ],
                        "time_slots": [
                            {
                                "day": "Senin",
                                "is_open": True,
                                "hours": [{"start": "08:00", "end": "21:00"}],
                            },
                            {"day": "Selasa", "is_open": False},
                        ],
                    }
                ],
            }
        ],
    }
    form = dict(build_field_form(field, mobile_token=TOKEN))
    assert form["holiday_prices[0][is_deleted_all]"] == "false"
    assert form["holiday_prices[0][holiday_price_data][0][title]"] == "Harga Libur"
    assert form["holiday_prices[0][holiday_price_data][0][times][0][price]"] == (
        "150000"
    )
    assert (
        form["holiday_prices[0][holiday_price_data][0][times][0][start_time]"]
        == "00:00"
    )
    assert (
        form["holiday_prices[0][holiday_price_data][0][time_slots][0][day]"]
        == "Senin"
    )
    assert (
        form["holiday_prices[0][holiday_price_data][0][time_slots][0][hours][0][start]"]
        == "08:00"
    )
    assert (
        form["holiday_prices[0][holiday_price_data][0][time_slots][1][is_open]"]
        == "false"
    )


def test_build_field_form_includes_delete_field():
    form = dict(
        build_field_form({**UPDATE_FIELD, "delete_field": True}, mobile_token=TOKEN)
    )
    assert form["delete_field"] == "true"


def test_create_sends_multipart_with_image(mock: MockAyo):
    mock.set_json({"error": False, "message": "Berhasil menyimpan Data", "status_code": 200})
    _client(mock.root_url).save_field(
        CREATE_FIELD, image=("lap.png", b"\x89PNG\r\n\x1a\nDATA", "image/png")
    )

    assert mock.last_headers["content-type"].startswith("multipart/form-data")
    assert b'name="images[0]"' in mock.last_body
    assert b'filename="lap.png"' in mock.last_body
    assert TOKEN.encode() in mock.last_body


def test_create_sends_multiple_images(mock: MockAyo):
    mock.set_json({"error": False, "message": "Berhasil menyimpan Data", "status_code": 200})
    _client(mock.root_url).save_field(
        CREATE_FIELD,
        images=[
            ("satu.png", b"\x89PNG\r\n\x1a\nSATU", "image/png"),
            ("dua.png", b"\x89PNG\r\n\x1a\nDUA", "image/png"),
        ],
    )

    assert mock.last_headers["content-type"].startswith("multipart/form-data")
    assert b'name="images[0]"' in mock.last_body
    assert b'filename="satu.png"' in mock.last_body
    assert b'name="images[1]"' in mock.last_body
    assert b'filename="dua.png"' in mock.last_body


def test_body_403_is_auth_error(mock: MockAyo):
    mock.set_json({"error": True, "message": "The Credential is Invalid", "status_code": 403})
    with pytest.raises(AvmAuthError):
        _client(mock.root_url).save_field(UPDATE_FIELD)


def test_html_image_decode_error_is_payload_error(mock: MockAyo):
    mock.set_raw(
        'Failed to decode data from file "x.png" as image format "image/png"',
        status=200,
        content_type="text/html; charset=UTF-8",
    )
    with pytest.raises(AvmPayloadError) as excinfo:
        _client(mock.root_url).save_field(
            CREATE_FIELD,
            images=[("x.png", b"\x89PNG\r\n\x1a\nX", "image/png")],
        )
    assert "gambar" in excinfo.value.safe_message.lower()


def test_body_403_business_message_is_payload_error(mock: MockAyo):
    mock.set_json(
        {
            "error": True,
            "message": (
                "Tidak dapat menghapus lapangan karena masih memiliki jadwal "
                "aktif pada 2026-12-05 12:00 - 13:00 (reservation)"
            ),
            "status_code": 403,
        }
    )
    with pytest.raises(AvmPayloadError) as excinfo:
        _client(mock.root_url).save_field({**UPDATE_FIELD, "delete_field": True})
    assert "jadwal aktif" in excinfo.value.safe_message


def test_body_201_no_access_is_access_error(mock: MockAyo):
    mock.set_json(
        {
            "error": True,
            "message": "Anda Tidak Memiliki Hak Akses Untuk Melakukan Fungsi Ini",
            "status_code": 201,
        }
    )
    with pytest.raises(AvmAccessError):
        _client(mock.root_url).save_field(UPDATE_FIELD)


def test_payload_rejection_with_error_false(mock: MockAyo):
    # AVM memakai error:false + status_code:201 untuk penolakan.
    mock.set_json({"error": False, "message": "Wajib Upload Gambar", "status_code": 201})
    with pytest.raises(AvmPayloadError) as excinfo:
        _client(mock.root_url).save_field(CREATE_FIELD)
    assert excinfo.value.safe_message == "Wajib Upload Gambar"


def test_http_403_is_auth_error(mock: MockAyo):
    mock.set_json({"error": True, "message": "Forbidden"}, status=403)
    with pytest.raises(AvmAuthError):
        _client(mock.root_url).save_field(UPDATE_FIELD)


def test_empty_token_never_sends(mock: MockAyo):
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: "")
    with pytest.raises(AvmError):
        client.save_field(UPDATE_FIELD)
    assert mock.requests == []


def test_field_list_includes_user_id(mock: MockAyo):
    """Baca AVM menyertakan mobile_token + user_id pengguna."""

    mock.set_json({"error": False, "status_code": 200, "data": []})
    client = AvmClient(
        base_url=mock.root_url,
        token_provider=lambda: TOKEN,
        user_id=321105,
    )
    assert client.fetch_field_list(1330) == []
    path = mock.requests[-1]
    assert "user_id=321105" in path
    assert "mobile_token=" in path


def test_field_list_without_user_id_omits_param(mock: MockAyo):
    mock.set_json({"error": False, "status_code": 200, "data": []})
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    assert client.fetch_field_list(1330) == []
    assert "user_id=" not in mock.requests[-1]


def test_field_detail_uses_field_path(mock: MockAyo):
    detail = {
        "id": 1686,
        "name": "Test-0",
        "base_price": 200000,
        "specific_prices": [{"title": "Special Price", "price": 135000}],
    }
    mock.set_json({"error": False, "status_code": 200, "data": detail})
    client = AvmClient(
        base_url=mock.root_url,
        token_provider=lambda: TOKEN,
        user_id=321105,
    )
    assert client.fetch_field_detail(1330, 1686) == detail
    query = urllib.parse.parse_qs(urllib.parse.urlparse(mock.requests[-1]).query)
    assert query["url_path"] == ["venue/1330/field/1686"]
    assert query["mobile_token"] == [TOKEN]
    assert query["user_id"] == ["321105"]


def test_field_detail_requires_object(mock: MockAyo):
    mock.set_json({"error": False, "status_code": 200, "data": []})
    client = AvmClient(base_url=mock.root_url, token_provider=lambda: TOKEN)
    with pytest.raises(AvmError):
        client.fetch_field_detail(1330, 1686)