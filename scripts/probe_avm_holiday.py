#!/usr/bin/env python3
"""Diagnostik encoding `holiday_prices` ke AVM sandbox.

Menguji tiga encoding pada endpoint AVM yang sama:

- ``json``     : ``holiday_prices`` sebagai satu string JSON.
- ``nested``   : ``holiday_prices[0][holiday_price_data][0][title]`` berindeks.
- ``datajson`` : kunci luar berindeks + ``holiday_price_data`` sebagai string JSON.

Jalankan sebagai root, pada lapangan buatan sendiri (bukan seed 1664-1669):

    sudo /opt/ayo-sync/.venv/bin/python \
      /opt/ayo-sync/scripts/probe_avm_holiday.py --field 1686
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

DEFAULT_ENV = "/etc/ayo-sync/env"
DEFAULT_BASE = "http://127.0.0.1:8000"
AVM_FIELD_PATH = "/api/v2/venue-owner/venue-field"
DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jum'at", "Sabtu", "Minggu"]


def load_env(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def _add_nested(pairs: list[tuple[str, str]], prefix: str, value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _add_nested(pairs, f"{prefix}[{key}]", item)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _add_nested(pairs, f"{prefix}[{index}]", item)
    elif isinstance(value, bool):
        pairs.append((prefix, "true" if value else "false"))
    else:
        pairs.append((prefix, "" if value is None else str(value)))


def _slots(open_days: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    result = []
    for day in DAYS:
        hours = open_days.get(day, [])
        entry: dict[str, Any] = {"day": day, "is_open": bool(hours)}
        if hours:
            entry["hours"] = hours
        result.append(entry)
    return result


def holiday_data() -> list[dict[str, Any]]:
    return [
        {
            "title": "PROBE libur",
            "duration": 60,
            "price": "300.000",
            "strike_price": "350.000",
            "holiday_price_history_id": 0,
            "times": [
                {
                    "duration": 60,
                    "price": 300000,
                    "strike_price": 350000,
                    "start_time": "00:00",
                    "end_time": "00:00",
                }
            ],
            "time_slots": _slots(
                {"Senin": [{"start": "08:00", "end": "13:00"}]}
            ),
        }
    ]


def holiday_payload(field_id: int, venue_id: int) -> list[dict[str, Any]]:
    return [
        {
            "field_id": field_id,
            "venue_id": venue_id,
            "is_deleted_all": False,
            "holiday_price_data": holiday_data(),
        }
    ]


def common_pairs(
    field: dict[str, Any], token: str, specific_json: str
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    pairs.append(("field_id", str(field["field_id"])))
    pairs.append(("venue_id", str(field.get("venue_id") or 1330)))
    pairs.append(("name", str(field.get("name") or "")))
    pairs.append(("description", str(field.get("description") or "")))
    pairs.append(("sport_ids", json.dumps(field.get("sport_ids") or [12])))
    pairs.append(("field_type", str(field.get("field_type") or "indoor")))
    if field.get("field_mat_type"):
        pairs.append(("field_mat_type", str(field["field_mat_type"])))
    pairs.append(("duration_per_session", str(field.get("session_duration") or 60)))
    pairs.append(("base_price", str(field.get("base_price") or 0)))
    pairs.append(("strike_price", str(field.get("strike_price") or 0)))
    pairs.append(("is_active", "1" if field.get("is_active", 1) else "0"))
    pairs.append(("is_duplicate", "0"))
    pairs.append(("is_web", "true"))
    pairs.append(("specific_prices", specific_json))
    for index, image_id in enumerate(field.get("image_ids") or []):
        pairs.append((f"ordered_network_images[{index}][order]", str(index + 1)))
        pairs.append((f"ordered_network_images[{index}][id]", str(image_id)))
    pairs.append(("mobile_token", token))
    if field.get("special_notes"):
        pairs.append(("special_notes", str(field["special_notes"])))
    return pairs


def post(
    *, base_url: str, pairs: list[tuple[str, str]]
) -> tuple[int, str, Any]:
    url = f"{base_url.rstrip('/')}{AVM_FIELD_PATH}?signature="
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    with httpx.Client(timeout=60.0) as client:
        response = client.post(
            url, content=urllib.parse.urlencode(pairs), headers=headers
        )
    try:
        body = response.json()
        message = str(body.get("message") or "")
    except ValueError:
        body = response.text[:300]
        message = str(body)
    return response.status_code, message, body


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=DEFAULT_ENV)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--field", type=int, default=1686)
    args = parser.parse_args()

    env = load_env(args.env_file)
    if env.get("AYO_ENV", "").strip().lower() != "sandbox":
        print("BATAL: AYO_ENV bukan sandbox.")
        return 2
    service_key = env.get("AYO_API_KEY", "").strip()
    token_file = env.get("AYO_AVM_TOKEN_FILE") or "/etc/ayo-sync/avm_mobile_token.sandbox"
    avm_base = (env.get("AYO_AVM_BASE_URL") or "https://beta-1.ayodev.xyz").rstrip("/")
    try:
        token = Path(token_file).read_text(encoding="utf-8").strip()
    except OSError as exc:
        print(f"BATAL: token AVM tidak terbaca ({type(exc).__name__}).")
        return 2

    with httpx.Client(
        base_url=args.base_url, headers={"X-API-Key": service_key}, timeout=60.0
    ) as client:
        field = client.get(
            f"/fields/{args.field}", params={"refresh": "true"}
        ).json()["field"]
    field = dict(field)
    field["field_id"] = args.field
    venue_id = int(field.get("venue_id") or 1330)
    # Samakan dengan request aplikasi AVM saat menyimpan harga libur:
    # specific_prices kosong, fokus pada holiday_prices.
    specific_json = "[]"
    holiday = holiday_payload(args.field, venue_id)

    def run(label: str, extra: list[tuple[str, str]]) -> None:
        pairs = common_pairs(field, token, specific_json) + extra
        status, message, body = post(base_url=avm_base, pairs=pairs)
        print(f"[{label}] status={status} message={message!r}")
        print(f"    body={json.dumps(body, ensure_ascii=False)[:300]}")

    run("holiday-json", [("holiday_prices", json.dumps(holiday))])

    nested = common_pairs(field, token, specific_json)
    _add_nested(nested, "holiday_prices", holiday)
    status, message, body = post(base_url=avm_base, pairs=nested)
    print(f"[holiday-nested] status={status} message={message!r}")
    print(f"    body={json.dumps(body, ensure_ascii=False)[:300]}")

    datajson = common_pairs(field, token, specific_json)
    datajson.append(("holiday_prices[0][field_id]", str(args.field)))
    datajson.append(("holiday_prices[0][venue_id]", str(venue_id)))
    datajson.append(("holiday_prices[0][is_deleted_all]", "false"))
    datajson.append(
        ("holiday_prices[0][holiday_price_data]", json.dumps(holiday_data()))
    )
    status, message, body = post(base_url=avm_base, pairs=datajson)
    print(f"[holiday-datajson] status={status} message={message!r}")
    print(f"    body={json.dumps(body, ensure_ascii=False)[:300]}")

    # Pulihkan ke kosong (specific + holiday).
    restore = common_pairs(field, token, "[]")
    restore.append(("holiday_prices", "[]"))
    status, message, body = post(base_url=avm_base, pairs=restore)
    print(f"[restore] status={status} message={message!r}")
    print("SELESAI. Kirim keluaran ini.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
