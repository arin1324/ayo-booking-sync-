"""Migrasi skema database ke bentuk ber-tenant (kesiapan SaaS).

Pemakaian::

    python -m app.migrate --check
    python -m app.migrate --apply

``--check`` hanya membaca dan menampilkan tabel lama yang belum memiliki
``tenant_id``. ``--apply`` menjalankan migrasi; file database dicadangkan lebih
dulu ke ``<db>.pre-tenant-<timestamp>.bak``.

Migrasi yang sama juga berjalan otomatis saat layanan start melalui
``db.init_schema`` (idempoten). Perintah manual ini berguna untuk memeriksa
atau menyiapkan lebih dulu sebelum restart. Tidak ada rahasia yang dicetak.
"""

from __future__ import annotations

import argparse

from . import db
from .config import ConfigError, load_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.migrate")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--check",
        action="store_true",
        help="tampilkan tabel lama yang perlu migrasi (hanya baca)",
    )
    group.add_argument(
        "--apply",
        action="store_true",
        help="jalankan migrasi (membuat cadangan otomatis)",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="path database (bawaan: dari konfigurasi AYO_DB_PATH)",
    )
    args = parser.parse_args(argv)

    if args.db_path:
        db_path = args.db_path
    else:
        try:
            cfg = load_config(require_api_key=False)
        except ConfigError as exc:
            print(f"ERROR config {exc}")
            return 1
        db_path = cfg.db_path

    conn = db.connect(db_path)
    try:
        if args.check:
            pending = db.pending_migrations(conn)
            if pending:
                print("PENDING " + ",".join(pending))
            else:
                print("OK tidak ada migrasi tertunda")
            return 0

        summary = db.migrate_legacy(conn)
        with conn:
            conn.executescript(db.SCHEMA)
        if summary["migrated"]:
            print(
                "OK migrasi tables="
                + ",".join(summary["migrated"])
                + f" backup={summary['backup']}"
            )
        else:
            print("OK tidak ada migrasi tertunda")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())