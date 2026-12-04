#!/usr/bin/env python3
"""Verifikasi kelola lapangan sandbox lewat API layanan ``ayo-sync``.

Jalankan sebagai root/user layanan agar dapat membaca ``/etc/ayo-sync/env``:

    sudo systemctl restart ayo-sync
    sudo /opt/ayo-sync/.venv/bin/python /opt/ayo-sync/scripts/verify_fields_sandbox.py

Skrip ini:

1. menolak berjalan bila ``AYO_ENV`` bukan ``sandbox``;
2. menyegarkan daftar lapangan (``POST /fields/sync?detail=true``);
3. menampilkan harga dan galeri gambar satu lapangan;
4. melakukan update **no-op** (nama + gambar + harga khusus yang sama), lalu
   membaca balik untuk membuktikan ``specific_prices`` dan urutan gambar tidak
   berubah;
5. dengan ``--create``, membuat lapangan uji dengan **dua gambar** dan membaca
   balik ``image_ids``.

Rahasia (``AYO_API_KEY``, token AYO) tidak pernah dicetak.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

DEFAULT_ENV = "/etc/ayo-sync/env"
DEFAULT_BASE = "http://127.0.0.1:8000"
# PNG 1x1 transparan yang valid (dipakai untuk uji create multi-gambar).
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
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


def wait_health(client: httpx.Client, attempts: int = 20) -> bool:
    for _ in range(attempts):
        try:
            response = client.get("/health")
            if response.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def _prices(value: Any) -> Any:
    return value if value is not None else []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=DEFAULT_ENV)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--field", type=int, default=1686, help="field_id uji")
    parser.add_argument(
        "--create",
        action="store_true",
        help="uji create lapangan baru dengan dua gambar",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="restart ayo-sync lebih dulu (butuh root)",
    )
    args = parser.parse_args()

    if args.restart:
        if os.geteuid() != 0:
            print("BATAL: --restart butuh root.")
            return 2
        subprocess.run(["systemctl", "restart", "ayo-sync"], check=True)

    try:
        env = load_env(args.env_file)
    except OSError as exc:
        print(f"BATAL: tidak bisa membaca {args.env_file} ({type(exc).__name__}).")
        return 2

    if env.get("AYO_ENV", "").strip().lower() != "sandbox":
        print("BATAL: AYO_ENV bukan sandbox; skrip ini hanya untuk sandbox.")
        return 2

    key = env.get("AYO_API_KEY", "").strip()
    if not key:
        print("BATAL: AYO_API_KEY tidak ditemukan di env.")
        return 2

    client = httpx.Client(
        base_url=args.base_url,
        headers={"X-API-Key": key},
        timeout=60.0,
    )
    failures: list[str] = []

    if not wait_health(client):
        print("BATAL: /health tidak merespons 200.")
        return 2

    health = client.get("/health").json()
    print(f"[1] /health: status={health.get('status')} auth_ok={health.get('auth_ok')}")

    meta = client.get("/meta")
    if meta.status_code != 200:
        print(f"BATAL: /meta gagal status={meta.status_code}")
        return 2
    meta_body = meta.json()
    print(
        "[1b] /meta: env={} venue_id={} field_write_enabled={} fields_count={}".format(
            meta_body.get("env"),
            meta_body.get("venue_id"),
            meta_body.get("field_write_enabled"),
            meta_body.get("fields_count"),
        )
    )

    sync = client.post("/fields/sync", params={"detail": "true"})
    if sync.status_code != 200:
        print(f"BATAL: /fields/sync gagal status={sync.status_code}")
        return 2
    sync_body = sync.json()
    print(
        "[2] sync: total={} created={} updated={} deleted={} details={}".format(
            sync_body.get("total"),
            sync_body.get("created"),
            sync_body.get("updated"),
            sync_body.get("deleted"),
            sync_body.get("details"),
        )
    )

    listing = client.get("/fields", params={"detail": "true"})
    if listing.status_code != 200:
        print(f"BATAL: /fields gagal status={listing.status_code}")
        return 2
    fields = listing.json().get("fields", [])
    print(f"[3] daftar lapangan: {len(fields)} baris")
    for item in fields:
        print(
            "    field_id={} name={!r} base_price={} image_ids={}".format(
                item.get("field_id"),
                item.get("name"),
                item.get("base_price"),
                item.get("image_ids"),
            )
        )

    detail = client.get(f"/fields/{args.field}")
    if detail.status_code != 200:
        print(f"BATAL: detail field {args.field} status={detail.status_code}")
        return 2
    field = detail.json()["field"]
    before_prices = _prices(field.get("specific_prices"))
    before_images = field.get("image_ids") or []
    print(
        "[4] detail field {}: base_price={} strike_price={} "
        "specific_prices={} image_ids={}".format(
            args.field,
            field.get("base_price"),
            field.get("strike_price"),
            json.dumps(before_prices),
            before_images,
        )
    )

    body: dict[str, Any] = {
        "name": field.get("name"),
        "specific_prices": before_prices,
    }
    if before_images:
        body["image_ids"] = before_images
    update = client.patch(f"/fields/{args.field}", json=body)
    if update.status_code != 200:
        print(f"BATAL: update no-op gagal status={update.status_code} body={update.text[:300]}")
        return 2
    print(f"[5] update no-op: {update.json().get('action')} synced={update.json().get('synced')}")

    detail2 = client.get(f"/fields/{args.field}")
    if detail2.status_code != 200:
        print(f"BATAL: detail ulang field {args.field} status={detail2.status_code}")
        return 2
    field2 = detail2.json()["field"]
    after_prices = _prices(field2.get("specific_prices"))
    after_images = field2.get("image_ids") or []
    if after_prices != before_prices:
        failures.append("specific_prices berubah setelah update no-op")
    if after_images != before_images:
        failures.append("image_ids berubah setelah update no-op")
    print(
        "[6] baca balik: specific_prices={} image_ids={}".format(
            json.dumps(after_prices), after_images
        )
    )

    if args.create:
        name = f"UJI-MULTI-{int(time.time())}"
        created = client.post(
            "/fields",
            data={
                "name": name,
                "base_price": "150000",
                "duration_per_session": "60",
            },
            files=[
                ("images[0]", ("uji-1.png", PNG_1X1, "image/png")),
                ("images[1]", ("uji-2.png", PNG_1X1, "image/png")),
            ],
        )
        if created.status_code != 200:
            failures.append(f"create multi-gambar gagal status={created.status_code}")
            print(f"[7] create multi-gambar GAGAL: {created.text[:300]}")
        else:
            new_id = created.json().get("field_id")
            print(f"[7] create multi-gambar: field_id={new_id} name={name!r}")
            if new_id is not None:
                fresh = client.get(f"/fields/{new_id}")
                if fresh.status_code == 200:
                    images = fresh.json()["field"].get("image_ids") or []
                    print(f"    image_ids lapangan baru: {images}")
                    if len(images) < 2:
                        failures.append("lapangan baru tidak memuat 2 gambar")
                else:
                    failures.append(f"baca balik lapangan baru status={fresh.status_code}")

    if failures:
        print("HASIL: GAGAL")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("HASIL: LULUS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
