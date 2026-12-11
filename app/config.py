"""Pembacaan dan validasi konfigurasi dari environment.

Aplikasi wajib gagal start dengan pesan jelas bila nilai wajib kosong atau
tidak valid (SPECS §2). Rahasia tidak pernah ditulis ke log atau pesan error.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DEFAULT_BASE_URL = "https://api-new.ayo.co.id/api/v2/venue_booking/path"
DEFAULT_FIELD_IDS = (10479, 10480, 10481, 10482, 10483, 10484)

# Penanda lingkungan tunggal (AYO_ENV) dan host Open API resmi AYO
# (docs/AYO_API_DOC.md). Nilai host hanya ditulis di sini; dapat ditimpa lewat
# AYO_BASE_URL. Tidak ada percabangan sandbox/production di logika bisnis.
AYO_ENVS = ("sandbox", "production")
OPENAPI_HOSTS = {
    "sandbox": "https://sandbox.ayodev.xyz/api/v2/third-party",
    "production": "https://api.ayo.co.id/api/v2/third-party",
}

# Host aplikasi internal AVM (venue-owner) per lingkungan — bukan Open API.
# Diturunkan dari AYO_ENV; dapat ditimpa lewat AYO_AVM_BASE_URL hanya bila perlu.
AVM_HOSTS = {
    "sandbox": "https://beta-1.ayodev.xyz",
    "production": "https://api-new.ayo.co.id",
}

# Halaman pembayaran AYO (venue-payment-link). AYO kadang hanya mengirim
# ``random_token`` tanpa ``url`` (terverifikasi sandbox 8 Des 2026: link
# 1951515). Bila demikian, layanan menyusun URL dari akar ini + token.
# Production belum dikonfirmasi AYO, jadi sengaja kosong: tanpa nilai,
# layanan tidak menyusun URL dan tidak menebak. Dapat ditimpa lewat
# AYO_PAYMENT_LINK_BASE.
PAYMENT_LINK_HOSTS = {
    "sandbox": "https://beta-4.ayodev.xyz/venue-payment-link",
    "production": "",
}

# Berkas token sesi AVM per lingkungan. Sandbox memakai berkas terpisah agar
# token uji tidak pernah terpakai di production. Production memakai token
# kalender yang sama (dikonfirmasi pemilik 2026-12-01), jadi tidak perlu berkas
# tambahan; bila AYO_TOKEN_FILE diubah, token AVM production ikut. Dapat
# ditimpa lewat AYO_AVM_TOKEN_FILE.
AVM_TOKEN_FILES = {
    "sandbox": "/etc/ayo-sync/avm_mobile_token.sandbox",
    "production": "/etc/ayo-sync/mobile_token",
}

# Berkas database per lingkungan. Dipakai sebagai bawaan AYO_DB_PATH agar
# memilih AYO_ENV otomatis memilih database yang benar. Dapat ditimpa lewat
# AYO_DB_PATH.
DB_PATHS = {
    "sandbox": "/var/lib/ayo-sync/sandbox.db",
    "production": "/var/lib/ayo-sync/bookings.db",
}

# Catatan: tabel ``fields`` memakai database serve (AYO_SERVE_DB_PATH), sama
# seperti production. Dengan begitu sync kalender (yang menulis ``field_name``)
# memperbarui ``/fields`` dan ``/schedule`` sekaligus. Bila suatu saat perlu
# memisahkan, gunakan AYO_AVM_DB_PATH.

# Venue AVM (numerik) per lingkungan. Berbeda dari venue kalender AYO
# (AYO_VENUE_ID, selalu venue nyata milik pemilik). Dapat ditimpa lewat
# AYO_AVM_VENUE_ID. Sandbox memakai venue uji 1330.
AVM_VENUE_IDS = {
    "sandbox": 1330,
    "production": 3749,
}

# ID akun pemilik (parameter ``user_id`` pada panggilan AVM internal) per
# lingkungan. Bukan rahasia; dapat ditimpa lewat AYO_USER_ID. Sandbox dan
# production berbeda karena akun uji dan akun nyata berbeda.
USER_IDS = {
    "sandbox": 321105,
    "production": 1506075,
}

# Akar repo (untuk menemukan .env / .env.<AYO_ENV> pada mode dev/CLI).
REPO_DIR = Path(__file__).resolve().parent.parent


class ConfigError(RuntimeError):
    """Konfigurasi tidak valid; aplikasi dilarang start."""


@dataclass(frozen=True)
class Config:
    """Konfigurasi layanan. Hanya nilai yang dipakai sampai M4."""

    # Endpoint kalender lama (env: AYO_CALENDAR_BASE_URL).
    base_url: str
    venue_id: int
    field_ids: tuple[int, ...]
    tz: str
    token_file: str
    db_path: str
    api_key: str
    window_days: int
    http_timeout: float
    free_statuses: tuple[str, ...]
    poll_yesterday: int
    poll_near: int
    poll_mid: int
    poll_far: int
    event_retention_days: int
    avail_fetch_timeout: float
    avail_max_age: int
    avail_min_retry: int
    avail_stale_limit: int
    expose_customer: bool
    expose_customer_contact: bool
    customer_enabled: bool
    api_rate_limit: int
    api_rate_window: int
    bind_host: str
    bind_port: int
    log_level: str
    # --- Kerangka integrasi AYO Open API ---
    # Field di bawah hanya dibaca dari environment; belum ada percabangan
    # sandbox/production di logika bisnis (seluruh keputusan ada di modul ini).
    env: str = "sandbox"
    venue_code: str = ""
    private_key: str = ""
    api_token: str = ""
    # Pengaman tambahan endpoint tulis (create/cancel). Bawaan mati.
    write_enabled: bool = False
    # Webhook Notify Booking (masuk dari AYO). Bawaan mati.
    webhook_enabled: bool = False
    webhook_auth: str = "signature"
    webhook_secret: str = ""
    webhook_max_body_bytes: int = 65536
    webhook_rate_limit: int = 120
    webhook_rate_window: int = 60
    # Host AYO Open API (env: AYO_BASE_URL); diturunkan dari AYO_ENV.
    openapi_base_url: str = ""
    # --- Kelola lapangan via AVM internal (venue-owner/venue-field) ---
    # Host diturunkan dari AYO_ENV (lihat AVM_HOSTS); dapat ditimpa lewat
    # AYO_AVM_BASE_URL. Berisi akar host, tanpa path.
    avm_base_url: str = ""
    # Akar URL halaman pembayaran AYO (lihat PAYMENT_LINK_HOSTS). Dipakai
    # hanya bila AYO tidak mengirim ``url``. Boleh kosong (production belum
    # dikonfirmasi) — berarti layanan tidak menyusun URL.
    payment_link_base: str = ""
    # Berkas token sesi AVM (mobile_token). Dipisah per lingkungan.
    avm_token_file: str = ""
    # Berkas database untuk tabel ``fields``. Di production sama dengan
    # ``db_path`` (lapangan nyata dipakai ketersediaan/jadwal); di sandbox
    # memakai berkas terpisah agar data venue uji tidak mencampur database
    # produksi. Dapat ditimpa lewat AYO_AVM_DB_PATH.
    avm_db_path: str = ""
    # DB serve (dibaca/ditulis dashboard) dan DB tujuan sync kalender
    # produksi. Bisa sama (production) atau berbeda (sandbox).
    serve_db_path: str = ""
    production_db_path: str = ""
    # Host kalender AVM sandbox (dipakai mode sandbox sebagai sumber tampilan).
    sandbox_calendar_base_url: str = ""
    # Venue AVM (numerik), diturunkan dari AYO_ENV (lihat AVM_VENUE_IDS).
    # Bisa berbeda dari venue kalender (AYO_VENUE_ID).
    avm_venue_id: int = 0
    # ID akun pemilik untuk parameter ``user_id`` pada panggilan AVM internal
    # (baca kalender/field-list). Diturunkan dari AYO_ENV (lihat USER_IDS);
    # dapat ditimpa lewat AYO_USER_ID. Bukan rahasia.
    user_id: int = 0
    # Pengaman endpoint tulis lapangan. Bawaan mati.
    avm_write_enabled: bool = False
    # Pengaman terpisah untuk tulis jadwal operasional venue (Atur hari & jam).
    avm_schedule_write_enabled: bool = False
    # Pengaman ganda: tulis AVM di production wajib disetujui eksplisit.
    avm_allow_production: bool = False
    # Timeout khusus tulis AVM (create/update/hapus lapangan, jadwal). Create
    # dengan gambar + harga bisa lebih lambat dari sekadar baca.
    avm_write_timeout: float = 30.0
    # Selang penyegaran cache jadwal operasional venue (detik). Jadwal jarang
    # berubah: satu request AYO per selang, bukan per request API.
    operation_times_poll: int = 21600
    # Basis URL aset gambar AYO. ``images[].image`` dari AYO adalah path
    # relatif; layanan melengkapinya jadi ``url`` penuh (``assets/...`` adalah
    # aset bawaan aplikasi AYO, bukan file server).
    image_base_url: str = "https://asset.ayo.co.id"
    # --- Payment link single via endpoint internal AYO (M9) ---
    # Penulisan payment link terpisah dari tulis lapangan/booking dan bawaan
    # mati. Endpoint baca tetap tersedia selama token AVM terisi.
    payment_write_enabled: bool = False
    # Pengaman ganda production: tulis payment link wajib disetujui eksplisit.
    payment_allow_production: bool = False
    # --- Kesiapan multi-tenant (SaaS) ---
    # Venue pemilik = tenant 1. Nilai ini hanya dipakai untuk menandai baris
    # data milik venue ini; menambah venue lain nanti tidak mengubah kode.
    tenant_id: int = 1
    # Batas jumlah pekerja threadpool untuk endpoint sinkron (SQLite baca).
    # Koneksi SQLite dibuat per-thread, jadi naikkan hanya bila CPU menganggur.
    api_threads: int = 24
    # Berkas master key untuk enkripsi kredensial per-tenant (Langkah 2b).
    # Hanya path, bukan rahasia; nilainya dibaca modul ``secretbox``.
    master_key_file: str = "/etc/ayo-sync/master.key"
    # --- Pemilih sumber (internal sekarang, Open API resmi menyusul) ---
    # Nilai hanya dibaca di modul ini; logika bisnis tidak bercabang.
    calendar_source: str = "internal"
    customer_source: str = "internal"
    # --- Daftar pelanggan internal (SPECS §3.6, M6) ---
    customer_base_url: str = "https://gateway.ayo.co.id/api/v1/venue-owner"
    customer_owner_user_id: int = 0
    customer_venue_id: int = 0
    # Token pelanggan = ``mobile_token`` yang sama dengan kalender internal
    # (dikonfirmasi pemilik 2026-11-28). Boleh diarahkan ke berkas lain.
    customer_token_file: str = "/etc/ayo-sync/mobile_token"
    customer_signature_key_file: str = "/etc/ayo-sync/customer_private_key"
    customer_page_size: int = 10
    customer_full_poll: int = 21600
    customer_light_poll: int = 900
    # --- CRM pelanggan (docs/API_CRM.md, kontrak ``crm-6``) ---
    # Endpoint /crm/* membaca data lokal. Fitur tulis (interaksi/kampanye)
    # belum ada dan tetap mati sampai fase P2.
    crm_enabled: bool = True
    crm_write_enabled: bool = False
    crm_inactive_days: int = 30
    crm_decline_ratio: float = 0.5
    crm_decline_min_previous_visits: int = 2
    crm_change_pct: float = 25.0
    crm_regular_min_visits: int = 4
    crm_high_value_percentile: float = 90.0
    crm_habit_method: str = "median"
    crm_habit_visit_threshold: float = 4.0
    crm_habit_duration_threshold: float = 120.0
    crm_price_known_min: int = 2
    crm_alias_enabled: bool = True
    crm_alias_min_score: float = 0.7


def _as_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"{name} harus bilangan bulat.") from None


def _as_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        raise ConfigError(f"{name} harus bilangan.") from None


def _as_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} harus bernilai true/false.")


def _as_int_tuple(
    env: Mapping[str, str], name: str, default: tuple[int, ...]
) -> tuple[int, ...]:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    values: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            values.append(int(part))
        except ValueError:
            raise ConfigError(
                f"{name} harus daftar bilangan bulat dipisahkan koma."
            ) from None
    return tuple(values)


def _parse_env_file(path: Path) -> dict[str, str]:
    """Parser .env sederhana (tanpa dependency baru).

    Mendukung baris ``KEY=VALUE``, komentar ``#``, awalan ``export``, dan kutip
    tunggal/ganda. Baris tanpa tanda ``=`` diabaikan.
    """
    data: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return data
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            data[key] = value
    return data


def read_env_files(base_dir: Path | None = None) -> dict[str, str]:
    """Gabungkan nilai dari ``.env`` dan ``.env.<AYO_ENV>``.

    Presedensi (yang belakangan menang): ``.env.<AYO_ENV>`` (template/bawaan) →
    ``.env`` (berkas aktif yang diisi pemilik) → environment proses. Dengan
    begitu nilai kosong di template tidak pernah menimpa kredensial asli di
    ``.env``, dan ``/etc/ayo-sync/env`` dari systemd tetap menang.
    """
    root = base_dir or REPO_DIR
    active = _parse_env_file(root / ".env")
    env_name = (
        os.environ.get("AYO_ENV") or active.get("AYO_ENV") or "sandbox"
    ).strip().lower()
    merged = _parse_env_file(root / f".env.{env_name}")
    merged.update(active)
    merged.update(os.environ)
    return merged


def _resolve_base_urls(e: Mapping[str, str], env_name: str) -> tuple[str, str]:
    """Kembalikan ``(base_url_kalender, openapi_base_url)``.

    - Kalender (integrasi lama) memakai ``AYO_CALENDAR_BASE_URL``; default tetap
      ``DEFAULT_BASE_URL`` agar layanan yang berjalan tidak berubah.
    - Open API memakai ``AYO_BASE_URL`` (dapat diarahkan ke mock saat test);
      default diturunkan dari ``AYO_ENV``.
    - Kompatibilitas mundur: bila ``AYO_CALENDAR_BASE_URL`` kosong dan
      ``AYO_BASE_URL`` diisi dengan endpoint kalender lama (path memuat
      ``venue_booking``), nilai itu dipakai sebagai endpoint kalender — bukan
      Open API.
    """
    base_raw = (e.get("AYO_BASE_URL") or "").strip()
    calendar_raw = (e.get("AYO_CALENDAR_BASE_URL") or "").strip()

    legacy_calendar = bool(base_raw) and "venue_booking" in base_raw
    if not calendar_raw and legacy_calendar:
        calendar_raw = base_raw
    calendar = calendar_raw or DEFAULT_BASE_URL

    openapi = base_raw if (base_raw and not legacy_calendar) else OPENAPI_HOSTS[env_name]
    return calendar, openapi.rstrip("/")


def _mask(value: str) -> str:
    """Samarkan rahasia untuk log (tidak pernah menampilkan nilai penuh)."""
    if not value:
        return "(kosong)"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def mode_banner(cfg: Config) -> str:
    """Baris log penanda mode aktif (wajib muncul saat start)."""
    return f"[AYO] Berjalan dalam mode: {cfg.env.upper()} (base_url={cfg.openapi_base_url})"


def calendar_banner(cfg: Config) -> str:
    """Baris log endpoint kalender yang benar-benar dipakai layanan saat ini."""
    return f"[AYO] Endpoint kalender aktif: {cfg.base_url}"


def openapi_banner(cfg: Config) -> str:
    """Baris log ringkas kredensial Open API (rahasia disamarkan)."""
    return (
        f"[AYO] Open API venue_code={cfg.venue_code or '(kosong)'} "
        f"private_key={_mask(cfg.private_key)} api_token={_mask(cfg.api_token)}"
    )


def avm_banner(cfg: Config) -> str:
    """Baris log penanda AVM aktif (token TIDAK pernah ditampilkan)."""
    if not cfg.avm_write_enabled:
        return f"[AVM] kelola lapangan: MATI (env={cfg.env})"
    return (
        f"[AVM] kelola lapangan: AKTIF env={cfg.env.upper()} "
        f"host={cfg.avm_base_url} venue={cfg.avm_venue_id} "
        f"token_file={cfg.avm_token_file} db={cfg.avm_db_path or cfg.db_path}"
    )


def payment_banner(cfg: Config) -> str:
    """Baris log penanda payment link (token TIDAK pernah ditampilkan)."""
    if not cfg.payment_write_enabled:
        return f"[PAYMENT] tulis payment link: MATI (env={cfg.env})"
    return (
        f"[PAYMENT] tulis payment link: AKTIF env={cfg.env.upper()} "
        f"host={cfg.avm_base_url} venue={cfg.avm_venue_id}"
    )


def load_config(
    env: Mapping[str, str] | None = None,
    *,
    require_api_key: bool = True,
    load_env_files: bool = False,
    env_files_dir: Path | None = None,
) -> Config:
    """Baca konfigurasi dari environment. Gagal tertutup bila tidak valid.

    ``require_api_key=False`` dipakai oleh CLI ``--once`` yang tidak melayani
    API HTTP, sehingga tidak memerlukan ``AYO_API_KEY``.

    ``load_env_files=True`` hanya dipakai mode dev/CLI (membaca ``.env`` dan
    ``.env.<AYO_ENV>``); layanan systemd memakai environment nyata
    (``EnvironmentFile=/etc/ayo-sync/env``) dan tidak membaca ``.env``.
    Berkas ``.env`` (aktif) menang atas ``.env.<AYO_ENV>`` (template).
    """
    if env is not None:
        e: Mapping[str, str] = env
    elif load_env_files:
        e = read_env_files(env_files_dir)
    else:
        e = os.environ

    env_name = (e.get("AYO_ENV") or "sandbox").strip().lower()
    if env_name not in AYO_ENVS:
        raise ConfigError("AYO_ENV harus 'sandbox' atau 'production'.")

    calendar_base_url, openapi_base_url = _resolve_base_urls(e, env_name)

    # Token kalender. Token AVM production memakai berkas yang sama karena
    # tokennya memang sama (dikonfirmasi pemilik 2026-12-01); sandbox tetap
    # memakai berkas terpisah.
    calendar_token_file = (
        e.get("AYO_TOKEN_FILE") or "/etc/ayo-sync/mobile_token"
    ).strip()

    # AVM internal: host + berkas token diturunkan dari AYO_ENV yang sama,
    # sehingga tidak mungkin menjalankan instance sandbox yang menulis ke host
    # production (dan sebaliknya) karena salah setelan host.
    avm_base_url = (
        e.get("AYO_AVM_BASE_URL") or AVM_HOSTS[env_name]
    ).strip().rstrip("/")
    payment_link_base = (
        e.get("AYO_PAYMENT_LINK_BASE") or PAYMENT_LINK_HOSTS[env_name]
    ).strip().rstrip("/")
    if payment_link_base and not re.match(r"^https?://", payment_link_base):
        raise ConfigError(
            "AYO_PAYMENT_LINK_BASE harus diawali http:// atau https://."
        )
    avm_token_file = (
        e.get("AYO_AVM_TOKEN_FILE")
        or (
            calendar_token_file
            if env_name == "production"
            else AVM_TOKEN_FILES[env_name]
        )
    ).strip()
    avm_venue_id = _as_int(e, "AYO_AVM_VENUE_ID", AVM_VENUE_IDS[env_name])
    if avm_venue_id < 1:
        raise ConfigError("AYO_AVM_VENUE_ID minimal 1.")
    user_id = _as_int(e, "AYO_USER_ID", USER_IDS[env_name])
    if user_id < 0:
        raise ConfigError("AYO_USER_ID tidak boleh negatif.")
    avm_write_enabled = _as_bool(e, "AVM_WRITE_ENABLED", False)
    avm_schedule_write_enabled = _as_bool(
        e, "AVM_SCHEDULE_WRITE_ENABLED", False
    )
    avm_allow_production = _as_bool(e, "AVM_ALLOW_PRODUCTION", False)
    if avm_write_enabled and env_name == "production" and not avm_allow_production:
        raise ConfigError(
            "AVM_WRITE_ENABLED=true di AYO_ENV=production ditolak tanpa "
            "AVM_ALLOW_PRODUCTION=true (pengaman tulis ganda)."
        )
    if (
        avm_schedule_write_enabled
        and env_name == "production"
        and not avm_allow_production
    ):
        raise ConfigError(
            "AVM_SCHEDULE_WRITE_ENABLED=true di AYO_ENV=production ditolak "
            "tanpa AVM_ALLOW_PRODUCTION=true (pengaman tulis ganda)."
        )
    if (avm_write_enabled or avm_schedule_write_enabled) and not avm_token_file:
        raise ConfigError(
            "AYO_AVM_TOKEN_FILE wajib bila tulis AVM diaktifkan."
        )
    payment_write_enabled = _as_bool(e, "AYO_PAYMENT_WRITE_ENABLED", False)
    payment_allow_production = _as_bool(
        e, "AYO_PAYMENT_ALLOW_PRODUCTION", False
    )
    if (
        payment_write_enabled
        and env_name == "production"
        and not payment_allow_production
    ):
        raise ConfigError(
            "AYO_PAYMENT_WRITE_ENABLED=true di AYO_ENV=production ditolak "
            "tanpa AYO_PAYMENT_ALLOW_PRODUCTION=true (pengaman tulis ganda)."
        )
    if payment_write_enabled and not avm_token_file:
        raise ConfigError(
            "AYO_AVM_TOKEN_FILE wajib bila tulis payment link diaktifkan."
        )

    api_key = (e.get("AYO_API_KEY") or "").strip()
    if require_api_key and len(api_key) < 32:
        raise ConfigError("AYO_API_KEY wajib dan minimal 32 karakter.")

    field_ids = _as_int_tuple(e, "AYO_FIELD_IDS", DEFAULT_FIELD_IDS)
    if not field_ids:
        raise ConfigError("AYO_FIELD_IDS tidak boleh kosong.")

    window_days = _as_int(e, "AYO_WINDOW_DAYS", 30)
    if window_days < 1:
        raise ConfigError("AYO_WINDOW_DAYS minimal 1.")

    tenant_id = _as_int(e, "AYO_TENANT_ID", 1)
    if tenant_id < 1:
        raise ConfigError("AYO_TENANT_ID minimal 1.")
    api_threads = _as_int(e, "AYO_API_THREADS", 24)
    if api_threads < 1:
        raise ConfigError("AYO_API_THREADS minimal 1.")
    master_key_file = (
        e.get("AYO_MASTER_KEY_FILE") or "/etc/ayo-sync/master.key"
    ).strip()

    free_raw = e.get("AYO_FREE_STATUSES", "CANCELLED,CANCELED,EXPIRED")
    free_statuses = tuple(
        s.strip().upper() for s in free_raw.split(",") if s.strip()
    )

    webhook_enabled = _as_bool(e, "AYO_WEBHOOK_ENABLED", False)
    webhook_auth = (e.get("AYO_WEBHOOK_AUTH") or "signature").strip().lower()
    if webhook_auth not in ("signature", "path"):
        raise ConfigError("AYO_WEBHOOK_AUTH harus 'signature' atau 'path'.")
    webhook_secret = (e.get("AYO_WEBHOOK_SECRET") or "").strip()
    if webhook_enabled:
        if len(webhook_secret) < 32:
            raise ConfigError(
                "AYO_WEBHOOK_SECRET wajib diisi minimal 32 karakter bila "
                "webhook diaktifkan."
            )
        if re.fullmatch(r"[A-Za-z0-9_-]+", webhook_secret) is None:
            raise ConfigError(
                "AYO_WEBHOOK_SECRET hanya boleh huruf, angka, '-' dan '_' "
                "(aman untuk URL)."
            )
    webhook_max_body_bytes = _as_int(e, "AYO_WEBHOOK_MAX_BODY_BYTES", 65536)
    if webhook_max_body_bytes < 1024:
        raise ConfigError("AYO_WEBHOOK_MAX_BODY_BYTES minimal 1024.")
    webhook_rate_limit = _as_int(e, "AYO_WEBHOOK_RATE_LIMIT", 120)
    if webhook_rate_limit < 1:
        raise ConfigError("AYO_WEBHOOK_RATE_LIMIT minimal 1.")
    webhook_rate_window = _as_int(e, "AYO_WEBHOOK_RATE_WINDOW", 60)
    if webhook_rate_window < 1:
        raise ConfigError("AYO_WEBHOOK_RATE_WINDOW minimal 1.")

    calendar_source = (e.get("AYO_CALENDAR_SOURCE") or "internal").strip().lower()
    if calendar_source not in ("internal", "openapi"):
        raise ConfigError("AYO_CALENDAR_SOURCE harus 'internal' atau 'openapi'.")
    customer_source = (e.get("AYO_CUSTOMER_SOURCE") or "internal").strip().lower()
    if customer_source not in ("internal", "openapi"):
        raise ConfigError("AYO_CUSTOMER_SOURCE harus 'internal' atau 'openapi'.")
    # Pemilih sumber disiapkan untuk migrasi ke Open API resmi (M7). Sampai
    # implementasinya ada, nilai 'openapi' ditolak agar tidak diam-diam jatuh
    # kembali ke sumber internal.
    if calendar_source == "openapi":
        raise ConfigError(
            "AYO_CALENDAR_SOURCE=openapi belum tersedia; gunakan 'internal'."
        )
    if customer_source == "openapi":
        raise ConfigError(
            "AYO_CUSTOMER_SOURCE=openapi belum tersedia; gunakan 'internal'."
        )

    customer_enabled = _as_bool(e, "AYO_CUSTOMER_ENABLED", False)
    customer_owner_user_id = _as_int(e, "AYO_CUSTOMER_OWNER_USER_ID", 0)
    customer_venue_id = _as_int(e, "AYO_CUSTOMER_VENUE_ID", 0)
    customer_page_size = _as_int(e, "AYO_CUSTOMER_PAGE_SIZE", 10)
    if customer_page_size < 1:
        raise ConfigError("AYO_CUSTOMER_PAGE_SIZE minimal 1.")
    customer_full_poll = _as_int(e, "AYO_CUSTOMER_FULL_POLL", 21600)
    customer_light_poll = _as_int(e, "AYO_CUSTOMER_LIGHT_POLL", 900)
    if customer_enabled and customer_owner_user_id <= 0:
        raise ConfigError(
            "AYO_CUSTOMER_OWNER_USER_ID wajib diisi (> 0) bila sinkronisasi "
            "pelanggan aktif."
        )
    if customer_enabled and customer_venue_id <= 0:
        raise ConfigError(
            "AYO_CUSTOMER_VENUE_ID wajib diisi (> 0) bila sinkronisasi pelanggan "
            "aktif (production memakai ID venue nyata)."
        )

    # --- CRM pelanggan -------------------------------------------------
    crm_enabled = _as_bool(e, "CRM_ENABLED", True)
    crm_write_enabled = _as_bool(e, "CRM_WRITE_ENABLED", False)
    crm_inactive_days = _as_int(e, "CRM_INACTIVE_DAYS", 30)
    if crm_inactive_days < 1:
        raise ConfigError("CRM_INACTIVE_DAYS minimal 1.")
    crm_decline_ratio = _as_float(e, "CRM_DECLINE_RATIO", 0.5)
    if not (0 < crm_decline_ratio <= 1):
        raise ConfigError("CRM_DECLINE_RATIO harus lebih dari 0 dan maksimal 1.")
    crm_decline_min_previous = _as_int(
        e, "CRM_DECLINE_MIN_PREVIOUS_VISITS", 2
    )
    if crm_decline_min_previous < 1:
        raise ConfigError("CRM_DECLINE_MIN_PREVIOUS_VISITS minimal 1.")
    crm_change_pct = _as_float(e, "CRM_CHANGE_PCT", 25.0)
    if not (0 < crm_change_pct <= 100):
        raise ConfigError("CRM_CHANGE_PCT harus lebih dari 0 dan maksimal 100.")
    crm_regular_min_visits = _as_int(e, "CRM_REGULAR_MIN_VISITS", 4)
    if crm_regular_min_visits < 1:
        raise ConfigError("CRM_REGULAR_MIN_VISITS minimal 1.")
    crm_high_value_percentile = _as_float(
        e, "CRM_HIGH_VALUE_PERCENTILE", 90.0
    )
    if not (0 < crm_high_value_percentile <= 100):
        raise ConfigError(
            "CRM_HIGH_VALUE_PERCENTILE harus lebih dari 0 dan maksimal 100."
        )
    crm_habit_method = (e.get("CRM_HABIT_METHOD") or "median").strip().lower()
    if crm_habit_method not in ("median", "config"):
        raise ConfigError("CRM_HABIT_METHOD harus 'median' atau 'config'.")
    crm_habit_visit_threshold = _as_float(
        e, "CRM_HABIT_VISIT_THRESHOLD", 4.0
    )
    if crm_habit_visit_threshold < 0:
        raise ConfigError("CRM_HABIT_VISIT_THRESHOLD tidak boleh negatif.")
    crm_habit_duration_threshold = _as_float(
        e, "CRM_HABIT_DURATION_THRESHOLD", 120.0
    )
    if crm_habit_duration_threshold < 0:
        raise ConfigError("CRM_HABIT_DURATION_THRESHOLD tidak boleh negatif.")
    crm_price_known_min = _as_int(e, "CRM_PRICE_KNOWN_MIN", 2)
    if crm_price_known_min < 0:
        raise ConfigError("CRM_PRICE_KNOWN_MIN tidak boleh negatif.")
    crm_alias_enabled = _as_bool(e, "CRM_ALIAS_ENABLED", True)
    crm_alias_min_score = _as_float(e, "CRM_ALIAS_MIN_SCORE", 0.7)
    if not (0 <= crm_alias_min_score <= 1):
        raise ConfigError("CRM_ALIAS_MIN_SCORE harus antara 0 dan 1.")

    # Database utama (produksi) dan database kelola lapangan. Di production
    # keduanya sama (lapangan nyata dipakai ketersediaan/jadwal); di sandbox
    # lapangan memakai berkas terpisah agar data venue uji tidak mencampur
    # database produksi, meskipun AYO_DB_PATH diarahkan ke bookings.db.
    db_path = (e.get("AYO_DB_PATH") or DB_PATHS[env_name]).strip()

    # DB serve: yang dibaca/ditulis dashboard (lapangan, jadwal, booking, CRM).
    # Sandbox memakai database terpisah agar tampilan 100% sandbox; production
    # memakai database utama. Tidak terpengaruh AYO_DB_PATH.
    serve_db_path = (e.get("AYO_SERVE_DB_PATH") or "").strip()
    if not serve_db_path:
        serve_db_path = (
            db_path if env_name == "production" else DB_PATHS["sandbox"]
        )

    # DB tujuan sync kalender produksi: SELALU database produksi, termasuk saat
    # AYO_ENV=sandbox, agar data booking produksi tetap terkumpul.
    production_db_path = (e.get("AYO_PRODUCTION_DB_PATH") or "").strip()
    if not production_db_path:
        production_db_path = (
            db_path if env_name == "production" else DB_PATHS["production"]
        )

    avm_db_path = (e.get("AYO_AVM_DB_PATH") or "").strip() or serve_db_path

    # Kalender AVM sandbox (venue 1330) untuk mode sandbox sebagai sumber
    # tampilan. Diturunkan dari host AVM sandbox; dapat ditimpa.
    sandbox_calendar_base_url = (
        e.get("AYO_SANDBOX_CALENDAR_BASE_URL") or ""
    ).strip()
    if not sandbox_calendar_base_url:
        sandbox_calendar_base_url = (
            f"{AVM_HOSTS['sandbox']}/api/v2/venue_booking/path"
        )

    return Config(
        base_url=calendar_base_url,
        venue_id=_as_int(e, "AYO_VENUE_ID", 3749),
        field_ids=field_ids,
        tz=(e.get("AYO_TZ") or "Asia/Makassar").strip(),
        token_file=calendar_token_file,
        db_path=db_path,
        serve_db_path=serve_db_path,
        production_db_path=production_db_path,
        sandbox_calendar_base_url=sandbox_calendar_base_url,
        api_key=api_key,
        window_days=window_days,
        http_timeout=_as_float(e, "AYO_HTTP_TIMEOUT", 15.0),
        avm_write_timeout=_as_float(e, "AYO_AVM_WRITE_TIMEOUT", 30.0),
        operation_times_poll=_as_int(e, "AYO_OPERATION_TIMES_POLL", 21600),
        image_base_url=(
            (e.get("AYO_IMAGE_BASE_URL") or "").strip() or "https://asset.ayo.co.id"
        ).rstrip("/"),
        free_statuses=free_statuses,
        poll_yesterday=_as_int(e, "AYO_POLL_YESTERDAY", 3600),
        poll_near=_as_int(e, "AYO_POLL_NEAR", 120),
        poll_mid=_as_int(e, "AYO_POLL_MID", 600),
        poll_far=_as_int(e, "AYO_POLL_FAR", 3600),
        event_retention_days=_as_int(e, "EVENT_RETENTION_DAYS", 60),
        avail_fetch_timeout=_as_float(e, "AVAIL_FETCH_TIMEOUT", 5.0),
        avail_max_age=_as_int(e, "AVAIL_MAX_AGE", 30),
        avail_min_retry=_as_int(e, "AVAIL_MIN_RETRY", 10),
        avail_stale_limit=_as_int(e, "AVAIL_STALE_LIMIT", 600),
        expose_customer=_as_bool(e, "AYO_EXPOSE_CUSTOMER", True),
        expose_customer_contact=_as_bool(e, "AYO_EXPOSE_CUSTOMER_CONTACT", False),
        customer_enabled=customer_enabled,
        api_rate_limit=_as_int(e, "API_RATE_LIMIT", 600),
        api_rate_window=_as_int(e, "API_RATE_WINDOW", 60),
        bind_host=e.get("BIND_HOST", "127.0.0.1"),
        bind_port=_as_int(e, "BIND_PORT", 8000),
        log_level=(e.get("LOG_LEVEL") or "INFO").upper(),
        env=env_name,
        venue_code=(e.get("AYO_VENUE_CODE") or "").strip(),
        private_key=(e.get("AYO_PRIVATE_KEY") or "").strip(),
        api_token=(e.get("AYO_API_TOKEN") or "").strip(),
        write_enabled=_as_bool(e, "AYO_WRITE_ENABLED", False),
        webhook_enabled=webhook_enabled,
        webhook_auth=webhook_auth,
        webhook_secret=webhook_secret,
        webhook_max_body_bytes=webhook_max_body_bytes,
        webhook_rate_limit=webhook_rate_limit,
        webhook_rate_window=webhook_rate_window,
        openapi_base_url=openapi_base_url,
        avm_base_url=avm_base_url,
        payment_link_base=payment_link_base,
        avm_token_file=avm_token_file,
        avm_db_path=avm_db_path,
        avm_venue_id=avm_venue_id,
        user_id=user_id,
        avm_write_enabled=avm_write_enabled,
        avm_schedule_write_enabled=avm_schedule_write_enabled,
        avm_allow_production=avm_allow_production,
        payment_write_enabled=payment_write_enabled,
        payment_allow_production=payment_allow_production,
        tenant_id=tenant_id,
        api_threads=api_threads,
        master_key_file=master_key_file,
        calendar_source=calendar_source,
        customer_source=customer_source,
        customer_base_url=(
            e.get("AYO_CUSTOMER_BASE_URL") or "https://gateway.ayo.co.id/api/v1/venue-owner"
        ).strip(),
        customer_owner_user_id=customer_owner_user_id,
        customer_venue_id=customer_venue_id,
        customer_token_file=(
            e.get("AYO_CUSTOMER_TOKEN_FILE")
            or e.get("AYO_TOKEN_FILE")
            or "/etc/ayo-sync/mobile_token"
        ),
        customer_signature_key_file=e.get(
            "AYO_CUSTOMER_SIGNATURE_KEY_FILE", "/etc/ayo-sync/customer_private_key"
        ),
        customer_page_size=customer_page_size,
        customer_full_poll=customer_full_poll,
        customer_light_poll=customer_light_poll,
        crm_enabled=crm_enabled,
        crm_write_enabled=crm_write_enabled,
        crm_inactive_days=crm_inactive_days,
        crm_decline_ratio=crm_decline_ratio,
        crm_decline_min_previous_visits=crm_decline_min_previous,
        crm_change_pct=crm_change_pct,
        crm_regular_min_visits=crm_regular_min_visits,
        crm_high_value_percentile=crm_high_value_percentile,
        crm_habit_method=crm_habit_method,
        crm_habit_visit_threshold=crm_habit_visit_threshold,
        crm_habit_duration_threshold=crm_habit_duration_threshold,
        crm_price_known_min=crm_price_known_min,
        crm_alias_enabled=crm_alias_enabled,
        crm_alias_min_score=crm_alias_min_score,
    )
