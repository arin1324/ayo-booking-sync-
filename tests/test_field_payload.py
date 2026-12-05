"""Normalisasi input dashboard menjadi payload AVM."""

from __future__ import annotations

from app.field_payload import build_field_payload


def test_create_defaults():
    payload = build_field_payload({"name": "Lapangan X"}, venue_id=3749)
    assert "field_id" not in payload
    assert payload["venue_id"] == 3749
    assert payload["sport_ids"] == [12]
    assert payload["duration_per_session"] == 60
    assert payload["is_active"] is True
    assert payload["is_web"] is True
    assert payload["holiday_prices"] == [
        {"field_id": 0, "venue_id": 3749, "is_deleted_all": False}
    ]


def test_form_strings_are_coerced():
    payload = build_field_payload(
        {
            "name": "Lapangan X",
            "sport_ids": "[12,13]",
            "base_price": "250000",
            "is_active": "0",
            "is_web": "false",
            "specific_prices": "[{\"day\":1}]",
        },
        venue_id=3749,
    )
    assert payload["sport_ids"] == [12, 13]
    assert payload["base_price"] == 250000
    assert payload["is_active"] is False
    assert payload["is_web"] is False
    assert payload["specific_prices"] == [
        {"day": 1, "venue_id": 3749, "field_id": 0}
    ]


def test_update_uses_base_and_adds_holiday_entry():
    base = {
        "name": "Lama",
        "base_price": 100000,
        "sport_ids": [12],
        "image_id": 2440,
        "duration_per_session": 60,
    }
    payload = build_field_payload(
        {"name": "Baru"}, venue_id=1330, field_id=1686, base=base
    )
    assert payload["field_id"] == 1686
    assert payload["name"] == "Baru"
    assert payload["base_price"] == 100000  # dari base
    assert payload["image_id"] == 2440
    assert payload["image_ids"] == [2440]
    assert payload["holiday_prices"] == [
        {"field_id": 1686, "venue_id": 1330, "is_deleted_all": False}
    ]


def test_image_ids_keep_order_and_first_image():
    payload = build_field_payload(
        {"name": "Lapangan X", "image_ids": "[2441,2440]"}, venue_id=1330
    )
    assert payload["image_ids"] == [2441, 2440]
    assert payload["image_id"] == 2441


def test_specific_prices_are_bound_to_target_field():
    payload = build_field_payload(
        {
            "name": "Lapangan X",
            "specific_prices": [
                {"title": "A", "price": 100000, "field_id": 999, "venue_id": 999}
            ],
        },
        venue_id=1330,
        field_id=1686,
    )
    assert payload["specific_prices"] == [
        {"title": "A", "price": 100000, "venue_id": 1330, "field_id": 1686}
    ]


def test_holiday_prices_default_is_deleted_all_false():
    payload = build_field_payload(
        {
            "name": "Lapangan X",
            "holiday_prices": [{"field_id": 1686, "venue_id": 1330}],
        },
        venue_id=1330,
        field_id=1686,
    )
    assert payload["holiday_prices"] == [
        {"field_id": 1686, "venue_id": 1330, "is_deleted_all": False}
    ]


def test_holiday_closed_day_drops_empty_hours():
    payload = build_field_payload(
        {
            "name": "Lapangan X",
            "holiday_prices": [
                {
                    "is_deleted_all": False,
                    "holiday_price_data": [
                        {
                            "title": "Libur",
                            "time_slots": [
                                {"day": "Senin", "is_open": True,
                                 "hours": [{"start": "08:00", "end": "10:00"}]},
                                {"day": "Selasa", "is_open": False, "hours": []},
                            ],
                        }
                    ],
                }
            ],
        },
        venue_id=1330,
        field_id=1686,
    )
    slots = payload["holiday_prices"][0]["holiday_price_data"][0]["time_slots"]
    assert slots[0]["hours"] == [{"start": "08:00", "end": "10:00"}]
    assert "hours" not in slots[1]


def test_empty_string_falls_back_to_base():
    payload = build_field_payload(
        {"name": "  ", "description": ""},
        venue_id=1330,
        field_id=1686,
        base={"name": "Lama", "description": "lama"},
    )
    assert payload["name"] == "Lama"
    assert payload["description"] == "lama"