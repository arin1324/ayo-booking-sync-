#!/usr/bin/env python3
"""Probe bentuk `specific_prices`/`holiday_prices` yang diterima AVM sandbox.

Jalankan sebagai root agar bisa membaca ``/etc/ayo-sync/env``:

    sudo /opt/ayo-sync/.venv/bin/python \
      /opt/ayo-sync/scripts/probe_harga_sandbox.py --field 1669

Skrip mengirim beberapa bentuk ke layanan (bukan langsung ke AVM), lalu
membaca kembali detail (``?refresh=true``) untuk melihat bentuk mana yang
dipertahankan AVM. Semua perubahan dipulihkan ke nilai awal di akhir.

Rahasia tidak pernah dicetak.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx

DEFAULT_ENV = "/etc/ayo-sync/env"
DEFAULT_BASE = "http://127.0.0.1:8000"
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


def _days(open_days: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    return [
        {
            "day": day,
            "session_type": "unavailable",
            "time_slots": [],
        }
        for day in DAYS
    ]


def _slots(open_days: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    result = []
    for day in DAYS:
        hours = open_days.get(day, [])
        entry: dict[str, Any] = {"day": day, "is_open": bool(hours)}
        if hours:
            entry["hours"] = hours
        result.append(entry)
    return result


def specific_option1(venue_id: int, field_id: int) -> list[dict[str, Any]]:
    """Harga per slot ditaruh sebagai kunci ekstra di special_price_slots."""

    open_days = {"Senin": [{"start": "08:00", "end": "12:00"}]}
    slots = _slots(open_days)
    for slot in slots:
        if slot["is_open"]:
            slot["price"] = 135000
            slot["strike_price"] = 150000
            slot["duration"] = 60
    return [
        {
            "id": 0,
            "field_id": field_id,
            "venue_id": venue_id,
            "duration_per_session": 60,
            "is_priority": 0,
            "title": "PROBE satu skema",
            "price": 135000,
            "strike_price": 150000,
            "field_specific_price_history_id": 0,
            "id_update_lapangan_terpengaruh": None,
            "type": "day",
            "days": _days(open_days),
            "start_date": None,
            "end_date": None,
            "is_deleted_all": False,
            "special_price_slots": slots,
        }
    ]


def specific_option3(venue_id: int, field_id: int) -> list[dict[str, Any]]:
    """Dua skema berbeda harga untuk dua hari berbeda."""

    def scheme(title: str, price: int, day: str, start: str, end: str):
        open_days = {day: [{"start": start, "end": end}]}
        return {
            "id": 0,
            "field_id": field_id,
            "venue_id": venue_id,
            "duration_per_session": 60,
            "is_priority": 0,
            "title": title,
            "price": price,
            "strike_price": 0,
            "field_specific_price_history_id": 0,
            "id_update_lapangan_terpengaruh": None,
            "type": "day",
            "days": _days(open_days),
            "start_date": None,
            "end_date": None,
            "is_deleted_all": False,
            "special_price_slots": _slots(open_days),
        }

    return [
        scheme("PROBE dua skema", 135000, "Senin", "08:00", "12:00"),
        scheme("PROBE dua skema", 150000, "Selasa", "13:00", "17:00"),
    ]


def holiday_one_scheme(venue_id: int, field_id: int) -> list[dict[str, Any]]:
    data = {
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
            {
                "Senin": [
                    {"start": "08:00", "end": "13:00"},
                    {"start": "13:00", "end": "22:00"},
                ],
                "Selasa": [{"start": "09:00", "end": "16:00"}],
            }
        ),
    }
    return [
        {
            "field_id": field_id,
            "venue_id": venue_id,
            "is_deleted_all": False,
            "holiday_price_data": [data],
        }
    ]


def _prices(value: Any) -> Any:
    return value if value is not None else []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=DEFAULT_ENV)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--field", type=int, default=1669)
    parser.add_argument("--no-restore", action="store_true")
    args = parser.parse_args()

    try:
        env = load_env(args.env_file)
    except OSError as exc:
        print(f"BATAL: tidak bisa membaca env ({type(exc).__name__}).")
        return 2
    if env.get("AYO_ENV", "").strip().lower() != "sandbox":
        print("BATAL: AYO_ENV bukan sandbox.")
        return 2
    key = env.get("AYO_API_KEY", "").strip()
    if not key:
        print("BATAL: AYO_API_KEY tidak ada.")
        return 2

    client = httpx.Client(
        base_url=args.base_url,
        headers={"X-API-Key": key},
        timeout=90.0,
    )
    field = args.field
    baseline = client.get(
        f"/fields/{field}", params={"refresh": "true"}
    ).json()["field"]
    before_specific = _prices(baseline.get("specific_prices"))
    before_holiday = _prices(baseline.get("holiday_prices"))
    print(f"[baseline] field={field}")
    print("  specific:", json.dumps(before_specific, ensure_ascii=False)[:400])
    print("  holiday :", json.dumps(before_holiday, ensure_ascii=False)[:400])

    def patch(body: dict[str, Any], label: str) -> Any:
        response = client.patch(f"/fields/{field}", json=body)
        if response.status_code != 200:
            print(f"[{label}] GAGAL status={response.status_code}: {response.text[:300]}")
            return None
        detail = client.get(
            f"/fields/{field}", params={"refresh": "true"}
        ).json()["field"]
        value = _prices(detail.get("specific_prices"))
        print(f"[{label}] baca balik:", json.dumps(value, ensure_ascii=False)[:800])
        return value

    patch({"specific_prices": specific_option1(1330, field)}, "option1")
    patch({"specific_prices": specific_option3(1330, field)}, "option3")

    response = client.patch(
        f"/fields/{field}",
        json={
            "specific_prices": [],
            "holiday_prices": holiday_one_scheme(1330, field),
        },
    )
    if response.status_code != 200:
        print(f"[holiday] GAGAL status={response.status_code}: {response.text[:300]}")
    else:
        detail = client.get(
            f"/fields/{field}", params={"refresh": "true"}
        ).json()["field"]
        print(
            "[holiday] baca balik:",
            json.dumps(_prices(detail.get("holiday_prices")), ensure_ascii=False)[:800],
        )

    if not args.no_restore:
        restore = client.patch(
            f"/fields/{field}",
            json={"specific_prices": [], "holiday_prices": []},
        )
        print(f"[restore] status={restore.status_code} {restore.text[:200]}")

    print("SELESAI. Kirim seluruh keluaran ini.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
