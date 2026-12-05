#!/usr/bin/env python3
"""Diagnostik encoding `specific_prices` ke AVM sandbox.

Menguji dua encoding pada endpoint AVM yang sama:

- ``json``  : ``specific_prices`` sebagai satu string JSON (perilaku layanan).
- ``nested``: ``specific_prices[0][title]`` berindeks (gaya form Aplikasi AVM).

Jalankan sebagai root:

    sudo /opt/ayo-sync/.venv/bin/python \
      /opt/ayo-sync/scripts/probe_avm_specific.py --field 1669

Rahasia (mobile_token) tidak pernah dicetak.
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


def build_specific(field_id: int, venue_id: int) -> list[dict[str, Any]]:
    return [
        {
            "id": 0,
            "field_id": field_id,
            "venue_id": venue_id,
            "duration_per_session": 60,
            "is_priority": 0,
            "title": "special probe",
            "price": 250000,
            "strike_price": 300000,
            "field_specific_price_history_id": 0,
            "id_update_lapangan_terpengaruh": None,
            "type": "day",
            "start_date": None,
            "end_date": None,
            "is_deleted_all": False,
            "days": [
                {"day": day, "session_type": "unavailable", "time_slots": []}
                for day in DAYS
            ],
            "special_price_slots": [
                {"day": "Senin", "is_open": True, "hours": [
                    {"start": "08:00", "end": "14:00"},
                    {"start": "14:00", "end": "22:00"},
                ]},
                {"day": "Selasa", "is_open": True, "hours": [
                    {"start": "08:00", "end": "22:00"},
                ]},
                *[{"day": day, "is_open": False, "hours": []} for day in DAYS[2:]],
            ],
        }
    ]


def common_pairs(
    field: dict[str, Any],
    token: str,
    *,
    minimal: bool = False,
    include_holiday: bool = True,
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    pairs.append(("field_id", str(field["field_id"])))
    pairs.append(("venue_id", str(field.get("venue_id") or 1330)))
    pairs.append(("name", str(field.get("name") or "")))
    pairs.append(("description", str(field.get("description") or "")))
    pairs.append(("sport_ids", json.dumps(field.get("sport_ids") or [12])))
    pairs.append(("field_type", str(field.get("field_type") or "indoor")))
    if field.get("field_mat_type") or not minimal:
        pairs.append(("field_mat_type", str(field.get("field_mat_type") or "")))
    pairs.append(("duration_per_session", str(field.get("session_duration") or 60)))
    pairs.append(("base_price", str(field.get("base_price") or 0)))
    pairs.append(("strike_price", str(field.get("strike_price") or 0)))
    pairs.append(("is_active", "1" if field.get("is_active", 1) else "0"))
    pairs.append(("is_duplicate", "0"))
    pairs.append(("is_web", "true"))
    if include_holiday:
        pairs.append(("holiday_prices[0][field_id]", str(field["field_id"])))
        pairs.append(
            ("holiday_prices[0][venue_id]", str(field.get("venue_id") or 1330))
        )
        pairs.append(("holiday_prices[0][is_deleted_all]", "false"))
    for index, image_id in enumerate(field.get("image_ids") or []):
        pairs.append((f"ordered_network_images[{index}][order]", str(index + 1)))
        pairs.append((f"ordered_network_images[{index}][id]", str(image_id)))
    pairs.append(("mobile_token", token))
    if field.get("special_notes") or not minimal:
        pairs.append(("special_notes", str(field.get("special_notes") or "")))
    return pairs


def post(
    *, base_url: str, token: str, pairs: list[tuple[str, str]]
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


def _redacted(pairs: list[tuple[str, str]]) -> str:
    lines = []
    for key, value in pairs:
        if key == "mobile_token":
            value = "***"
        lines.append(f"    {key} = {value[:120]}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=DEFAULT_ENV)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--field", type=int, default=1669)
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
    if not token:
        print("BATAL: token AVM kosong.")
        return 2

    with httpx.Client(
        base_url=args.base_url, headers={"X-API-Key": service_key}, timeout=60.0
    ) as client:
        detail = client.get(
            f"/fields/{args.field}", params={"refresh": "true"}
        ).json()["field"]
    field = dict(detail)
    field["field_id"] = args.field
    field.setdefault("venue_id", 1330)
    print(
        "[field] description={!r} field_type={!r} field_mat_type={!r} "
        "special_notes={!r} image_ids={}".format(
            field.get("description"),
            field.get("field_type"),
            field.get("field_mat_type"),
            field.get("special_notes"),
            field.get("image_ids"),
        )
    )

    specific = build_specific(args.field, int(field.get("venue_id") or 1330))

    def run(label: str, pairs: list[tuple[str, str]]) -> None:
        status, message, body = post(base_url=avm_base, token=token, pairs=pairs)
        print(f"[{label}] status={status} message={message!r}")
        print(f"    body={json.dumps(body, ensure_ascii=False)[:400]}")

    full = common_pairs(field, token)
    minimal = common_pairs(field, token, minimal=True)

    # Paling mirip aplikasi AVM: field_type diisi, tanpa field opsional kosong.
    app_like_field = dict(field)
    if not app_like_field.get("field_type"):
        app_like_field["field_type"] = "indoor"
    app_like = common_pairs(app_like_field, token, minimal=True)
    no_holiday = common_pairs(
        app_like_field, token, minimal=True, include_holiday=False
    )
    name_only = common_pairs(
        app_like_field, token, minimal=True, include_holiday=False
    )

    # Diagnosa: apakah lapangan bisa di-update tanpa harga sama sekali?
    run("nameonly", name_only)
    run("noholiday-json", no_holiday + [("specific_prices", json.dumps(specific))])

    # Lengkap vs minimal vs paling mirip aplikasi AVM.
    run("full-json", full + [("specific_prices", json.dumps(specific))])
    run("minimal-json", minimal + [("specific_prices", json.dumps(specific))])
    run("applike-json", app_like + [("specific_prices", json.dumps(specific))])
    nested = app_like + []
    _add_nested(nested, "specific_prices", specific)
    run("applike-nested", nested)

    # Pulihkan ke kosong.
    run("restore-json", app_like + [("specific_prices", "[]")])
    print("SELESAI. Kirim keluaran ini.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
