"""Normalisasi input API (JSON/form) menjadi payload AVM ``venue-field``.

Input dari dashboard bisa berupa JSON atau ``multipart/form-data`` (nilai form
selalu string). Modul ini mengubahnya ke tipe yang benar dan mengisi nilai
bawaan untuk update parsial (``base`` = nilai baris lokal saat ini).
"""

from __future__ import annotations

import json
from typing import Any, Mapping

# Venue ini berolahraga Padel; AVM memakai ``sport_ids=[12]``. Dapat ditimpa
# lewat input ``sport_ids`` bila kelak ada cabang lain.
DEFAULT_SPORT_IDS = [12]


def _as_int(value: Any, default: int | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _as_int_list(value: Any, default: list[int]) -> list[int]:
    if value is None:
        return list(default)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return list(default)
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except ValueError:
                return list(default)
            value = parsed if isinstance(parsed, list) else default
        else:
            value = [part for part in text.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        result: list[int] = []
        for item in value:
            number = _as_int(item)
            if number is not None:
                result.append(number)
        return result or list(default)
    number = _as_int(value)
    return [number] if number is not None else list(default)


def _as_json_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except ValueError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _pick(
    data: Mapping[str, Any], base: Mapping[str, Any], key: str, default: Any = None
) -> Any:
    if key in data:
        value = data[key]
        if value is not None and not (isinstance(value, str) and not value.strip()):
            return value
    if key in base:
        return base[key]
    return default


def build_field_payload(
    data: Mapping[str, Any],
    *,
    venue_id: int,
    field_id: int | None = None,
    base: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Bangun dict payload AVM dari input (JSON/form) + nilai dasar lokal."""

    base = base or {}

    def pick(key: str, default: Any = None) -> Any:
        return _pick(data, base, key, default)

    payload: dict[str, Any] = {
        "venue_id": _as_int(pick("venue_id"), venue_id) or venue_id,
        "name": str(pick("name", "") or "").strip(),
        "description": str(pick("description", "") or ""),
        "sport_ids": _as_int_list(
            pick("sport_ids"), DEFAULT_SPORT_IDS
        ),
        "field_type": str(pick("field_type", "indoor") or ""),
        "field_mat_type": str(pick("field_mat_type", "") or ""),
        "duration_per_session": _as_int(pick("duration_per_session"), 60) or 60,
        "base_price": _as_int(pick("base_price"), 0) or 0,
        "strike_price": _as_int(pick("strike_price"), 0) or 0,
        "specific_prices": _as_json_list(pick("specific_prices")),
        "is_active": _as_bool(pick("is_active"), True),
        "is_duplicate": _as_int(pick("is_duplicate"), 0) or 0,
        "is_web": _as_bool(pick("is_web"), True),
        "holiday_prices": _as_json_list(pick("holiday_prices")),
        "image_id": _as_int(pick("image_id"), None),
        "special_notes": str(pick("special_notes", "") or ""),
    }

    if field_id is not None:
        payload["field_id"] = field_id
        # Update: AVM mengharapkan satu entri holiday_prices. Bila dashboard
        # tidak mengirimnya, pakai entri aman (tidak menghapus semua).
        if not payload["holiday_prices"]:
            payload["holiday_prices"] = [
                {
                    "field_id": field_id,
                    "venue_id": payload["venue_id"],
                    "is_deleted_all": False,
                }
            ]
    return payload