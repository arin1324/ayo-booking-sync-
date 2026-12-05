#!/usr/bin/env python3
"""Diagnostik create lapangan langsung ke AVM sandbox.

Mencetak HTTP status, Content-Type, dan potongan body (token disamarkan).
Dipakai saat layanan membalas ``invalid_json`` / ``ayo_unavailable``.

Jalankan sebagai root:

    sudo /opt/ayo-sync/.venv/bin/python \
      /opt/ayo-sync/scripts/probe_avm_create.py
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import httpx

DEFAULT_ENV = "/etc/ayo-sync/env"
AVM_FIELD_PATH = "/api/v2/venue-owner/venue-field"
# PNG 16x16 RGB valid. AVM menolak PNG minimal/rusak dengan HTML
# "Failed to decode data from file ...".
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAF0lEQVR4nGP4z8BAEiJN9aiGUQ1DSgMAkPn/Afnh+ngAAAAASUVORK5CYII="
)


def load_env(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def main() -> int:
    env = load_env(DEFAULT_ENV)
    if env.get("AYO_ENV", "").strip().lower() != "sandbox":
        print("BATAL: AYO_ENV bukan sandbox.")
        return 2
    token_file = env.get("AYO_AVM_TOKEN_FILE") or "/etc/ayo-sync/avm_mobile_token.sandbox"
    base = (env.get("AYO_AVM_BASE_URL") or "https://beta-1.ayodev.xyz").rstrip("/")
    try:
        token = Path(token_file).read_text(encoding="utf-8").strip()
    except OSError as exc:
        print(f"BATAL: token tidak terbaca ({type(exc).__name__}).")
        return 2

    data = {
        "venue_id": "1330",
        "name": "PROBE create",
        "description": "probe create",
        "sport_ids": json.dumps([12]),
        "field_type": "indoor",
        "field_mat_type": "vinyl",
        "duration_per_session": "60",
        "base_price": "150000",
        "strike_price": "0",
        "specific_prices": "[]",
        "is_active": "1",
        "is_duplicate": "0",
        "is_web": "true",
        "holiday_prices[0][field_id]": "0",
        "holiday_prices[0][venue_id]": "1330",
        "holiday_prices[0][is_deleted_all]": "false",
        "mobile_token": token,
        "special_notes": "",
    }
    files = [("images[0]", ("probe.png", PNG_1X1, "image/png"))]
    url = f"{base}{AVM_FIELD_PATH}?signature="
    with httpx.Client(timeout=60.0) as client:
        response = client.post(url, data=data, files=files)
    body = response.text
    if token:
        body = body.replace(token, "***")
    print(f"status={response.status_code}")
    print(f"content-type={response.headers.get('content-type')}")
    print(f"body={body[:800]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())