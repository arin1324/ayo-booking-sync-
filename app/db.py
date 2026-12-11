"""Koneksi SQLite, skema, transaksi, dan migrasi skema (SPECS §4).

Aturan: koneksi memakai mode WAL, dan skema hanya ditambah (kompatibel mundur).
Data booking tidak pernah dihapus; hanya ``removed_at`` yang diisi.

Sejak langkah kesiapan SaaS, **setiap tabel data membawa ``tenant_id``**.
Untuk saat ini hanya ada satu tenant (venue pemilik, ``tenant_id=1``), tetapi
pemisahan sudah ada di skema sehingga menambah venue baru tidak memerlukan
migrasi skema ulang. Migrasi database lama (tanpa ``tenant_id``) dijalankan
otomatis oleh :func:`init_schema` dengan membuat cadangan file lebih dulu.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")

# Tenant pertama dan bawaan = venue pemilik.
DEFAULT_TENANT_ID = 1

# --------------------------------------------------------------------------
# DDL per tabel (dipakai ulang oleh pembuatan skema baru DAN migrasi).
# Kolom ``tenant_id`` selalu di urutan pertama agar penyalinan saat migrasi
# cukup menambahkan nilai 1 di depan kolom lama.
# --------------------------------------------------------------------------

TENANTS_TABLE = """
CREATE TABLE IF NOT EXISTS tenants (
  tenant_id   INTEGER PRIMARY KEY,
  slug        TEXT    NOT NULL UNIQUE,
  name        TEXT    NOT NULL,
  venue_id    INTEGER NOT NULL DEFAULT 0,
  venue_code  TEXT    NOT NULL DEFAULT '',
  timezone    TEXT    NOT NULL DEFAULT 'Asia/Makassar',
  field_ids   TEXT    NOT NULL DEFAULT '',
  window_days INTEGER NOT NULL DEFAULT 30,
  active      INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT    NOT NULL,
  updated_at  TEXT    NOT NULL
);
"""

VENUE_CREDENTIALS_TABLE = """
CREATE TABLE IF NOT EXISTS venue_credentials (
  tenant_id        INTEGER PRIMARY KEY,
  source           TEXT    NOT NULL DEFAULT 'internal',
  mobile_token_enc TEXT,
  venue_code       TEXT    NOT NULL DEFAULT '',
  private_key_enc  TEXT,
  api_token_enc    TEXT,
  webhook_secret_enc TEXT,
  key_version      INTEGER NOT NULL DEFAULT 1,
  updated_at       TEXT    NOT NULL
);
"""

TENANT_API_KEYS_TABLE = """
CREATE TABLE IF NOT EXISTS tenant_api_keys (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id    INTEGER NOT NULL,
  key_prefix   TEXT    NOT NULL,
  key_hash     TEXT    NOT NULL UNIQUE,
  label        TEXT    NOT NULL DEFAULT '',
  created_at   TEXT    NOT NULL,
  last_used_at TEXT,
  revoked_at   TEXT
);
"""

FIELDS_TABLE = """
CREATE TABLE IF NOT EXISTS fields (
  tenant_id        INTEGER NOT NULL DEFAULT 1,
  field_id         INTEGER NOT NULL,
  name             TEXT    NOT NULL,
  sport            TEXT,
  session_duration INTEGER NOT NULL DEFAULT 60,
  open_time        TEXT    NOT NULL,
  close_time       TEXT    NOT NULL,
  updated_at       TEXT    NOT NULL,
  description      TEXT,
  base_price       INTEGER,
  strike_price     INTEGER,
  specific_prices  TEXT,
  holiday_prices   TEXT,
  special_notes    TEXT,
  is_active        INTEGER,
  is_duplicate     INTEGER,
  is_web           INTEGER,
  field_type       TEXT,
  field_mat_type   TEXT,
  sport_ids        TEXT,
  image_id         INTEGER,
  images           TEXT,
  image_ids        TEXT,
  deleted_at       TEXT,
  managed_at       TEXT,
  PRIMARY KEY (tenant_id, field_id)
);
"""

# Kolom manajemen lapangan yang ditambahkan setelah tabel ``fields`` sudah ada
# di produksi. Ditambahkan idempoten (ALTER TABLE ... ADD COLUMN) saat start;
# tidak pernah menghapus atau menimpa data lama.
FIELD_EXTRA_COLUMNS = {
    "description": "TEXT",
    "base_price": "INTEGER",
    "strike_price": "INTEGER",
    "specific_prices": "TEXT",
    "holiday_prices": "TEXT",
    "special_notes": "TEXT",
    "is_active": "INTEGER",
    "is_duplicate": "INTEGER",
    "is_web": "INTEGER",
    "field_type": "TEXT",
    "field_mat_type": "TEXT",
    "sport_ids": "TEXT",
    "image_id": "INTEGER",
    "images": "TEXT",
    "image_ids": "TEXT",
    "deleted_at": "TEXT",
    "managed_at": "TEXT",
}

OPERATION_TIMES_TABLE = """
CREATE TABLE IF NOT EXISTS operation_times (
  tenant_id  INTEGER NOT NULL DEFAULT 1,
  venue_id   INTEGER NOT NULL,
  regular    TEXT,
  specific   TEXT,
  updated_at TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, venue_id)
);
"""

BOOKINGS_TABLE = """
CREATE TABLE IF NOT EXISTS bookings (
  tenant_id      INTEGER NOT NULL DEFAULT 1,
  source         TEXT    NOT NULL,
  booking_id     INTEGER NOT NULL,
  booking_date   TEXT    NOT NULL,
  field_id       INTEGER NOT NULL,
  start_time     TEXT    NOT NULL,
  end_time       TEXT    NOT NULL,
  customer       TEXT    NOT NULL DEFAULT '',
  customer_id    INTEGER NOT NULL DEFAULT 0,
  status         TEXT    NOT NULL DEFAULT '',
  price          INTEGER NOT NULL DEFAULT 0,
  payment_method TEXT    NOT NULL DEFAULT '',
  payment_rule   TEXT    NOT NULL DEFAULT '',
  addons         TEXT    NOT NULL DEFAULT '',
  created_at     TEXT,
  raw            TEXT    NOT NULL,
  first_seen_at  TEXT    NOT NULL,
  updated_at     TEXT    NOT NULL,
  removed_at     TEXT,
  PRIMARY KEY (tenant_id, source, booking_id)
);
"""

EVENTS_TABLE = """
CREATE TABLE IF NOT EXISTS booking_events (
  tenant_id    INTEGER NOT NULL DEFAULT 1,
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  ts           TEXT    NOT NULL,
  event        TEXT    NOT NULL CHECK (event IN ('created','updated','removed','restored')),
  source       TEXT    NOT NULL,
  booking_id   INTEGER NOT NULL,
  booking_date TEXT    NOT NULL,
  field_id     INTEGER NOT NULL,
  start_time   TEXT    NOT NULL,
  end_time     TEXT    NOT NULL,
  customer     TEXT    NOT NULL DEFAULT '',
  status       TEXT    NOT NULL DEFAULT ''
);
"""

DATE_SYNC_TABLE = """
CREATE TABLE IF NOT EXISTS date_sync (
  tenant_id       INTEGER NOT NULL DEFAULT 1,
  booking_date    TEXT    NOT NULL,
  last_ok_at      TEXT,
  last_attempt_at TEXT,
  fail_count      INTEGER NOT NULL DEFAULT 0,
  last_error      TEXT    NOT NULL DEFAULT '',
  PRIMARY KEY (tenant_id, booking_date)
);
"""

STATE_TABLE = """
CREATE TABLE IF NOT EXISTS sync_state (
  tenant_id INTEGER NOT NULL DEFAULT 1,
  key       TEXT    NOT NULL,
  value     TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, key)
);
"""

# Jejak audit penulisan booking lewat Open API (create/cancel/replace).
# Kunci ``(tenant_id, source_ref)`` dipakai sebagai anti-dobel: ``source_ref``
# diisi dashboard sebagai id pesanan; bila sudah ada, endpoint tidak memanggil
# AYO lagi dan mengembalikan hasil tersimpan.
BOOKING_WRITES_TABLE = """
CREATE TABLE IF NOT EXISTS booking_writes (
  tenant_id      INTEGER NOT NULL DEFAULT 1,
  source_ref     TEXT    NOT NULL,
  action         TEXT    NOT NULL,
  order_detail_id INTEGER,
  booking_id     TEXT,
  field_id       INTEGER,
  booking_date   TEXT,
  start_time     TEXT,
  end_time       TEXT,
  customer       TEXT,
  status         TEXT,
  order_ref      TEXT,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  raw            TEXT NOT NULL,
  PRIMARY KEY (tenant_id, source_ref)
);
"""

# Kolom yang ditambahkan setelah tabel ada di produksi (idempoten).
BOOKING_WRITES_EXTRA_COLUMNS = {
    "order_ref": "TEXT",
}

# Jejak payment link single (M9). ``payment_link_id`` unik per tenant; baris
# menyimpan ringkasan aman (tanpa token/URL/telepon). ``source_ref`` dipakai
# untuk idempotensi bila dashboard mengirim id pesanan. Status diperbarui bila
# daftar link dari AYO menyebutkan ID yang sama.
PAYMENT_LINKS_TABLE = """
CREATE TABLE IF NOT EXISTS payment_links (
  tenant_id           INTEGER NOT NULL DEFAULT 1,
  payment_link_id     INTEGER NOT NULL,
  reservation_time_id INTEGER,
  order_detail_id     INTEGER,
  source_ref          TEXT,
  amount              INTEGER,
  expired_in          INTEGER,
  status              TEXT    NOT NULL DEFAULT 'PENDING',
  expired_date        TEXT,
  booking_date        TEXT,
  created_at          TEXT    NOT NULL,
  updated_at          TEXT    NOT NULL,
  raw                 TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, payment_link_id)
);
"""

# Peta payment link multiple <-> slot reservasi (M9). Satu link bisa mencakup
# banyak slot (satu link untuk beberapa sesi). Dipakai untuk anti-dobel per
# slot dan untuk menemukan link dari sebuah reservation_time_id. Tidak menyimpan
# data pelanggan.
PAYMENT_LINK_SLOTS_TABLE = """
CREATE TABLE IF NOT EXISTS payment_link_slots (
  tenant_id           INTEGER NOT NULL DEFAULT 1,
  payment_link_id     INTEGER NOT NULL,
  reservation_time_id INTEGER NOT NULL,
  reservation_id      INTEGER,
  field_id            INTEGER,
  amount              INTEGER,
  total_tax           INTEGER,
  created_at          TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, payment_link_id, reservation_time_id)
);
"""

CUSTOMERS_TABLE = """
CREATE TABLE IF NOT EXISTS customers (
  tenant_id               INTEGER NOT NULL DEFAULT 1,
  customer_id             INTEGER NOT NULL,
  name                    TEXT    NOT NULL DEFAULT '',
  first_name              TEXT    NOT NULL DEFAULT '',
  username                TEXT    NOT NULL DEFAULT '',
  email                   TEXT    NOT NULL DEFAULT '',
  phone                   TEXT    NOT NULL DEFAULT '',
  latest_booking_date     TEXT,
  total_booking_success   INTEGER NOT NULL DEFAULT 0,
  total_booking_cancelled INTEGER NOT NULL DEFAULT 0,
  is_deleted_account      INTEGER NOT NULL DEFAULT 0,
  deleted_date            TEXT,
  raw                     TEXT    NOT NULL,
  first_seen_at           TEXT    NOT NULL,
  updated_at              TEXT    NOT NULL,
  missed_syncs            INTEGER NOT NULL DEFAULT 0,
  removed_at              TEXT,
  PRIMARY KEY (tenant_id, customer_id)
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_bookings_tenant_date_field
  ON bookings (tenant_id, booking_date, field_id);
CREATE INDEX IF NOT EXISTS idx_bookings_tenant_customer
  ON bookings (tenant_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_events_tenant_ts
  ON booking_events (tenant_id, ts);
CREATE INDEX IF NOT EXISTS idx_events_tenant_id
  ON booking_events (tenant_id, id);
CREATE INDEX IF NOT EXISTS idx_customers_tenant_name
  ON customers (tenant_id, name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_fields_tenant
  ON fields (tenant_id, field_id);
CREATE INDEX IF NOT EXISTS idx_date_sync_tenant
  ON date_sync (tenant_id, booking_date);
CREATE INDEX IF NOT EXISTS idx_api_keys_prefix
  ON tenant_api_keys (key_prefix);
CREATE INDEX IF NOT EXISTS idx_api_keys_tenant
  ON tenant_api_keys (tenant_id);
CREATE INDEX IF NOT EXISTS idx_crm_interactions_tenant_customer
  ON crm_interactions (tenant_id, customer_key, interaction_id);
CREATE INDEX IF NOT EXISTS idx_crm_interactions_tenant_campaign
  ON crm_interactions (tenant_id, campaign_id);
CREATE INDEX IF NOT EXISTS idx_crm_targets_tenant_campaign
  ON crm_campaign_targets (tenant_id, campaign_id);
CREATE INDEX IF NOT EXISTS idx_crm_alias_tenant_canonical
  ON crm_customer_alias (tenant_id, canonical_key);
CREATE INDEX IF NOT EXISTS idx_payment_links_tenant_reservation
  ON payment_links (tenant_id, reservation_time_id);
CREATE INDEX IF NOT EXISTS idx_payment_links_tenant_source
  ON payment_links (tenant_id, source_ref);
CREATE INDEX IF NOT EXISTS idx_payment_link_slots_tenant_reservation
  ON payment_link_slots (tenant_id, reservation_time_id);
CREATE INDEX IF NOT EXISTS idx_payment_link_slots_tenant_link
  ON payment_link_slots (tenant_id, payment_link_id);
"""


# --------------------------------------------------------------------------
# CRM lokal (fase P2). Tidak mengubah tabel bookings/customers.
# --------------------------------------------------------------------------

CRM_CAMPAIGNS_TABLE = """
CREATE TABLE IF NOT EXISTS crm_campaigns (
  campaign_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id        INTEGER NOT NULL DEFAULT 1,
  name             TEXT    NOT NULL,
  segment          TEXT    NOT NULL,
  period           TEXT    NOT NULL DEFAULT '30d',
  message_template TEXT    NOT NULL DEFAULT '',
  note             TEXT    NOT NULL DEFAULT '',
  status           TEXT    NOT NULL DEFAULT 'draft',
  created_at       TEXT    NOT NULL,
  updated_at       TEXT    NOT NULL
);
"""

CRM_CAMPAIGN_TARGETS_TABLE = """
CREATE TABLE IF NOT EXISTS crm_campaign_targets (
  tenant_id     INTEGER NOT NULL DEFAULT 1,
  campaign_id   INTEGER NOT NULL,
  customer_key  TEXT    NOT NULL,
  snapshot_json TEXT    NOT NULL DEFAULT '{}',
  created_at    TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, campaign_id, customer_key)
);
"""

CRM_INTERACTIONS_TABLE = """
CREATE TABLE IF NOT EXISTS crm_interactions (
  interaction_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id        INTEGER NOT NULL DEFAULT 1,
  customer_key     TEXT    NOT NULL,
  campaign_id      INTEGER,
  kind             TEXT    NOT NULL,
  follow_up_status TEXT    NOT NULL,
  note             TEXT    NOT NULL DEFAULT '',
  next_follow_up_date TEXT,
  actor            TEXT    NOT NULL DEFAULT '',
  created_at       TEXT    NOT NULL
);
"""

CRM_CUSTOMER_ALIAS_TABLE = """
CREATE TABLE IF NOT EXISTS crm_customer_alias (
  tenant_id     INTEGER NOT NULL DEFAULT 1,
  canonical_key TEXT    NOT NULL,
  alias_key     TEXT    NOT NULL,
  name_override TEXT,
  created_at    TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, alias_key)
);
"""


SCHEMA = (
    TENANTS_TABLE
    + VENUE_CREDENTIALS_TABLE
    + TENANT_API_KEYS_TABLE
    + FIELDS_TABLE
    + OPERATION_TIMES_TABLE
    + BOOKINGS_TABLE
    + EVENTS_TABLE
    + DATE_SYNC_TABLE
    + STATE_TABLE
    + CUSTOMERS_TABLE
    + BOOKING_WRITES_TABLE
    + PAYMENT_LINKS_TABLE
    + PAYMENT_LINK_SLOTS_TABLE
    + CRM_CAMPAIGNS_TABLE
    + CRM_CAMPAIGN_TARGETS_TABLE
    + CRM_INTERACTIONS_TABLE
    + CRM_CUSTOMER_ALIAS_TABLE
    + INDEXES
)

# Tabel lama yang perlu di-rebuild saat migrasi (PK berubah menjadi ber-tenant).
_TABLE_DDL: dict[str, str] = {
    "fields": FIELDS_TABLE,
    "bookings": BOOKINGS_TABLE,
    "booking_events": EVENTS_TABLE,
    "date_sync": DATE_SYNC_TABLE,
    "sync_state": STATE_TABLE,
    "customers": CUSTOMERS_TABLE,
}


def connect(path: str) -> sqlite3.Connection:
    """Buka koneksi SQLite dengan pragma yang ditetapkan SPECS §4.

    ``check_same_thread=False`` dipakai karena pekerjaan SQLite dipindahkan ke
    thread lain lewat :func:`run_blocking` agar event loop tidak terblokir.
    Akses ke satu koneksi yang sama dijaga kunci eksplisit (``run_blocking``)
    sehingga tidak ada dua thread memakai koneksi yang sama bersamaan.
    """
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    # Tuning mesin (server 4 vCPU / RAM longgar, 12 Des 2026). Nilai dijaga
    # hemat karena VPS ini dipakai bersama aplikasi lain:
    # - cache_size per KONEKSI dan koneksi itu per-thread, jadi jangan besar;
    # - mmap_size adalah page cache berkas oleh OS (bisa dibuang OS kapan saja),
    #   jadi aman dipakai lebih besar.
    conn.execute("PRAGMA cache_size=-4096")  # ±4 MB page cache per koneksi
    conn.execute("PRAGMA mmap_size=67108864")  # 64 MB memory-map baca
    conn.execute("PRAGMA temp_store=MEMORY")  # tabel sementara di RAM
    return conn


# --------------------------------------------------------------------------
# Migrasi skema lama -> ber-tenant
# --------------------------------------------------------------------------


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def _ensure_columns(
    conn: sqlite3.Connection, table: str, columns: dict[str, str]
) -> None:
    """Tambahkan kolom yang belum ada (idempoten; tidak menghapus data)."""
    existing = set(_columns(conn, table))
    for name, sql_type in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")


def pending_migrations(conn: sqlite3.Connection) -> list[str]:
    """Daftar tabel lama yang belum memiliki kolom ``tenant_id`` (hanya baca)."""
    pending: list[str] = []
    for name in _TABLE_DDL:
        cols = _columns(conn, name)
        if cols and "tenant_id" not in cols:
            pending.append(name)
    return pending


def _db_file(conn: sqlite3.Connection) -> str:
    try:
        for row in conn.execute("PRAGMA database_list"):
            if row[1] == "main":
                return str(row[2] or "")
    except sqlite3.Error:
        pass
    return ""


def _backup_before_migration(conn: sqlite3.Connection) -> str | None:
    """Salin database ke ``<file>.pre-tenant-<ts>.bak`` sebelum rebuild.

    Cadangan memakai API backup SQLite sehingga konsisten walau mode WAL.
    Mengembalikan path cadangan, atau ``None`` untuk database in-memory.
    """
    path = _db_file(conn)
    if not path or not os.path.exists(path):
        return None
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    dest_path = f"{path}.pre-tenant-{stamp}.bak"
    dest = sqlite3.connect(dest_path)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    return dest_path


def _rebuild_table(conn: sqlite3.Connection, name: str) -> None:
    """Bangun ulang satu tabel ke skema ber-tenant, pertahankan semua baris.

    Data lama diberi ``tenant_id = 1``. Kunci utama baru menyertakan
    ``tenant_id`` sehingga dua venue boleh punya ID yang sama.
    """
    ddl = _TABLE_DDL[name]
    tmp = f"{name}__tenant_new"
    conn.execute(f"DROP TABLE IF EXISTS {tmp}")
    conn.execute(
        ddl.replace(
            f"CREATE TABLE IF NOT EXISTS {name}", f"CREATE TABLE {tmp}", 1
        )
    )
    old_cols = _columns(conn, name)
    target = ", ".join(["tenant_id", *old_cols])
    source = ", ".join(["1", *old_cols])
    conn.execute(f"INSERT INTO {tmp} ({target}) SELECT {source} FROM {name}")
    conn.execute(f"DROP TABLE {name}")
    conn.execute(f"ALTER TABLE {tmp} RENAME TO {name}")


def _seed_default_tenant(conn: sqlite3.Connection) -> None:
    """Pastikan tenant 1 ada bila migrasi menyalin data lama."""
    conn.execute(
        "INSERT OR IGNORE INTO tenants "
        "(tenant_id, slug, name, venue_id, venue_code, timezone, field_ids, "
        " window_days, active, created_at, updated_at) "
        "VALUES (1, 'default', 'Venue', 0, '', 'Asia/Makassar', '', 30, 1, ?, ?)",
        ("1970-01-01T00:00:00Z", "1970-01-01T00:00:00Z"),
    )


def migrate_legacy(conn: sqlite3.Connection) -> dict[str, Any]:
    """Migrasikan tabel lama ke skema ber-tenant. Idempoten.

    Mengembalikan ringkasan ``{"backup": path|None, "migrated": [tabel...]}``.
    Bila tidak ada yang perlu dimigrasikan, tidak ada cadangan yang dibuat.
    """
    with conn:
        conn.execute(TENANTS_TABLE)
        conn.execute(VENUE_CREDENTIALS_TABLE)
    pending = pending_migrations(conn)
    if not pending:
        return {"backup": None, "migrated": []}
    backup = _backup_before_migration(conn)
    with conn:
        for name in pending:
            _rebuild_table(conn, name)
        _seed_default_tenant(conn)
    return {"backup": backup, "migrated": pending}


def init_schema(conn: sqlite3.Connection) -> None:
    """Buat seluruh tabel dan indeks bila belum ada (idempoten).

    Database lama (tanpa ``tenant_id``) dimigrasikan lebih dulu, dengan
    cadangan file otomatis, sebelum indeks ber-tenant dibuat.
    """
    migrate_legacy(conn)
    with conn:
        conn.executescript(SCHEMA)
        # DB lama: tambahkan kolom manajemen lapangan bila belum ada.
        _ensure_columns(conn, "fields", FIELD_EXTRA_COLUMNS)
        # DB lama: tambahkan kolom order_ref pada audit booking bila belum ada.
        _ensure_columns(conn, "booking_writes", BOOKING_WRITES_EXTRA_COLUMNS)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_booking_writes_tenant_order "
            "ON booking_writes (tenant_id, order_ref)"
        )


def init_fields_schema(conn: sqlite3.Connection) -> None:
    """Buat tabel ``fields`` saja (dipakai database kelola lapangan terpisah).

    Saat sandbox memakai berkas database sendiri (``AYO_AVM_DB_PATH``), hanya
    tabel ``fields`` yang dibutuhkan; tabel booking/pelanggan tetap di database
    utama. Idempoten dan tidak menghapus data.
    """
    with conn:
        conn.execute(FIELDS_TABLE)
        conn.execute(OPERATION_TIMES_TABLE)
        _ensure_columns(conn, "fields", FIELD_EXTRA_COLUMNS)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_fields_tenant "
            "ON fields (tenant_id, field_id)"
        )


# --------------------------------------------------------------------------
# Tenant & state
# --------------------------------------------------------------------------


def ensure_tenant(
    conn: sqlite3.Connection,
    *,
    tenant_id: int,
    slug: str,
    name: str,
    venue_id: int,
    venue_code: str,
    timezone: str,
    field_ids: str,
    window_days: int,
    ts: str,
) -> None:
    """Buat/perbarui satu baris tenant (dipakai saat start aplikasi)."""
    with conn:
        conn.execute(
            """
            INSERT INTO tenants
                (tenant_id, slug, name, venue_id, venue_code, timezone,
                 field_ids, window_days, active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(tenant_id) DO UPDATE SET
                slug = excluded.slug,
                name = excluded.name,
                venue_id = excluded.venue_id,
                venue_code = excluded.venue_code,
                timezone = excluded.timezone,
                field_ids = excluded.field_ids,
                window_days = excluded.window_days,
                updated_at = excluded.updated_at
            """,
            (
                tenant_id,
                slug,
                name,
                venue_id,
                venue_code,
                timezone,
                field_ids,
                window_days,
                ts,
                ts,
            ),
        )


def get_state(
    conn: sqlite3.Connection,
    key: str,
    default: str | None = None,
    *,
    tenant_id: int = DEFAULT_TENANT_ID,
) -> str | None:
    row = conn.execute(
        "SELECT value FROM sync_state WHERE tenant_id = ? AND key = ?",
        (tenant_id, key),
    ).fetchone()
    return row["value"] if row is not None else default


def set_state(
    conn: sqlite3.Connection,
    key: str,
    value: str,
    *,
    tenant_id: int = DEFAULT_TENANT_ID,
) -> None:
    """Tulis satu state. Commit sendiri bila tidak berada dalam transaksi.

    Tanpa commit, transaksi implisit sqlite3 tertahan dan memegang write lock
    (gejala: ``database is locked`` pada penulis lain). Bila pemanggil sudah
    membuka transaksi (``with conn:``), biarkan pemanggil yang commit.
    """
    sql = (
        "INSERT INTO sync_state (tenant_id, key, value) VALUES (?, ?, ?) "
        "ON CONFLICT(tenant_id, key) DO UPDATE SET value = excluded.value"
    )
    params = (tenant_id, key, value)
    if conn.in_transaction:
        conn.execute(sql, params)
    else:
        with conn:
            conn.execute(sql, params)


class Database:
    """Penyedia koneksi per-thread.

    Endpoint FastAPI sinkron berjalan di threadpool, sedangkan scheduler
    berjalan di thread event loop. Tiap thread memakai koneksinya sendiri agar
    aman; SQLite mode WAL melayani banyak pembaca dan satu penulis.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        self._local = threading.local()

    def conn(self) -> sqlite3.Connection:
        existing = getattr(self._local, "conn", None)
        if existing is None:
            existing = connect(self.path)
            self._local.conn = existing
        return existing

    def close(self) -> None:
        existing = getattr(self._local, "conn", None)
        if existing is not None:
            existing.close()
            self._local.conn = None


async def run_blocking(
    func: Callable[..., T],
    /,
    *args: Any,
    lock: threading.Lock | None = None,
    **kwargs: Any,
) -> T:
    """Jalankan fungsi SQLite sinkron di thread lain agar event loop bebas.

    Dipakai oleh endpoint async dan scheduler (SPECS §8). Bila ``lock``
    diberikan, kunci itu dipegang selama fungsi berjalan sehingga satu koneksi
    bersama tidak dipakai dua thread sekaligus.
    """
    if lock is None:
        return await asyncio.to_thread(func, *args, **kwargs)

    def work() -> T:
        with lock:
            return func(*args, **kwargs)

    return await asyncio.to_thread(work)