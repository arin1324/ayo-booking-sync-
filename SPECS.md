# SPECS: AYO Booking Sync

Versi: 1.2 (6 Desember 2026)
Dokumen terkait: `AGENTS.md` (aturan kerja agen), `PRD.md` (kebutuhan produk)

Kata "wajib" (MUST), "dilarang" (MUST NOT), dan "sebaiknya" (SHOULD) dipakai dengan arti baku. Nilai bawaan boleh diubah lewat konfigurasi (§2), tidak lewat kode.

---

## 1. Arsitektur dan stack

```
 Server AYO  <──GET per tanggal──  [ VPS: satu proses ]  <──HTTPS + X-API-Key──  Aplikasi pemilik
 (kalender)                          scheduler (latar belakang)                    (server lain)
                                     API (FastAPI)
                                     SQLite (WAL)
                                     Caddy (TLS, reverse proxy)
```

Keputusan awal (lihat PRD OD-1; ubah hanya atas persetujuan pemilik):

| Komponen | Pilihan | Catatan |
|---|---|---|
| Bahasa | Python 3.12 | Bawaan Ubuntu 24.04 |
| Web | FastAPI + uvicorn, **satu worker** | Dokumentasi otomatis (`/docs`, `/openapi.json`) dimatikan di produksi |
| Runtime HTTP | `uvloop` + `httptools` (dipin di `requirements.txt`) | Parser/loop C menggantikan asyncio+h11; tetap satu proses |
| HTTP client | httpx (`AsyncClient`, reuse koneksi) | Logger httpx/httpcore wajib WARNING+ (URL memuat token) |
| Database | SQLite (stdlib `sqlite3`), mode WAL | Satu penulis di dalam proses; akses lewat `asyncio.to_thread` atau fungsi sinkron dalam threadpool |
| Proxy | Caddy | TLS otomatis; aplikasi hanya bind `127.0.0.1` |
| Proses | systemd | `Restart=always` |

Alasan **satu proses**: scheduler latar belakang dan permintaan `/schedule/availability` berbagi state (kunci per tanggal, `last_ok_at`, pembagian pengambilan). Worker tambahan akan merusak itu (polling AYO ganda). Kecepatan ditambah lewat `uvloop`/`httptools` dan threadpool SQLite (`AYO_API_THREADS`), bukan jumlah worker.

Seluruh logika memakai `clock.now()` (waktu UTC, dapat diganti saat test) dan `clock.venue_now()` (waktu lokal venue memakai `AYO_TZ`).

Sumber data kedua (opsional, milestone M6): daftar pelanggan dari `gateway.ayo.co.id` (§3.6, §5.7). Fitur ini **dimatikan** secara bawaan; pola `signature` dan izin dikonfirmasi pemilik 2026-11-28, dan aktivasi production menunggu validasi terkontrol (PRD OD-9 dan OD-10).

Sumber data ketiga (milestone M8): **kelola data lapangan** lewat aplikasi internal AVM (`venue-owner/venue-field` dan `field-list`, §3.8). Penulisan **booking** dilakukan lewat **AYO Open API resmi** (`create-reservation`/`cancel-reservation`, §3.7) dan diteruskan dari dashboard lewat API layanan ini (§7.10). Sumber keempat (M9): **single payment link** untuk reservasi yang sudah ada, lewat endpoint internal AYO (§3.9, §7.11); dashboard **wajib** memanggil API layanan ini dan tidak boleh terhubung langsung ke AYO. Ketiganya **dimatikan secara bawaan**: lapangan lewat `AVM_WRITE_ENABLED` (+ `AVM_ALLOW_PRODUCTION` di production), booking lewat `AYO_WRITE_ENABLED` (+ `confirm`/`confirm_production`), payment link lewat `AYO_PAYMENT_WRITE_ENABLED` (+ `AYO_PAYMENT_ALLOW_PRODUCTION` di production). Selain jalur tersebut, layanan hanya membaca.

## 2. Konfigurasi

Dibaca dari environment (`EnvironmentFile=/etc/ayo-sync/env`). Aplikasi wajib gagal start dengan pesan jelas bila nilai wajib kosong atau tidak valid.

Mode dev/CLI (`python -m app.sync`, `python -m app.ayo_openapi`) juga membaca
`.env` dan `.env.<AYO_ENV>` (lihat `.env.sandbox` sebagai template). Presedensi:
environment nyata > `.env` (berkas aktif yang diisi pemilik) > `.env.<AYO_ENV>`
(template/bawaan). Layanan systemd tidak membaca `.env`. Pada deployment
production, pemilik menambahkan `AYO_ENV=production` ke `/etc/ayo-sync/env`
secara manual (lihat `deploy/README.md` §1c); skrip deploy tidak menambahkannya.

| Variabel | Bawaan | Keterangan |
|---|---|---|
| `AYO_ENV` | `sandbox` | Penanda lingkungan tunggal: `sandbox` atau `production`. Menentukan host Open API. Percabangan sandbox/production **hanya** ada di modul konfigurasi |
| `AYO_CALENDAR_SOURCE` | `internal` | Sumber kalender: `internal` (endpoint `mobile_token`, yang dipakai sekarang). `openapi` disiapkan untuk M7 dan **ditolak** sampai implementasinya ada |
| `AYO_CUSTOMER_SOURCE` | `internal` | Sumber daftar pelanggan: `internal` (`gateway.ayo.co.id`, M6). `openapi` disiapkan untuk M7 dan **ditolak** sampai implementasinya ada |
| `AYO_BASE_URL` | host Open API sesuai `AYO_ENV` | Host AYO Open API. Sandbox `https://sandbox.ayodev.xyz/api/v2/third-party`, production `https://api.ayo.co.id/api/v2/third-party`. Boleh diarahkan ke mock saat test |
| `AYO_CALENDAR_BASE_URL` | `https://api-new.ayo.co.id/api/v2/venue_booking/path` | Endpoint kalender lama (integrasi `mobile_token`). Nama lama `AYO_BASE_URL` tetap diterima bila path memuat `venue_booking` (kompatibilitas mundur) |
| `AYO_VENUE_CODE` | (wajib bila memakai Open API) | Kode venue 10 karakter untuk Open API |
| `AYO_PRIVATE_KEY` | (wajib bila memakai Open API) | Kunci penanda tangan HMAC-SHA512. Rahasia; jangan di-commit |
| `AYO_API_TOKEN` | (wajib bila memakai Open API) | Token API Open API. Rahasia; jangan di-commit |
| `AYO_WRITE_ENABLED` | `false` | Pengaman tulis booking (`create-reservation`, `cancel-reservation`). Lewat API layanan: harus `true`, body memuat `"confirm": true` (production juga `"confirm_production": true`). Lewat CLI: `true` + `--confirm-write` (production juga `--confirm-production`) |
| `AVM_WRITE_ENABLED` | `false` | Mengaktifkan **kelola lapangan** (tulis `venue-owner/venue-field`, §3.8, §7.9). Saat `AYO_ENV=production` juga wajib `AVM_ALLOW_PRODUCTION=true`, jika tidak aplikasi menolak start |
| `AVM_ALLOW_PRODUCTION` | `false` | Pengaman ganda: menyetujui tulis AVM di `AYO_ENV=production` |
| `AYO_PAYMENT_WRITE_ENABLED` | `false` | Mengaktifkan **pembuatan single payment link** (§3.9, §7.11). Saat `AYO_ENV=production` juga wajib `AYO_PAYMENT_ALLOW_PRODUCTION=true`, jika tidak aplikasi menolak start. Endpoint baca payment link tetap tersedia tanpa saklar ini |
| `AYO_PAYMENT_ALLOW_PRODUCTION` | `false` | Pengaman ganda: menyetujui tulis payment link di `AYO_ENV=production` (masih ditambah `"confirm_production": true` per request) |
| `AYO_AVM_BASE_URL` | host **API** AVM sesuai `AYO_ENV` | Akar host API AVM internal (tanpa path). Sandbox `https://beta-1.ayodev.xyz`, production `https://api-new.ayo.co.id`. Ini **bukan** UI AVM: UI sandbox ada di `https://avm-sandbox.ayodev.xyz/` (dikonfirmasi pemilik 2026-12-04) |
| `AYO_AVM_TOKEN_FILE` | `/etc/ayo-sync/avm_mobile_token.sandbox` (sandbox), `/etc/ayo-sync/mobile_token` (production) | Berkas token sesi AVM (satu baris). Sandbox terpisah agar token uji tidak terpakai di production; **production memakai token kalender yang sama** (dikonfirmasi pemilik 2026-12-01). Izin 600, milik `ayo`. Tidak pernah di-log |
| `AYO_AVM_VENUE_ID` | venue AVM sesuai `AYO_ENV` (`1330` sandbox, `3749` production) | ID venue numerik untuk AVM, **terpisah dari** `AYO_VENUE_ID` (kalender). Artinya memilih `AYO_ENV` otomatis memilih venue AVM yang benar, tanpa mengubah venue kalender |
| `AYO_USER_ID` | `321105` (sandbox), `1506075` (production) | ID akun pemilik untuk parameter `user_id` pada panggilan **AVM internal** (baca kalender `reservations-calendar` & `field-list`). Bukan rahasia. Diturunkan dari `AYO_ENV`; dapat ditimpa |
| `AYO_AVM_DB_PATH` | mengikuti DB serve (`AYO_SERVE_DB_PATH`) | Berkas untuk tabel `fields`. Menyatu dengan DB serve agar sync kalender memperbarui nama lapangan di `/fields` **dan** `/schedule` (alur sama di sandbox dan production). Boleh ditimpa untuk memisahkan |
| `AYO_WEBHOOK_ENABLED` | `false` | Mengaktifkan penerima webhook "Notify Booking" dari AYO (§7.8). Bawaan mati sampai URL didaftarkan ke AYO |
| `AYO_WEBHOOK_AUTH` | `signature` | Mode autentikasi webhook: `signature` (header `X-AYO-Signature`) atau `path` (secret di URL). Lihat §7.8 |
| `AYO_WEBHOOK_SECRET` | (wajib bila webhook aktif) | Minimal 32 karakter, hanya `A-Za-z0-9_-` (aman untuk URL). Rahasia; jangan di-commit |
| `AYO_WEBHOOK_MAX_BODY_BYTES` | `65536` | Batas ukuran body webhook; lebih besar → 413 |
| `AYO_WEBHOOK_RATE_LIMIT` | `120` | Maksimum permintaan webhook per jendela (global) |
| `AYO_WEBHOOK_RATE_WINDOW` | `60` | Detik; panjang jendela batas laju webhook |
| `AYO_VENUE_ID` | `3749` | |
| `AYO_FIELD_IDS` | `10479,10480,10481,10482,10483,10484` | Pisahkan koma |
| `AYO_TZ` | `Asia/Makassar` | Zona waktu venue (OD-2) |
| `AYO_TOKEN_FILE` | `/etc/ayo-sync/mobile_token` | Isi: satu baris token. Dibaca saat dipakai (cache berdasarkan mtime) |
| `AYO_DB_PATH` | mengikuti `AYO_ENV` (`sandbox` → `/var/lib/ayo-sync/sandbox.db`, `production` → `/var/lib/ayo-sync/bookings.db`) | Database **produksi** (tujuan sync kalender produksi). Boleh ditimpa eksplisit |
| `AYO_SERVE_DB_PATH` | `sandbox` → `/var/lib/ayo-sync/sandbox.db`; `production` → `AYO_DB_PATH` | Database **serve**: yang dibaca/ditulis dashboard (lapangan, jadwal, booking, CRM). Di sandbox selalu terpisah dari database produksi agar tampilan 100% sandbox |
| `AYO_PRODUCTION_DB_PATH` | `sandbox` → `/var/lib/ayo-sync/bookings.db`; `production` → `AYO_DB_PATH` | Tujuan **sync kalender produksi**; tetap berjalan walau `AYO_ENV=sandbox` sehingga data produksi tidak berhenti terkumpul |
| `AYO_SANDBOX_CALENDAR_BASE_URL` | `https://beta-1.ayodev.xyz/api/v2/venue_booking/path` | Kalender lewat **API AVM** sandbox (venue `1330`) sebagai sumber jadwal mode sandbox |
| `AYO_API_KEY` | (wajib) | Minimal 32 karakter. Jika kosong atau pendek, aplikasi tidak boleh start |
| `AYO_WINDOW_DAYS` | `30` | Hari ini sampai hari ke-29 |
| `AYO_POLL_YESTERDAY` | `3600` | Detik |
| `AYO_POLL_NEAR` | `120` | Hari ini dan besok |
| `AYO_POLL_MID` | `600` | Hari ke-3 sampai ke-7 |
| `AYO_POLL_FAR` | `3600` | Hari ke-8 sampai ke-30 |
| `AYO_HTTP_TIMEOUT` | `15` | Detik, pengambilan latar belakang |
| `AVAIL_FETCH_TIMEOUT` | `5` | Detik, pengambilan saat `/schedule/availability` |
| `AVAIL_MAX_AGE` | `30` | Detik; data lebih tua memicu pengambilan ulang |
| `AVAIL_MIN_RETRY` | `10` | Detik; jeda minimum antar percobaan pada tanggal yang sama |
| `AVAIL_STALE_LIMIT` | `600` | Detik; lebih tua dari ini dan pengambilan ulang gagal → status `unknown` |
| `AYO_FREE_STATUSES` | `CANCELLED,CANCELED,EXPIRED` | Status yang **tidak** menempati slot (OD-4). Dibandingkan tanpa peka huruf besar/kecil |
| `AYO_EXPOSE_CUSTOMER` | `true` | Jika `false`, field `customer` dan `customer_id` dihilangkan dari API, dan `GET /customer` ditolak (403 `feature_disabled`) |
| `AYO_EXPOSE_CUSTOMER_CONTACT` | `false` | Jika `true`, `phone` dan `email` pelanggan boleh tampil di `GET /customer`. Bawaan `false` (minimisasi data pribadi) |
| `AYO_CUSTOMER_ENABLED` | `false` | Mengaktifkan sinkronisasi daftar pelanggan (§5.7). Jangan aktifkan sebelum OD-9 dan OD-10 terjawab |
| `AYO_CUSTOMER_BASE_URL` | `https://gateway.ayo.co.id/api/v1/venue-owner` | |
| `AYO_CUSTOMER_OWNER_USER_ID` | (wajib bila fitur aktif) | ID akun pemilik, parameter `user_id`. Dibaca dari konfigurasi, tidak ditulis di kode |
| `AYO_CUSTOMER_VENUE_ID` | `0` | Wajib (> 0) bila fitur aktif. **Production memakai ID venue nyata (`3749`)** — koreksi observasi 2026-11-28; `0` tidak lagi diasumsikan benar (OD-11) |
| `AYO_CUSTOMER_TOKEN_FILE` | `/etc/ayo-sync/mobile_token` | **Sama dengan token kalender internal** (`mobile_token`, dikonfirmasi pemilik 2026-11-28). Boleh diarahkan ke berkas lain; izin 600 tetap |
| `AYO_CUSTOMER_SIGNATURE_KEY_FILE` | `/etc/ayo-sync/customer_private_key` | Kunci HMAC-SHA512 untuk signature pelanggan. Bila kosong/tidak ada, dipakai `AYO_PRIVATE_KEY`. Rahasia; izin 600 |
| `AYO_CUSTOMER_PAGE_SIZE` | `10` | `limit` per halaman. Observasi production: selalu `10`; signature berubah bila `limit` berubah (OD-11) |
| `AYO_CUSTOMER_FULL_POLL` | `21600` | Detik; sinkronisasi penuh |
| `AYO_CUSTOMER_LIGHT_POLL` | `900` | Detik; pembaruan ringan (halaman pertama) |
| `EVENT_RETENTION_DAYS` | `60` | |
| `API_RATE_LIMIT` | `600` | Maksimum permintaan ber-kunci per jendela, per kunci API (§8). `/health` tidak dibatasi |
| `API_RATE_WINDOW` | `60` | Detik; panjang jendela batas laju API |
| `BIND_HOST` / `BIND_PORT` | `127.0.0.1` / `8000` | |
| `LOG_LEVEL` | `INFO` | |

## 3. Integrasi AYO

### 3.1 Request

```
GET {AYO_BASE_URL}
    ?url_path=venue/{AYO_VENUE_ID}/reservations-calendar
    &date={YYYY-MM-DD}
    &mobile_token={TOKEN}
    &field_ids[]=10479&field_ids[]=10480&...      # satu pasangan per lapangan
Header: Accept: application/json
```

- Satu request mencakup **satu tanggal** dan **semua lapangan**.
- Token dibaca dari `AYO_TOKEN_FILE`. Dilarang mencetak atau me-log URL, query, atau token. Exception dari httpx hanya dicatat nama kelasnya, bukan pesannya (pesan bisa memuat URL).
- Hanya metode GET. Tidak ada endpoint lain yang dipanggil.

### 3.2 Bentuk respons yang diketahui

```
{ "error": false, "message": "Berhasil",
  "data": [ { "field_name", "session_duration", "sport_name", "sport_id", "field_id",
              "data": [ <booking>, ... ], "start_time": "07:00:00", "end_time": "22:00:00" }, ... ],
  "status_code": 200, "signature": null, "execution_time": 0.002 }
```

Booking (field yang dipakai): `id`, `user_name`, `start_time`, `end_time`, `created_at`, `status` (null untuk reservation), `final_status`, `total_price`, `payment_method`, `payment_rule`, `source_table` (`order` atau `reservation`), `add_on_group_name` (null atau array string). Field lain disimpan apa adanya di kolom `raw`. Respons **tidak memuat tanggal** booking.

### 3.3 Validasi respons (gerbang sebelum menyimpan)

Respons dianggap valid bila: HTTP 200, badan berupa objek JSON, `error` bukan `true`, `status_code` (jika ada) bernilai 200 (int atau string numerik), dan `data` berupa array. Lapangan yang diminta tetapi tidak ada di `data` dianggap **tidak ada informasi** untuk lapangan itu (tidak boleh memicu penandaan `removed`, lihat §5.6).

### 3.4 Klasifikasi error

| Kondisi | Jenis | Tindakan |
|---|---|---|
| HTTP 401/403; atau `status_code` badan 401/403 (int maupun string); atau `error: true` dengan pesan berisi salah satu dari `unauth`, `invalid credential`, `credential`, `token`, `expired`, `forbidden`, `signature` (tanpa peka huruf besar/kecil) | `AuthError` | §5.4 |
| Timeout, koneksi gagal, HTTP 5xx, HTTP 4xx lain, bukan JSON, bentuk tidak valid | `FetchError` | Backoff §5.4 |

**Temuan 2026-11-30:** AYO membalas **HTTP 200** untuk kredensial salah, dengan badan `{"error": true, "status_code": 403, "message": "Invalid Credential", "data": null}`. Karena itu `status_code` di badan wajib diperiksa sebelum `data`, dan hanya HTTP status yang 200 tidak cukup untuk menyatakan sukses. Pesan `Invalid Credential` tidak memuat kata `unauth`/`token`, sehingga daftar kata kunci diperluas seperti tabel di atas.

Aturan pesan adalah heuristik; `status_code` badan adalah sinyal utama. Periksa kembali bila AYO mengubah bentuk respons dan laporkan ke pemilik.

### 3.5 Pemetaan ke database

| Sumber | Kolom `bookings` | Aturan |
|---|---|---|
| parameter `date` | `booking_date` | Apa adanya |
| `source_table` | `source` | Jika kosong: `unknown` |
| `id` | `booking_id` | Integer |
| `field_id` (level lapangan) | `field_id` | |
| `start_time`, `end_time` | `start_time`, `end_time` | Potong ke `HH:MM` |
| `user_name` | `customer` | Kosong → `''` |
| `user_id` | `customer_id` | Integer; kosong atau null → `0` (0 = reservasi manual atau tamu tanpa akun) |
| `final_status`, jika kosong `status` | `status` | Simpan huruf besar, kosong → `''` |
| `total_price` | `price` | Bulatkan ke integer, kosong → 0 |
| `payment_method`, `payment_rule` | sama | Kosong/null → `''` |
| `add_on_group_name` | `addons` | Gabung dengan `, `; null → `''` |
| `created_at` | `created_at` | Apa adanya (UTC) |
| seluruh objek booking | `raw` | JSON dengan kunci diurutkan |

### 3.6 Daftar pelanggan (opsional, milestone M6)

Sumber data kedua dengan host, versi API, dan autentikasi yang **berbeda** dari kalender. Fitur ini **dimatikan** secara bawaan (`AYO_CUSTOMER_ENABLED=false`). Izin AYO (OD-9) dan pola `signature` (OD-10) dikonfirmasi pemilik pada 2026-11-28; **aktivasi production masih menunggu validasi terkontrol**. Tanpa fitur ini, `GET /customer` tetap berfungsi dalam mode turunan dari data booking (§7.7).

Bentuk request yang teramati dari aplikasi pemilik:

```
GET https://gateway.ayo.co.id/api/v1/venue-owner/venue/{AYO_CUSTOMER_VENUE_ID}/customer-lists
    ?token={CUSTOMER_TOKEN}
    &user_id={AYO_CUSTOMER_OWNER_USER_ID}
    &venue_id={AYO_CUSTOMER_VENUE_ID}
    &start_from={offset}
    &limit={page_size}
    &with_trashed=true
    &sort_by=latest_desc
    &signature={SIGNATURE}
```

- Paginasi berbasis offset (`start_from`) dan `limit`. Respons memuat `total` (jumlah seluruh pelanggan; nilai teramati: 529).
- `with_trashed=true` wajib agar akun yang dihapus tetap ada (`is_deleted_account`, `deleted_date`).
- `sort_by=latest_desc` mengurutkan dari pelanggan dengan booking terbaru, sehingga pelanggan baru atau aktif muncul di halaman pertama.
- `user_id` adalah ID akun pemilik (nilai teramati sama dengan `created_by` pada reservasi manual di kalender).
- `venue_id`: **koreksi dari perilaku production (observasi 2026-11-28).** Aplikasi memakai **ID venue nyata (`3749`)** di path dan query, **bukan `0`** seperti dugaan awal. Nilai contoh yang teramati: `venue/3749`, `user_id` akun pemilik, `limit=10`. Kirim sesuai konfigurasi (`AYO_CUSTOMER_VENUE_ID`, `AYO_CUSTOMER_OWNER_USER_ID`, `AYO_CUSTOMER_PAGE_SIZE`), kecuali AYO menyatakan lain. Jika akun memiliki lebih dari satu venue, laporkan ke pemilik.
- Endpoint production memakai `gateway.ayo.co.id`. **Sandbox terdeteksi 1 Des 2026** di `beta-3.ayodev.xyz` (venue `1330`, `user_id=321105`); token AVM sandbox valid, tetapi `signature` dengan `AYO_PRIVATE_KEY` ditolak `401` pada tiga variasi urutan **dan empat subset parameter** (termasuk hanya pagination). Pemilik mengonfirmasi kunci = private key Open API sandbox. Kandidat tersisa: token/`user_id`, header tambahan, atau formula internal yang belum didokumentasikan; **jangan menebak lagi**. Setiap panggilan menyentuh data pribadi pelanggan; pengujian tetap lewat `tests/mock_ayo.py` sampai signature tervalidasi dan pemilik menyetujui.
- `signature`: **pola dikonfirmasi pemilik (2026-11-28): sama dengan Open API resmi** — query string ter-urlencode, key top-level diurutkan, `HMAC_SHA512(query_string, key)` hex; field `signature` tidak ikut ditandatangani. Parameter yang ikut ditandatangani mencakup `token`, `user_id`, `venue_id`, `start_from`, `limit`, `with_trashed`, `sort_by`, sehingga **setiap halaman harus ditandatangani ulang** (perubahan `start_from`/`limit` mengubah signature). Kunci diambil dari `AYO_CUSTOMER_SIGNATURE_KEY_FILE` bila ada, selain itu `AYO_PRIVATE_KEY`. **Validasi terhadap AYO production belum dilakukan**; jangan menganggap terverifikasi sebelum ada satu panggilan terkontrol. Dilarang membongkar aplikasi AYO atau memakai ulang signature hasil sadapan.
- Token fitur ini **sama dengan `mobile_token` kalender internal** (dikonfirmasi pemilik 2026-11-28), dibaca dari `AYO_CUSTOMER_TOKEN_FILE` (bawaan: berkas `AYO_TOKEN_FILE`). Aturan §3.1 berlaku sama: URL, token, dan `signature` tidak boleh di-log, dan hanya metode GET.
- **Cakupan (pemilik, 1 Des 2026):** `customer-lists` hanya memuat user yang mendaftar di aplikasi AYO (`order`); reservasi manual tidak ikut. Karena itu fitur ini bersifat pelengkap; aktivitas CRM dihitung dari `bookings` lokal yang memuat `order` dan `reservation`.

Bentuk respons yang diketahui:

```
{ "data": [ <pelanggan>, ... ], "error": false, "message": "Data pelanggan venue",
  "signature": null, "status_code": 200, "total": 529 }
```

Objek pelanggan: `id`, `combined_name`, `first_name`, `last_name`, `username`, `email`, `phone`, `latest_booking_date`, `total_booking_success`, `total_booking_cancelled`, `is_deleted_account`, `deleted_date`, `credit_balance`, `avatar`.

Catatan (observasi 2026-11-28): field `last_name` ada pada respons production tetapi **tidak** dipetakan ke kolom `customers` — hanya disimpan di `raw`. `id` pelanggan dapat bernilai 7 digit (mis. >1.000.000).

Validasi respons: HTTP 200, objek JSON, `error` bukan `true`, `status_code` 200, `data` berupa array, `total` bilangan bulat. Klasifikasi error sama dengan §3.4 (`AuthError` dan `FetchError`).

Pemetaan ke tabel `customers`:

| Sumber | Kolom | Aturan |
|---|---|---|
| `id` | `customer_id` | Integer |
| `combined_name` | `name` | Kosong → `''` |
| `first_name`, `username` | `first_name`, `username` | Kosong → `''` |
| `email` | `email` | Hapus spasi di tepi; kosong → `''` |
| `phone` | `phone` | Apa adanya (format teramati `62…` tanpa tanda `+`) |
| `latest_booking_date` | `latest_booking_date` | `YYYY-MM-DD` atau `NULL` |
| `total_booking_success`, `total_booking_cancelled` | sama | Integer, kosong → 0 |
| `is_deleted_account`, `deleted_date` | sama | |
| seluruh objek | `raw` | JSON kunci terurut. `credit_balance` dan `avatar` hanya ada di sini dan **tidak pernah diekspos** |

Pengamatan: `id` pelanggan sama dengan `user_id` pada booking kalender (empat pelanggan contoh cocok), sehingga `bookings.customer_id` dapat dihubungkan langsung ke `customers.customer_id`. `customer_id = 0` pada booking berarti reservasi manual atau tamu tanpa akun, dan tidak memiliki baris di `customers`.

### 3.7 AYO Open API resmi (sandbox/production)

**Prinsip pemakaian API (ditetapkan pemilik 2026-12-02):** Open API resmi —
baik sandbox maupun production — **hanya dipakai untuk CRUD booking**
(`create-reservation`, `cancel-reservation`; replace = cancel lalu create).
**Semua operasi baca** (kalender/jadwal, daftar lapangan, pelanggan) memakai
**AVM internal** dengan `mobile_token` + `user_id` pengguna (`AYO_USER_ID`).
Layanan tidak memakai `list-fields`/`list-bookings` Open API untuk menyajikan
data; keduanya hanya untuk diagnostik CLI.

**Mode tampilan (serve vs sync produksi).** Endpoint dashboard membaca
**DB serve** (`AYO_SERVE_DB_PATH`). Di `AYO_ENV=sandbox`, DB serve memakai
`/var/lib/ayo-sync/sandbox.db` dan diisi sinkron kalender **AVM sandbox**
(venue `1330`, token sandbox, `user_id` sandbox), sehingga lapangan, jadwal,
booking, dan angka semuanya sandbox. Secara bersamaan, scheduler tetap
menyinkron **kalender produksi** ke `AYO_PRODUCTION_DB_PATH`
(`bookings.db`), jadi data produksi tidak pernah berhenti terkumpul. Di
`AYO_ENV=production`, DB serve = DB produksi = satu database.

Dokumen resmi: `docs/AYO_API_DOC.md` (Technical Documentation API v1.0).
Dokumen vendor ini bertanda **CONFIDENTIAL** dan sengaja tidak di-commit
(di-`.gitignore`); simpan hanya di server.
Berbeda dari endpoint internal (§3.1): memakai `venue_code`, `api_token`, dan
`private_key` (venue secret key), serta tanda tangan HMAC-SHA512. Host dipilih
dari `AYO_ENV`; percabangan hanya ada di modul konfigurasi, bukan di logika
bisnis.

**Signature** (`app/ayo_signature.py`, murni tanpa I/O):

1. Urutkan key **top-level** menaik; flatten key bersarang menjadi
   `user[name]` dengan urutan nested dipertahankan (perilaku `ksort` +
   `http_build_query` PHP).
2. Bentuk query string ter-urlencode (gaya `http_build_query` PHP).
3. `signature = HMAC_SHA512(query_string, private_key)` dalam bentuk hex.
4. Field `signature` tidak ikut ditandatangani.

**Endpoint baca** (`app/ayo_openapi.py`, hanya GET; body JSON memuat `token`
dan `signature`):

| Endpoint | Fungsi |
|---|---|
| `GET {AYO_BASE_URL}/list-fields` | Daftar lapangan aktif |
| `GET {AYO_BASE_URL}/list-bookings/{AYO_VENUE_CODE}` | Daftar booking (filter opsional: `date`, `booking_id`, `field_name`, `start_time`, `end_time`, `booking_source`, `status`, `start_date`, `end_date`) |

**Endpoint tulis** (`app/ayo_openapi.py`; hanya lewat CLI dengan pengaman):

| Endpoint | Fungsi | Pengaman |
|---|---|---|
| `POST {AYO_BASE_URL}/create-reservation` | Buat reservasi (`field_id`, `date`, `start_time`, `end_time`, `total_price`, `user{name,email,phone}`) | `AYO_WRITE_ENABLED=true` + `--confirm-write`; saat `AYO_ENV=production` juga `--confirm-production` |
| `POST {AYO_BASE_URL}/cancel-reservation` | Batalkan reservasi (`order_detail_id`, hanya `booking_source=reservation`) | `AYO_WRITE_ENABLED=true` + `--confirm-write`; saat `AYO_ENV=production` juga `--confirm-production` |

Tanpa `AYO_WRITE_ENABLED=true` atau tanpa `--confirm-write`, CLI hanya
menampilkan body dan signing string teredaksi lalu keluar dengan kode 3
(tidak ada request). Webhook **belum** diimplementasikan. Signature body bersarang sudah divalidasi lewat satu request
`create-reservation` ke sandbox (data dummy,
`booking_id MN/1330/261125/0000001`), lalu booking dummy itu dibatalkan lewat
`cancel-reservation` dan hilang dari `list-bookings` (`count=0`).

Sejak FR-23, dua endpoint tulis ini juga dapat dipanggil **lewat API layanan
ini** (bukan hanya CLI): `POST /bookings`, `POST /bookings/{order_detail_id}/
cancel`, dan `POST /bookings/{order_detail_id}/replace` (§7.10). Pengamannya
sama berlapis: `AYO_WRITE_ENABLED=true`, `"confirm": true` di body, dan di
`AYO_ENV=production` juga `"confirm_production": true`. Setiap penulisan dicatat
di tabel audit `booking_writes`; `source_ref` (id pesanan dashboard) mencegah
pengiriman dobel.

Aturan §3.1 berlaku sama: URL, body, `token`, dan `signature` tidak pernah
dicetak atau di-log. Data pelanggan (`booker_name`, `booker_phone`,
`booker_email`) tidak dicetak oleh CLI — hanya `booking_id`, `date`,
`field_name`, dan `status`.

Catatan: query string bersarang yang kita bentuk **sama persis** dengan
langkah 2 dokumentasi. Signature contoh di dokumen (`87592e...`) tidak dapat
direproduksi dengan kunci/query string yang sama; HMAC dari query string
tersebut adalah `4f21e6...`. Kasus token-only cocok persis. Namun
`POST /create-reservation` dengan algoritma ini **berhasil** di sandbox
(2026-11-25, data dummy, `booking_id MN/1330/261125/0000001`), sehingga
algoritma tervalidasi dan contoh dokumen dianggap tidak konsisten.

**Status sumber (2026-11-28).** Open API resmi sandbox sudah teruji untuk
booking; production **belum** (secret dan key belum diminta ke AYO), dan
customer **belum tersedia** di sandbox. Karena itu operasi layanan saat ini
masih memakai sumber internal (§3.1 kalender, §3.6 pelanggan). Peralihan ke
Open API resmi untuk production adalah **M7**; pemilih `AYO_CALENDAR_SOURCE` /
`AYO_CUSTOMER_SOURCE` menjadi saklar migrasinya. Endpoint pelanggan internal
(`customer-lists`) memakai signature dengan **pola yang sama** dengan modul ini
(dihitung ulang tiap halaman) dan token `mobile_token` kalender.

### 3.8 Kelola lapangan (AVM internal, tulis)

Klien: `app/ayo_avm.py`. Ini jalur tulis **data lapangan**; jalur tulis lain
adalah Open API resmi (§3.7) dan single payment link (§3.9, rencana). Teruji
**sandbox** 2026-11-30 (venue `1330`); production **belum** (menunggu OD-12).
Bukti lengkap ada di `docs/API_CRM.md` §14.3.

**Endpoint** (host dari `AYO_AVM_BASE_URL`):

| Metode | Path | Fungsi |
|---|---|---|
| `POST` | `/api/v2/venue-owner/venue-field?signature=` | Simpan lapangan (create/update). Autentikasi cukup `mobile_token`; `signature` dikirim kosong |
| `GET` | `/api/v2/venue_booking/path?url_path=venue/{venue_id}/field-list&mobile_token=...` | Daftar lapangan (baca, untuk sinkronisasi lokal) |
| `GET` | `/api/v2/venue_booking/path?url_path=venue/{venue_id}/field/{field_id}&mobile_token=...` | Detail satu lapangan (baca, termasuk `specific_prices`) |
| `GET` | `/api/v2/venue_booking/path?url_path=venue/{venue_id}/operation-times&mobile_token=...` | Jadwal operasional venue (baca: `regular`/`specific`) |
| `POST` | `/api/v2/venue_booking/path_post?url_path=venue/{venue_id}/operation-times&signature=` | Simpan jadwal operasional venue (tulis, gerbang terpisah) |

Jadwal operasional venue di-cache lokal di tabel `operation_times`
(`regular`/`specific` JSON). `GET /operation-times` membaca cache (panggilan
pertama mengisi); `POST /operation-times/sync` dan `?refresh=true` memaksa
segar; `POST /operation-times` menyegarkan cache setelah tulis.

`{venue_id}` di sini adalah **venue AVM** (`AYO_AVM_VENUE_ID`, diturunkan dari
`AYO_ENV`: `1330` sandbox, `3749` production), bukan `AYO_VENUE_ID` kalender.

Endpoint detail hanya dipakai untuk membaca `specific_prices` (dan data form
edit lain) yang tidak ada di `field-list`. Endpoint ini read-only dan disetujui
pemilik 4 Desember 2026; jangan memanggil endpoint AVM lain.

`field-list` tidak memuat kunci top-level `sport_ids`/`field_type`/`field_mat_type`.
Pemetaan ke tabel lokal: `sports[].id` → `sport_ids`, `sports[].name` → `sport`,
`desc_points` judul `"Jenis lapangan"` → `field_type` dan `"Jenis Alas"` →
`field_mat_type` (§14.1 `docs/API_CRM.md`). `images[]` disimpan lengkap di
`fields.images`; `fields.image_ids` menyimpan ID berurutan menurut `priority`
(dipakai untuk `ordered_network_images`).

**Bentuk request simpan:**

- Update: `application/x-www-form-urlencoded`, body memuat `field_id`.
- Create: `multipart/form-data`, wajib satu file gambar pada part
  `images[0]` (PNG/JPEG valid).

Pasangan form (urutan penting) dibangun oleh `build_field_form`: `field_id`
(hanya update), `venue_id`, `name`, `description`, `sport_ids` (**string JSON**
mis. `[12]`), `field_type`, `field_mat_type`, `duration_per_session`,
`base_price`, `strike_price`, `specific_prices` (string JSON), `is_active`
(0/1), `is_duplicate`, `is_web` (`true`/`false`), `holiday_prices[...]`
(boolean ditulis `true`/`false`; dict/list bertingkat diratakan menjadi
`holiday_prices[0][holiday_price_data][0][title]`,
`...[times][0][price]`, `...[time_slots][0][hours][0][start]`, dst.),
`ordered_network_images[n][order]`, `ordered_network_images[n][id]` untuk
**semua** gambar, `mobile_token`, `special_notes`.

- Create: file gambar pada part `images[0]`, `images[1]`, ... (maksimal 10).
- Update: `image_ids` menentukan urutan gambar yang sudah ada; file baru pada
  `images[n]` membuat request menjadi `multipart/form-data`. Upload gambar baru
  saat update belum diuji ke AVM asli.
- `specific_prices`/`holiday_prices` dinormalisasi agar `field_id` dan
  `venue_id` selalu menunjuk ke lapangan/venue target.
- **Hapus:** endpoint yang sama dengan tambahan `delete_field=true` dan payload
  lengkap. `DELETE /fields/{field_id}` di layanan membangun payload dari baris
  lokal. AVM menolak bila masih ada jadwal aktif (`error:true`,
  `status_code:403`, pesan "Tidak dapat menghapus lapangan ..."); layanan
  memetakannya ke `409 field_has_active_schedule`. Setelah sukses baris lokal
  ditandai `deleted_at` (tidak dihapus fisik) dan `is_active=0`; sinkron
  berikutnya membersihkan tanda itu bila lapangan masih ada di AVM.

`field-list` tidak memuat `specific_prices`/`holiday_prices`/`special_notes`/
`is_duplicate`/`is_web`. Layanan menyimpannya di tabel `fields` saat dikirim
dashboard, lalu memakai nilai lokal itu untuk update parsial berikutnya agar
tidak mengirim daftar kosong dan mengosongkan harga di AVM.

**Klasifikasi respons** (`AvmClient._parse`): HTTP 401/403 → `AvmAuthError`;
body `status_code` 401/403 dengan pesan auth/kosong → `AvmAuthError`; body
401/403 dengan pesan bisnis (mis. hapus ditolak karena jadwal aktif) →
`AvmPayloadError`; pesan "Hak Akses" → `AvmAccessError` (token sah, tanpa akses
venue); `error:true` **atau** `status_code` bukan 200 → `AvmPayloadError`
(pesan AYO aman ditampilkan). Sukses **hanya** bila `error` bukan `true`
**dan** `status_code` 200. Respons create tidak memuat `field_id` baru; ID baru
ditebak dengan membandingkan `field-list` sebelum/sesudah simpan.

**Pengaman tulis:** `AVM_WRITE_ENABLED=false` (bawaan) → `POST /fields`,
`PATCH /fields/{field_id}`, dan `DELETE /fields/{field_id}` menjawab
`403 write_disabled` tanpa memanggil AYO.
Di `AYO_ENV=production`, `AVM_WRITE_ENABLED=true` tanpa `AVM_ALLOW_PRODUCTION=true`
membuat aplikasi **menolak start**.

Aturan §3.1 berlaku sama: URL, body, dan `mobile_token` tidak boleh dicetak atau
di-log (logger httpx/httpcore/urllib3 diset WARNING+).

### 3.9 Payment link (single dan multiple) (M9)

**Aturan wajib:** dashboard/aplikasi pemilik **tidak boleh** memanggil AYO
langsung. Semua akses payment link lewat REST API layanan ini; token AYO tidak
boleh diberikan ke dashboard/browser.

**Status:** endpoint baca dan pembuatan **single link** sudah diimplementasikan
dan diuji mock (`tests/test_payment_links.py`). **Teruji sandbox terbatas**
(6 Des 2026, venue `1330`): satu reservasi uji `1295913` + satu single link
`1951500`; harga rekomendasi `135000` dipakai sebagai nominal, status terbaca
`PENDING` dari daftar. Penolakan slot pending juga teruji sandbox: percobaan
kedua menghasilkan `409 payment_link_pending` (pesan “masih pending”).
**Multiple link** disetujui pemilik 7 Des 2026 dan **sudah diimplementasikan
serta teruji sandbox**: `1951501` (5 slot satu `reservation_id`), `1951502`
(5 slot `reservation_id` berbeda), `1951509` (via layanan, 2 slot), dan alur
end-to-end `UJI-ORDER-154352` (2 slot → link `1951511` → cancel satu slot →
link `CANCELLED` → link baru `1951512`). Production menunggu OD-13 dan
persetujuan pemilik. Validasi durasi booking juga ditambahkan: durasi satu
request harus sama dengan `session_duration` lapangan.

**Endpoint AYO** (host/token AVM, `signature` kosong; klien
`app/ayo_payment.py`):

| Metode | Path | Fungsi |
|---|---|---|
| `GET` | `/api/v2/venue-owner/payment-links` | Daftar link (filter tanggal/status, paginasi) |
| `GET` | `/api/v2/venue-owner/reservation-payment/get-recommended-price` | Harga rekomendasi per `reservation_time_id` |
| `GET` | `/api/v2/venue-owner/payment-expiry-time` | Opsi `expired_in` (jam) |
| `GET` | `/api/v2/venue-owner/venue-payment-link/check-tnc` | Cek TnC venue |
| `POST` | `/api/v2/venue-owner/reservation-payment/single-payment-link?signature=` | Buat satu link (satu slot) |
| `POST` | `/api/v2/venue-owner/reservation-payment/multiple-payment-link?signature=` | Buat satu link untuk beberapa slot (disetujui; implementasi menyusul) |

Jangan menjelajah endpoint payment lain. Cakupan: **single link** dan
**multiple link** (multiple disetujui 7 Des 2026).

**Ketentuan:**

- Nominal default dari `get-recommended-price`, bukan `total_price` lokal yang
  sering placeholder. `amount` eksplisit dari dashboard tetap diizinkan (DP).
- `expired_in` dikirim dalam jam (`value`, bukan `id`).
- `payment_link_type` single `"Hanya jadwal ini"` — jangan dinormalisasi.
- Timestamp lokal AYO (`created_at`, `transaction_date`, `expired_date`)
  dihasilkan dalam **WIB** (dibuktikan sandbox 6 Des 2026: `updated_at` UTC,
  field lain +7 jam). Respons API mengonversinya ke **WITA** (`AYO_TZ`);
  `updated_at` tetap UTC. Tabel audit menyimpan nilai mentah AYO.
- **Anti-dobel:** `source_ref` yang sudah pernah ditulis mengembalikan hasil
  tersimpan (`duplicate: true`) tanpa memanggil AYO lagi. Jejak disimpan di
  tabel `payment_links` per `payment_link_id`/`reservation_time_id`. AYO juga
  menolak slot yang masih punya link belum lunas; penolakan itu dipetakan
  menjadi `409 payment_link_pending`. Pesan AYO bisa berbentuk berbeda
  (“…belum dilunasi!” atau “…masih pending.”); keduanya dipetakan sama.
- Daftar AYO **tidak** memuat `reservation_time_id`, jadi pemeriksaan PENDING
  per slot belum bisa dilakukan sebelum create; andalkan penolakan AYO dan
  segarkan status lokal dari daftar.
- `GET /payment-links` memfilter `start_date`/`end_date` berdasarkan **tanggal
  link dibuat/transaksi**, bukan tanggal main. Untuk menemukan link sebuah
  reservasi, query rentang tanggal pembuatan link (mis. hari ini), bukan
  tanggal booking.
- `reservation_time_id` = `order_detail_id`/`id` reservasi. **Terverifikasi
  sandbox** 6 Des 2026: reservasi uji `1295913` (dibuat lewat Open API sandbox)
  berhasil dibuatkan link. Tetap jangan menebak untuk production.
- Gate `AYO_PAYMENT_WRITE_ENABLED=false` (bawaan); production juga menuntut
  `AYO_PAYMENT_ALLOW_PRODUCTION=true` dan `"confirm_production": true`.
- Endpoint baca tetap tersedia selama token AVM terisi.
- `mobile_token`, `random_token`, dan URL pembayaran tidak boleh masuk log
  atau tabel audit. Nomor telepon hanya diteruskan bila
  `AYO_EXPOSE_CUSTOMER_CONTACT=true`.
- Status link dapat berubah menjadi `FAILED` setelah `expired_date`
  terlewati (sandbox 6 Des 2026). Jangan menganggap `PENDING` satu-satunya
  status. **Cancel satu slot** pada multiple link membuat seluruh link
  `CANCELLED`; link baru untuk sesi tersisa boleh langsung dibuat (sandbox
  7 Des 2026).
- **Pembatalan reservasi saat link kedaluwarsa:** sandbox 6 Des 2026
  menunjukkan reservasi **tetap aktif** (`removed_at` NULL, status `MANUAL`)
  setelah link `FAILED`. Jadi jangan mengasumsikan AYO membatalkan reservasi
  otomatis. Alur bisnis (batalkan manual, buat link baru, atau biarkan) tetap
  menunggu keputusan pemilik (OD-13). Jangan mengotomatiskan pembatalan.

**Multiple link (diimplementasikan 7 Des 2026):**

- Untuk tiap slot, ambil `reservation_id` = `order_or_reservation_id` dari
  detail reservasi (`GET venue_booking/path`,
  `url_path=venue/{venue_id}/reservations-calendar/{id}&type=reservation`).
  Respons detail memuat nama/telepon/email pelanggan; layanan **hanya** mengambil
  ID dan nominal, tanpa menyimpan/melog data pribadi.
- Harga per slot dari `get-recommended-price` (`field_id`, `price`,
  `total_tax`).
- Payload AYO: `payment_link_name`, `expired_in`, `is_dp`, dan `reservations[]`
  dengan `reservation_time_id`, `reservation_id`,
  `payment_link_type="Hanya Jadwal Ini"`, `additional_services=[]`, `amount`,
  `field_id`, `field_price`, `total_tax`.
- Nominal **wajib** eksplisit: `amounts` per slot (single: `amount`). Tidak ada
  `total_amount` dan tidak ada pembagian rata. AYO menerima nominal ≠ harga
  rekomendasi (sandbox `1951513`). Total link = jumlah `amounts`; komponennya
  dihitung dashboard.
- Minimal 2 slot `(inferensi)`. Respons sukses belum tersedia di dokumen
  vendor; uji sandbox dengan jumlah slot minimal lebih dulu.
- Audit perlu peta link ↔ slot (tabel terpisah), karena satu `payment_link_id`
  mencakup banyak slot. Anti-dobel tetap satu link aktif per slot.

Dokumen rujukan: `docs/ayo-venue-owner-payment-link-api.md`; kontrak API
layanan: `docs/API_SERVICE.md` §5.5.

## 4. Model data (SQLite)

Pragma saat membuka koneksi: `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=30000`, `foreign_keys=ON`, `cache_size=-4096` (±4 MB per koneksi; koneksi dibuat per-thread dan VPS dipakai bersama aplikasi lain), `mmap_size=67108864` (64 MB, page cache berkas oleh OS), `temp_store=MEMORY`.

```sql
CREATE TABLE IF NOT EXISTS fields (
  field_id         INTEGER PRIMARY KEY,
  name             TEXT    NOT NULL,
  sport            TEXT,
  session_duration INTEGER NOT NULL DEFAULT 60,   -- menit
  open_time        TEXT    NOT NULL,              -- 'HH:MM'
  close_time       TEXT    NOT NULL,              -- 'HH:MM'
  updated_at       TEXT    NOT NULL,              -- UTC ISO 8601 'Z'
  -- Kolom manajemen (M8), diisi dari field-list AVM; ditambah lewat migrasi
  -- idempoten ALTER TABLE ADD COLUMN agar DB lama aman (tidak menghapus data).
  description      TEXT,
  base_price       INTEGER,
  strike_price     INTEGER,
  specific_prices  TEXT,                          -- JSON array harga khusus
  holiday_prices   TEXT,                          -- JSON array harga libur
  special_notes    TEXT,
  is_active        INTEGER,
  is_duplicate     INTEGER,
  is_web           INTEGER,
  field_type       TEXT,
  field_mat_type   TEXT,
  sport_ids        TEXT,                          -- JSON array, mis. '[12]'
  image_id         INTEGER,                       -- gambar utama (lama)
  images           TEXT,                          -- JSON array objek images[] AVM
  image_ids        TEXT,                          -- JSON array ID gambar berurutan
  deleted_at       TEXT,                          -- UTC ISO 8601 'Z'; NULL = tampil
  managed_at       TEXT                           -- UTC ISO 8601 'Z'
);

-- Cache jadwal operasional venue (jarang berubah).
CREATE TABLE IF NOT EXISTS operation_times (
  tenant_id  INTEGER NOT NULL DEFAULT 1,
  venue_id   INTEGER NOT NULL,
  regular    TEXT,                                -- JSON array hari
  specific   TEXT,                                -- JSON array pengecualian
  updated_at TEXT    NOT NULL,                    -- UTC ISO 8601 'Z'
  PRIMARY KEY (tenant_id, venue_id)
);

CREATE TABLE IF NOT EXISTS bookings (
  source         TEXT    NOT NULL,                -- 'order' | 'reservation' | 'unknown'
  booking_id     INTEGER NOT NULL,
  booking_date   TEXT    NOT NULL,                -- 'YYYY-MM-DD' (waktu lokal venue)
  field_id       INTEGER NOT NULL,
  start_time     TEXT    NOT NULL,                -- 'HH:MM'
  end_time       TEXT    NOT NULL,
  customer       TEXT    NOT NULL DEFAULT '',
  customer_id    INTEGER NOT NULL DEFAULT 0,      -- user_id AYO; 0 = reservasi manual/tamu
  status         TEXT    NOT NULL DEFAULT '',
  price          INTEGER NOT NULL DEFAULT 0,
  payment_method TEXT    NOT NULL DEFAULT '',
  payment_rule   TEXT    NOT NULL DEFAULT '',
  addons         TEXT    NOT NULL DEFAULT '',
  created_at     TEXT,                            -- dari AYO (UTC)
  raw            TEXT    NOT NULL,                -- JSON mentah
  first_seen_at  TEXT    NOT NULL,
  updated_at     TEXT    NOT NULL,
  removed_at     TEXT,                            -- NULL = aktif
  PRIMARY KEY (source, booking_id)
);
CREATE INDEX IF NOT EXISTS idx_bookings_date_field ON bookings (booking_date, field_id);
CREATE INDEX IF NOT EXISTS idx_bookings_customer ON bookings (customer_id);

CREATE TABLE IF NOT EXISTS booking_events (
  id           INTEGER PRIMARY KEY AUTOINCREMENT, -- AUTOINCREMENT: nomor tidak dipakai ulang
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
CREATE INDEX IF NOT EXISTS idx_events_ts ON booking_events (ts);

CREATE TABLE IF NOT EXISTS date_sync (
  booking_date    TEXT PRIMARY KEY,
  last_ok_at      TEXT,                -- UTC; NULL = belum pernah berhasil
  last_attempt_at TEXT,
  fail_count      INTEGER NOT NULL DEFAULT 0,
  last_error      TEXT NOT NULL DEFAULT ''   -- hanya nama kelas error/kode, tanpa URL atau token
);

CREATE TABLE IF NOT EXISTS sync_state (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
-- key yang dipakai: auth_ok ('1'/'0'), last_success_at, last_error, baseline_done ('1'),
--                   seen_statuses (JSON array string), token_mtime,
--                   customers_auth_ok, customers_last_error, customers_last_full_at,
--                   customers_last_light_at, customers_total (lihat §5.7)

-- Hanya terisi bila AYO_CUSTOMER_ENABLED=true. Berisi DATA PRIBADI.
CREATE TABLE IF NOT EXISTS customers (
  customer_id             INTEGER PRIMARY KEY,     -- id AYO = bookings.customer_id
  name                    TEXT    NOT NULL DEFAULT '',
  first_name              TEXT    NOT NULL DEFAULT '',
  username                TEXT    NOT NULL DEFAULT '',
  email                   TEXT    NOT NULL DEFAULT '',
  phone                   TEXT    NOT NULL DEFAULT '',
  latest_booking_date     TEXT,                    -- 'YYYY-MM-DD' dari AYO
  total_booking_success   INTEGER NOT NULL DEFAULT 0,
  total_booking_cancelled INTEGER NOT NULL DEFAULT 0,
  is_deleted_account      INTEGER NOT NULL DEFAULT 0,
  deleted_date            TEXT,
  raw                     TEXT    NOT NULL,
  first_seen_at           TEXT    NOT NULL,
  updated_at              TEXT    NOT NULL,        -- hanya berubah bila kolom terlacak berubah
  missed_syncs            INTEGER NOT NULL DEFAULT 0,
  removed_at              TEXT                     -- NULL = masih ada di daftar AYO
);
CREATE INDEX IF NOT EXISTS idx_customers_name ON customers (name COLLATE NOCASE);
```

Aturan data:

- Kunci booking: `(source, booking_id)`.
- Waktu sistem (`*_at`) UTC format `YYYY-MM-DDTHH:MM:SSZ`.
- Dilarang menghapus baris `bookings`. Hanya `removed_at` yang diisi atau dikosongkan.
- `booking_events` dihapus setelah `EVENT_RETENTION_DAYS` (pembersihan satu kali per hari).

### 4.1 Tabel audit payment link (M9)

```sql
CREATE TABLE IF NOT EXISTS payment_links (
  tenant_id           INTEGER NOT NULL DEFAULT 1,
  payment_link_id     INTEGER NOT NULL,          -- id dari AYO
  reservation_time_id INTEGER,
  order_detail_id     INTEGER,                   -- NULL bila belum terbukti
  source_ref          TEXT,                      -- id pesanan dashboard (anti-dobel)
  amount              INTEGER,
  expired_in          INTEGER,                   -- jam
  status              TEXT NOT NULL DEFAULT 'PENDING',  -- 'CREATED' lalu disegarkan dari AYO
  expired_date        TEXT,
  booking_date        TEXT,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL,
  raw                 TEXT NOT NULL,              -- ringkasan aman, tanpa token/URL/telepon
  PRIMARY KEY (tenant_id, payment_link_id)
);
```

- Baris tidak pernah dihapus. Status diperbarui bila daftar payment link AYO
  menyebutkan `payment_link_id` yang sama.
- `raw` **tidak** memuat `mobile_token`, `random_token`, URL pembayaran, atau
  nomor telepon pelanggan.
- `source_ref` tidak unik di skema (satu pesanan bisa punya beberapa link
  setelah link lama kedaluwarsa); pencarian duplikat memakai baris terbaru.

## 5. Sinkronisasi

### 5.1 Jendela rolling

Setiap tick, hitung `today = venue_now().date()`. Tanggal target = `today - 1` sampai `today + WINDOW_DAYS - 1`. Karena dihitung ulang tiap tick, pergeseran tengah malam terjadi otomatis. Tanggal di luar jendela tidak diambil lagi, tetapi datanya tetap tersimpan.

### 5.2 Interval per tanggal

| Offset terhadap hari ini | Interval (bawaan) |
|---|---|
| -1 (kemarin) | 3600 s (`AYO_POLL_YESTERDAY`) |
| 0 dan +1 | 60 s (`AYO_POLL_NEAR`) |
| +2 sampai +6 | 300 s (`AYO_POLL_MID`) |
| +7 sampai +29 | 3600 s (`AYO_POLL_FAR`) |

Tambahkan jitter acak 0 sampai 10% pada interval saat menghitung jatuh tempo. Perkiraan beban latar belakang: ± 3-4 request per menit (12 Des 2026 dipadatkan agar ketersediaan hari ini/besok jarang perlu diambil ulang saat diminta).

### 5.3 Scheduler

Tugas latar belakang yang dimulai di `lifespan` aplikasi dan berhenti bersih saat SIGTERM:

1. Setiap 5 detik: tentukan tanggal jatuh tempo, yaitu `last_ok_at` kosong, atau `now - last_ok_at ≥ interval`, dan bukan sedang dalam masa backoff (§5.4).
2. Proses tanggal jatuh tempo berurutan dari offset terkecil, dengan jeda 0,5 detik antar request.
3. Untuk tiap tanggal panggil `fetch_and_apply(date)`, fungsi bersama yang juga dipakai `/schedule/availability` (§6.5).
4. Sekali per jam: periksa apakah seluruh tanggal jendela pernah berhasil; jika ya dan `baseline_done` belum `1`, set `baseline_done=1`. Sekali per hari: hapus event lama.
5. Mode CLI `python -m app.sync --once`: ambil seluruh jendela sekali berurutan, set baseline bila semua berhasil, cetak ringkasan (jumlah booking, error), kode keluar 0 bila semua sukses.

### 5.4 Kegagalan

**FetchError**: naikkan `fail_count` tanggal itu; tunggu `min(300, 5 × 2^fail_count)` detik sebelum mencoba tanggal itu lagi. Jika 3 kegagalan berturut-turut terjadi pada tanggal berbeda, jeda seluruh polling 60 detik. Reset `fail_count` ke 0 saat sukses. Data lama tetap dipakai.

**AuthError**:

- Set `sync_state.auth_ok='0'` dan catat `last_error` (tanpa token atau URL).
- Hentikan polling latar belakang. Periksa mtime `AYO_TOKEN_FILE` tiap 15 detik; coba lagi segera jika berubah, atau otomatis tiap 600 detik.
- Pengambilan ulang di `/schedule/availability` juga ditunda (tidak memanggil AYO) selama `auth_ok='0'`, kecuali mtime token berubah.
- Saat satu pengambilan berhasil: `auth_ok='1'`.
- Data tidak boleh dihapus atau ditandai `removed`.

### 5.5 Batas laju ke AYO (ketat)

- Maksimal **3** request bersamaan (semaphore global untuk latar belakang dan `/schedule/availability`).
- Polling latar belakang berurutan, jeda 0,5 detik.
- Pengambilan ulang saat dicek: maksimal satu per tanggal per `AVAIL_MAX_AGE` (30 detik), dengan jeda minimum `AVAIL_MIN_RETRY` setelah kegagalan.
- Pengambilan yang berhasil (dari sumber mana pun) memperbarui `last_ok_at`, sehingga polling latar belakang melewati tanggal itu sampai jatuh tempo berikutnya.
- Dilarang menaikkan batas ini tanpa persetujuan pemilik.

### 5.6 Algoritma `apply_snapshot(date, data, emit_events)`

Satu transaksi per pemanggilan. Hanya dipanggil setelah respons lolos §3.3.

1. Untuk tiap lapangan `f` di `data`: upsert `fields` (nama, olahraga, durasi sesi, `open_time`/`close_time` dari `f.start_time`/`f.end_time`). Catat `fields_seen`. Sinkron kalender **tidak** menyentuh kolom manajemen (M8, §3.8); sebaliknya, sinkron `field-list` (§7.9) **tidak** menimpa `open_time`/`close_time`. Nilai `open_time`/`close_time` ini kini hanya **fallback** untuk ketersediaan; jam efektif per tanggal diambil dari `operation-times` (§6.6).
2. Untuk tiap booking `b` pada `f.data`: normalisasi (§3.5), tambahkan kunci ke `present`, lalu:
   - Tidak ada di DB → `INSERT`; event `created`.
   - Ada, dan `removed_at` terisi → `UPDATE`, kosongkan `removed_at`; event `restored`.
   - Ada, dan salah satu kolom terlacak berbeda → `UPDATE` (`updated_at` = sekarang); event `updated`.
   - Ada dan identik → tidak ada perubahan (jangan menulis).
   - Kolom terlacak: `booking_date, field_id, start_time, end_time, customer, customer_id, status, price, payment_method, payment_rule, addons`. Kolom `raw` selalu diperbarui bila baris ditulis.
   - Catat `status` ke `seen_statuses` jika baru.
3. Penandaan hilang: untuk tiap `fid` di `fields_seen`, ambil booking aktif (`removed_at IS NULL`) dengan `booking_date = date` dan `field_id = fid`. Yang kuncinya tidak ada di `present` → isi `removed_at`; event `removed`. **Lapangan yang tidak ada di respons tidak diproses** pada langkah ini.
4. Event hanya ditulis bila `emit_events` (yaitu `baseline_done = '1'`).
5. Perbarui `date_sync` (`last_ok_at`, `last_attempt_at`, `fail_count=0`) dan `sync_state` (`last_success_at`, `auth_ok='1'`) dalam transaksi yang sama.

Booking yang pindah tanggal (kunci sama, `booking_date` berbeda): ditangani sebagai `updated` pada tanggal baru. Jika tanggal lama diproses lebih dulu, ia sempat `removed`, lalu `restored` saat tanggal baru diproses. Perilaku ini dapat diterima.

### 5.7 Sinkronisasi pelanggan (hanya bila `AYO_CUSTOMER_ENABLED=true`)

Berjalan sebagai tugas latar belakang **terpisah** dari scheduler kalender, dengan status auth dan kegagalan sendiri (`sync_state.customers_*`). Token pelanggan yang ditolak atau gangguan endpoint pelanggan **tidak boleh** mengganggu sinkronisasi kalender, dan sebaliknya.

| Mode | Frekuensi | Isi | Efek |
|---|---|---|---|
| Ringan | `AYO_CUSTOMER_LIGHT_POLL` (900 s) | Halaman pertama saja (`start_from=0`) | Upsert; **tidak** menandai hilang |
| Penuh | `AYO_CUSTOMER_FULL_POLL` (21600 s) | Seluruh halaman | Upsert dan penandaan hilang |

Sinkronisasi penuh dijalankan segera saat layanan pertama kali aktif (`customers_last_full_at` kosong), lalu berkala.

Langkah sinkronisasi penuh:

1. Ambil halaman berurutan. `start_from` berikutnya = `start_from` sebelumnya **ditambah jumlah baris yang benar-benar diterima** (bukan `limit`), agar tidak ada baris terlewat bila AYO memotong `limit`. Berhenti saat halaman kosong atau jumlah ID unik ≥ `total`. Batas pengaman: 500 halaman.
2. Jeda 1 detik antar halaman; satu halaman setiap kali (tidak paralel).
3. Kumpulkan semua baris di memori dan deduplikasi per `id` (paginasi offset dapat bergeser bila data berubah di tengah proses).
4. Jika **satu** halaman gagal (FetchError, AuthError, atau respons tidak valid), buang seluruh hasil. Tidak ada perubahan database.
5. Jika sukses, dalam satu transaksi: upsert semua baris (tulis hanya bila kolom terlacak berubah, dan `updated_at` diisi saat itu); yang ada → `missed_syncs = 0` dan `removed_at = NULL`; yang tidak ada dalam hasil → `missed_syncs += 1`, dan bila `missed_syncs ≥ 2` → isi `removed_at`.
6. Simpan `customers_last_full_at` dan `customers_total`.

Aturan "hilang setelah dua sinkronisasi penuh berturut-turut" mencegah penandaan keliru akibat pergeseran halaman.

Kolom terlacak: `name, first_name, username, email, phone, latest_booking_date, total_booking_success, total_booking_cancelled, is_deleted_account, deleted_date`.

Kegagalan:

- `FetchError`: backoff `min(900, 30 × 2^n)` detik.
- `AuthError`: `customers_auth_ok = '0'`; berhenti; coba lagi tiap 600 detik atau saat mtime file token pelanggan berubah.

Batas laju: satu request pelanggan berjalan pada satu waktu. Perkiraan beban: sekitar 4 request per jam (ringan) ditambah `ceil(total / N) + 1` request per 6 jam (penuh), contoh 12 request per 6 jam untuk 529 pelanggan dengan N = 50. Ukuran halaman awal 50; naikkan hanya setelah terbukti diterima AYO dan atas persetujuan pemilik (OD-11). Jika AYO menolak atau memotong `limit` secara diam-diam, laporkan ke pemilik. Dilarang menaikkan frekuensi tanpa persetujuan.

## 6. Ketersediaan

### 6.1 Masukan

- `date` (`YYYY-MM-DD`), `time` (`HH:MM`), `duration` (menit, bilangan bulat 15 sampai 480; bawaan = `session_duration` lapangan), `field_id` (opsional, boleh berulang).
- Interval yang diminta: `[time, time + duration)` pada `date`, setengah terbuka.
- `date` lebih dari `today + WINDOW_DAYS - 1` → error `date_out_of_window` (422). `date` sebelum hari ini → semua lapangan berstatus `past` (200).

### 6.2 Status per lapangan

Dievaluasi berurutan; yang pertama cocok menang:

| Urutan | Status | Syarat |
|---|---|---|
| 1 | `past` | `date < today`, atau `date == today` dan `time < venue_now().time` |
| 2 | `closed` | Interval tidak seluruhnya berada dalam salah satu rentang jam efektif venue (§6.6). Fallback: `[open_time, close_time]` lapangan |
| 3 | `unknown` | Lapangan tidak ada di `fields`; atau tanggal belum pernah berhasil diambil; atau data lebih tua dari `AVAIL_STALE_LIMIT` |
| 4 | `booked` | Ada booking yang menempati slot dan tumpang tindih (§6.3) |
| 5 | `available` | Selain itu |

Tumpang tindih (setengah terbuka): `req_start < b.end_time` **dan** `b.start_time < req_end`. Booking yang bersebelahan (selesai tepat saat permintaan mulai) **tidak** bertumpang tindih.

### 6.3 Booking yang menempati slot

Booking menempati slot bila `removed_at IS NULL` **dan** `UPPER(status)` tidak termasuk `AYO_FREE_STATUSES`. Status yang tidak dikenal dianggap menempati slot (aman). Nilai status yang pernah terlihat dicatat di `sync_state.seen_statuses` agar pemilik dapat memvalidasi OD-4. Saat ini hanya `MANUAL` dan `FINISHED` yang terbukti ada. Catatan: daftar pelanggan AYO memuat `total_booking_cancelled` > 0, jadi pembatalan memang terjadi, tetapi contoh kalender belum menunjukkan baris berstatus batal. Kemungkinannya booking batal menghilang dari kalender (ditangani sebagai `removed`) atau tampil dengan status yang belum terlihat. Validasi dengan data nyata (OD-4, OD-7).

### 6.4 `next_available` untuk lapangan `booked`

Waktu mulai paling awal setelah `time`, pada kelipatan `session_duration` dari jam buka rentang efektif, saat lapangan bebas selama `duration` dan interval itu berakhir sebelum atau tepat pada jam tutup rentang. `null` bila tidak ada pada hari itu.

### 6.5 Kesegaran data dan pembagian pengambilan (coalescing)

Prosedur `ensure_fresh(date, force=False)` dipanggil di awal setiap `/schedule/availability` dan `/schedule/availability/day`. Bawaannya **stale-while-revalidate**: permintaan tidak pernah ditahan menunggu AYO bila data tersimpan sudah ada (dipadatkan 12 Des 2026 karena dashboard menunggu ±0,6 detik tiap halaman).

1. `age = now - date_sync.last_ok_at` (`last_ok_at` kosong = belum pernah ada data).
2. Jika `age ≤ AVAIL_MAX_AGE` dan tidak `force` → `data_source = "cache"`, selesai.
3. Jika `auth_ok = '0'` (dan token tidak berubah), atau `now - last_attempt_at < AVAIL_MIN_RETRY` → jangan memanggil AYO; lanjut ke langkah 5. Pengecualian: `force=True` (permintaan eksplisit `refresh=true`) **melewati** jeda `AVAIL_MIN_RETRY` agar tombol "muat ulang" dashboard benar-benar mengambil data baru — kecuali tanggal itu sedang gagal berulang (`fail_count > 0`), supaya AYO yang bermasalah tidak dihujani permintaan.
4. Menentukan apakah pemanggil menunggu:
   - **Menunggu** bila `force=True` (dashboard meminta data live lewat `refresh=true`) **atau** tanggal itu belum punya data sama sekali (`last_ok_at` kosong).
   - **Tidak menunggu** (data tersimpan dipakai) bila data sudah ada dan `force=False`: pengambilan dijalankan di belakang, pemanggil menjawab `data_source = "stale"` seketika.
5. Pengambilan memakai peta `in_flight[date]`: berapa pun jumlah pemanggil bersamaan, hanya **satu** request ke AYO per tanggal (koalesensi). Task yang tidak ditunggu memasang pengawas kegagalan sendiri agar `auth_ok`/backoff tetap tercatat.
6. Hasil untuk pemanggil yang menunggu: sukses → `data_source = "live"`; gagal atau timeout (`AVAIL_FETCH_TIMEOUT`) → pakai data tersimpan dan `age ≤ AVAIL_STALE_LIMIT` → `"stale"`, selebihnya status `unknown` (§6.2).

`fetch_and_apply` yang sama dipakai scheduler (§5.3), dengan kunci per tanggal (`asyncio.Lock`) agar dua pengambilan untuk tanggal yang sama tidak berjalan bersamaan.

### 6.6 Sumber jam operasional (`operation-times`)

Jam buka/tutup efektif diambil dari **cache jadwal operasional venue** (tabel `operation_times`, dibaca dari AVM `operation-times`), bukan dari kolom `fields.open_time`/`close_time`. Jadwal ini **per hari** (mis. Minggu bisa berbeda dari Senin–Sabtu) dan bisa memuat lebih dari satu rentang per hari.

- `specific` (per tanggal) menang atas `regular` (per hari). `is_open=false` → venue tutup (semua `closed`).
- `fields.open_time`/`close_time` **hanya fallback** bila cache `operation_times` belum ada, agar ketersediaan tidak kosong.
- Jalur ketersediaan **tidak** memanggil AYO: cukup membaca satu baris cache. Penyegaran cache dilakukan berkala (`AYO_OPERATION_TIMES_POLL`, bawaan 21600 dtk) dan lewat `GET /operation-times?refresh=true` / `POST /operation-times/sync`.
- `next_available` dihitung dari rentang efektif; slot hanya dibangun di dalam rentang.
- Query booking diambil **satu kali** untuk semua lapangan per tanggal (bukan per lapangan).

## 7. API

Base URL produksi: `https://api.fitcitypadel.com`
Dasar: JSON, UTF-8. Seluruh endpoint kecuali `/health` dan webhook (§7.8) memerlukan header `X-API-Key`. Perbandingan kunci wajib waktu-konstan (`hmac.compare_digest`).

| Method | Path | Fungsi | Bagian |
|---|---|---|---|
| GET | `/health` | Status sinkronisasi: `ok`, `stale`, `auth_failed` (tanpa kunci) | 7.1 |
| GET | `/meta` | Lingkungan aktif (sandbox/production), venue, dan saklar tulis untuk dashboard | 7.1a |
| GET | `/fields` | Daftar lapangan (opsional `detail=true`) | 7.2 |
| GET | `/schedule` | Jadwal per rentang tanggal | 7.3 |
| GET | `/changes?since=` | Sinkronisasi inkremental memakai nomor urut event | 7.4 |
| GET | `/schedule/availability` | Status tiap lapangan untuk tanggal, jam, dan durasi; mengambil ulang tanggal terkait dari AYO bila data lebih tua dari 30 detik (satu pengambilan dibagi bersama, batas tunggu pendek) | 7.5, 6.5 |
| GET | `/schedule/availability/day` | Seluruh slot satu hari per lapangan | 7.6 |
| GET | `/customer` | Daftar pelanggan (akun AYO dan tamu) | 7.7 |
| POST | `/webhooks/ayo/{token}` | Penerima notifikasi booking dari AYO (autentikasi sendiri, tanpa `X-API-Key`) | 7.8 |
| POST | `/fields/sync` | Segarkan tabel `fields` lokal dari AYO (`field-list`) | 7.9 |
| POST | `/fields` | Tambah lapangan (tulis ke AYO; gate `AVM_WRITE_ENABLED`) | 7.9 |
| PATCH | `/fields/{field_id}` | Ubah lapangan (tulis ke AYO; gate `AVM_WRITE_ENABLED`) | 7.9 |
| POST | `/bookings` | Buat booking manual (reservasi) lewat AYO Open API; gate `AYO_WRITE_ENABLED` + `confirm`; `order_ref` opsional untuk mengelompokkan beberapa sesi | 7.10 |
| POST | `/bookings/{order_detail_id}/cancel` | Batalkan reservasi lewat AYO Open API; gate `AYO_WRITE_ENABLED` + `confirm` | 7.10 |
| POST | `/bookings/cancel-order` | Batalkan beberapa slot satu order (`order_detail_ids` atau `order_ref`); kembalikan `refund_amount` per slot | 7.10 |
| POST | `/bookings/{order_detail_id}/replace` | Ubah booking = batal lalu buat ulang; gate `AYO_WRITE_ENABLED` + `confirm` | 7.10 |
| GET | `/payment-links` | Daftar payment link venue (baca) | 7.11 |
| GET | `/payment-links/recommended-price` | Harga rekomendasi satu slot (baca) | 7.11 |
| GET | `/payment-links/expiry-options` | Opsi masa berlaku link (baca) | 7.11 |
| GET | `/payment-links/tnc` | Status TnC payment link venue (baca) | 7.11 |
| POST | `/payment-links` | Buat **single** payment link; gate `AYO_PAYMENT_WRITE_ENABLED` + `confirm` | 7.11 |

Path dengan dan tanpa garis miring akhir (`/schedule` dan `/schedule/`) wajib dilayani langsung **tanpa redirect**, karena redirect dapat menghilangkan header `X-API-Key` pada sebagian klien HTTP. Rute `/schedule/availability` dan `/schedule/availability/day` tidak boleh bentrok dengan `/schedule`.

Format error:

```json
{ "error": { "code": "invalid_parameter", "message": "Parameter 'time' harus berformat HH:MM." } }
```

| HTTP | `code` | Kapan |
|---|---|---|
| 401 | `unauthorized` | Kunci tidak ada atau salah |
| 400 | `confirm_required` | Endpoint tulis booking tanpa `"confirm": true` |
| 403 | `feature_disabled` | `GET /customer` dipanggil saat `AYO_EXPOSE_CUSTOMER=false` |
| 403 | `write_disabled` | Endpoint tulis saat saklar mati: `POST /fields`/`PATCH /fields/{id}` (`AVM_WRITE_ENABLED=false`), booking (`AYO_WRITE_ENABLED=false`), atau payment link (`AYO_PAYMENT_WRITE_ENABLED=false`) |
| 403 | `confirm_production_required` | Endpoint tulis booking/payment link saat `AYO_ENV=production` tanpa `"confirm_production": true` |
| 403 | `payment_production_disabled` | `POST /payment-links` di production tanpa `AYO_PAYMENT_ALLOW_PRODUCTION=true` |
| 403 | `ayo_no_access` | Token AYO sah tetapi tidak punya hak akses ke venue |
| 404 | `not_found` | `PATCH /fields/{id}` atau `POST /bookings` untuk lapangan yang tidak ada di tabel lokal |
| 409 | `slot_taken` | `POST /bookings`/`replace`: slot sudah terisi booking aktif lain |
| 409 | `payment_link_pending` | `POST /payment-links`: AYO menolak karena slot masih punya link belum lunas |
| 422 | `invalid_parameter` | Parameter tidak valid |
| 422 | `date_out_of_window` | Tanggal melebihi jendela (hanya untuk `/schedule/availability*`) |
| 422 | `image_required` | Create/update lapangan tanpa gambar (`image` atau `image_id`) |
| 422 | `ayo_rejected` | Payload ditolak AYO (pesan AYO ditampilkan apa adanya) |
| 502 | `ayo_auth_failed` | Token/kredensial AYO ditolak/kedaluwarsa (kelola lapangan atau Open API) |
| 502 | `ayo_unavailable` | Gagal menghubungi AYO |
| 503 | `service_unavailable` | Database tidak dapat diakses |
| 503 | `ayo_token_missing` | Berkas token AYO belum ada/kosong |
| 503 | `ayo_not_configured` | Kredensial Open API (`AYO_API_TOKEN`/`AYO_PRIVATE_KEY`) belum diisi |
| 500 | `internal_error` | Kesalahan tak terduga (pesan generik, tanpa detail internal) |

### 7.1 `GET /health` (tanpa kunci)

```json
{ "status": "ok", "auth_ok": true, "last_success_at": "2026-11-23T02:10:05Z", "baseline_done": true, "version": "1.0.0",
  "customers": { "enabled": true, "auth_ok": true, "last_full_sync_at": "2026-11-23T00:00:00Z" } }
```

`status`: `auth_failed` bila `auth_ok = 0`; `stale` bila tidak ada keberhasilan dalam 15 menit; selain itu `ok`. HTTP 200 untuk ketiganya; 503 hanya bila database tidak dapat diakses. `status` hanya menilai sinkronisasi **kalender** pada DB serve. Blok `production_sync` (muncul di mode sandbox) melaporkan status sync kalender produksi di DB terpisah, sehingga pemilik tetap tahu data produksi terkumpul. Blok `customers` melaporkan sinkronisasi pelanggan secara terpisah (`enabled: false` bila dimatikan; `auth_ok` dan `last_full_sync_at` bernilai `null` bila belum pernah berjalan). `/health` tidak pernah memuat data pelanggan (termasuk jumlah).

### 7.1a `GET /meta` (butuh kunci)

Identitas lingkungan aktif untuk dashboard. **Dashboard wajib memakai `env`
dari endpoint ini** untuk memilih kumpulan data sandbox/production; jangan
menebak dari `field_id`.

```json
{ "env": "sandbox", "venue_id": 1330, "timezone": "Asia/Makassar",
  "window_days": 30, "booking_write_enabled": true,
  "field_write_enabled": false, "payment_write_enabled": false,
  "fields_count": 9 }
```

`env` = `sandbox` atau `production`; `venue_id` = venue AVM lingkungan aktif;
`fields_count` = jumlah lapangan di DB serve mode aktif. Bila endpoint gagal,
dashboard menampilkan "mode tidak diketahui" dan memblokir penulisan. Rincian
ada di `docs/API_SERVICE.md` §3.1a.

### 7.2 `GET /fields`

```json
{ "env": "sandbox",
  "fields": [ { "field_id": 10479, "name": "Lapangan A", "sport": "Padel",
                "session_duration": 60, "open_time": "07:00", "close_time": "22:00" } ] }
```

`env` dan header `X-AYO-Env` (ada di semua respons) menyatakan lingkungan aktif.
Dashboard wajib mencocokkannya dengan `/meta` sebelum menulis mirror lapangan;
bila berbeda, batalkan sync. Jangan menebak dari `field_id`.

Dengan `detail=true`, tiap lapangan menambah kolom manajemen (M8):
`description`, `base_price`, `strike_price`, `specific_prices`,
`holiday_prices`, `special_notes`, `is_active`, `is_duplicate`, `is_web`,
`field_type`, `field_mat_type`, `sport_ids`, `image_id`, `managed_at`. Tanpa
`detail`, bentuk lama dipertahankan (kompatibel) dan **tidak memuat harga**.
Juga `image_url` (URL gambar utama) dan `images[]` (tiap objek diberi `url`):
URL penuh = `AYO_IMAGE_BASE_URL` + `image` (bawaan `https://asset.ayo.co.id`);
path `assets/...` adalah aset bawaan AYO sehingga tidak diberi `url`.

### 7.3 `GET /schedule`

Parameter: `from` (bawaan hari ini), `to` (bawaan `from + 29`), `field_id` (berulang, opsional), `include_removed` (bawaan `false`). Rentang maksimal 62 hari. Urutan: tanggal, jam mulai, lapangan.

```json
{ "from": "2026-11-23", "to": "2026-12-22", "count": 1,
  "bookings": [ { "source": "order", "booking_id": 10054526, "date": "2026-11-23",
                  "field_id": 10479, "field_name": "Lapangan A",
                  "start_time": "08:00", "end_time": "09:00",
                  "customer_id": 607776, "customer": "Nama Samaran", "status": "FINISHED", "price": 150000,
                  "payment_method": "", "payment_rule": "BAYAR LUNAS", "addons": "",
                  "created_at": "2026-11-21T14:16:02.000000Z",
                  "updated_at": "2026-11-21T14:20:00Z", "removed": false } ] }
```

`customer` dan `customer_id` dihilangkan bila `AYO_EXPOSE_CUSTOMER=false`. Dilayani di `/schedule` maupun `/schedule/` (tanpa redirect).

### 7.4 `GET /changes`

Parameter: `since` (bilangan bulat, bawaan 0), `limit` (1 sampai 1000, bawaan 500). Mengembalikan event dengan `id > since`, urut naik.

```json
{ "events": [ { "id": 42, "ts": "2026-11-23T03:00:00Z", "event": "updated",
                "source": "reservation", "booking_id": 19708835, "date": "2026-11-24",
                "field_id": 10479, "start_time": "07:00", "end_time": "08:00", "status": "MANUAL" } ],
  "next_since": 42, "latest_event_id": 57, "has_more": true }
```

Pola konsumsi: ambil `/schedule` penuh sekali, simpan `latest_event_id`, lalu panggil `/changes?since=...` berkala (30 sampai 60 detik) dan perbarui baris terkait. Bila ada keraguan, ambil ulang `/schedule`.

### 7.5 `GET /schedule/availability`

Contoh: `/schedule/availability?date=2026-11-23&time=08:00&duration=60`

```json
{ "date": "2026-11-23", "time": "08:00", "duration_minutes": 60,
  "checked_at": "2026-11-23T02:15:30Z", "data_age_seconds": 3, "data_source": "live",
  "fields": [
    { "field_id": 10479, "name": "Lapangan A", "status": "available" },
    { "field_id": 10480, "name": "Lapangan B", "status": "booked", "next_available": "10:00" },
    { "field_id": 10481, "name": "Lapangan C", "status": "closed" } ] }
```

Status: `available`, `booked`, `closed`, `past`, `unknown`. **Tidak memuat nama pelanggan.**

`data_source`:

| Nilai | Arti |
|---|---|
| `live` | Baru diambil dari AYO pada permintaan ini (pemanggil menunggu) |
| `cache` | Data tersimpan masih segar (`age ≤ AVAIL_MAX_AGE`) |
| `stale` | Data tersimpan sudah lebih tua dari `AVAIL_MAX_AGE`; dipakai dan disegarkan di belakang |

Parameter `refresh=true` (kedua endpoint ketersediaan) memaksa pemanggil menunggu pengambilan AYO dan mengembalikan `data_source = "live"`. Dipakai untuk tombol "muat ulang" di dashboard; jangan dipakai pada setiap pemuatan halaman.

### 7.6 `GET /schedule/availability/day`

Parameter: `date`, `duration` (opsional), `field_id` (opsional). Slot dibangun di dalam rentang jam efektif venue untuk tanggal itu (§6.6) dengan langkah `session_duration`; fallback ke `open_time`/`close_time` lapangan bila cache `operation-times` kosong. Memakai aturan status §6.2.

Selain `date`/`data_age_seconds`/`data_source`/`fields`, respons memuat jam efektif: `schedule_source` (`operation_times` atau `fields`), `schedule_updated_at` (waktu cache AYO, bila ada), dan `hours` (daftar `{open, close}`, bisa lebih dari satu) bila `schedule_source = operation_times`. Dashboard sebaiknya memakai `hours`/`slots[]` ini sebagai sumber grid, bukan nilai tunggal dari `GET /fields`.

```json
{ "date": "2026-11-23", "data_age_seconds": 3, "data_source": "cache",
  "schedule_source": "operation_times", "schedule_updated_at": "2026-12-05T05:00:00Z",
  "hours": [ { "open": "08:00", "close": "22:00" } ],
  "fields": [ { "field_id": 10479, "name": "Lapangan A",
                "slots": [ { "start": "08:00", "end": "09:00", "status": "booked" },
                           { "start": "09:00", "end": "10:00", "status": "available" } ] } ] }
```

Aplikasi dapat menurunkan daftar "jam yang masih punya lapangan kosong" dari respons ini.

### 7.7 `GET /customer`

Daftar pelanggan. Mengikuti `AYO_EXPOSE_CUSTOMER` (bila `false` → 403 `feature_disabled`).

**Himpunan pelanggan** (gabungan tiga sumber):

- (a) **Akun AYO**: semua baris `customers` yang `removed_at`-nya kosong (hanya bila sinkronisasi §5.7 aktif).
- (b) **Akun AYO dari booking**: `customer_id > 0` pada `bookings` yang belum ada di `customers` (misalnya sinkronisasi pelanggan belum aktif, atau pelanggan baru). Hanya nama dari booking yang tersedia.
- (c) **Tamu**: `customer_id = 0` (reservasi manual), dikelompokkan per nama yang dinormalisasi (hapus spasi di tepi, gabungkan spasi ganda, huruf kecil). Dua orang berbeda dengan nama sama akan tergabung dan ejaan berbeda akan terpisah; hal ini wajib didokumentasikan kepada pemanggil. Tamu tidak pernah digabung dengan akun.

Parameter (semua opsional):

| Parameter | Bawaan | Keterangan |
|---|---|---|
| `q` | - | Cari pada `name` dan `username` (tanpa peka huruf besar/kecil, minimal 2 karakter). Mencocokkan `phone` dan `email` **hanya** bila `AYO_EXPOSE_CUSTOMER_CONTACT=true` |
| `type` | `all` | `account`, `guest`, atau `all` |
| `include_deleted` | `false` | Sertakan akun yang `is_deleted_account = 1` |
| `from`, `to` | - | Jika diberikan, hanya pelanggan yang punya booking tersimpan pada rentang itu, dan hitungan slot hanya untuk rentang itu |
| `updated_since` | - | Waktu UTC ISO 8601. Pelanggan yang profilnya (`customers.updated_at`) atau booking-nya (`bookings.updated_at`) berubah sejak waktu itu |
| `sort` | `latest` | `latest` (aktivitas terakhir menurun: yang terbaru dari `ayo_latest_booking_date` dan `last_booking_date`) atau `name` |
| `limit`, `offset` | 100, 0 | `limit` 1 sampai 500 |

Field respons:

| Field | Ada bila |
|---|---|
| `customer_id` (0 untuk tamu), `type` (`account` atau `guest`), `name` | selalu |
| `slot_count`, `active_slot_count`, `first_booking_date`, `last_booking_date`, `sources` | selalu; dihitung dari booking yang **tersimpan** di layanan ini (per slot 60 menit; `0` dan `null` bila tidak ada) |
| `first_name`, `username`, `total_booking_success`, `total_booking_cancelled`, `ayo_latest_booking_date`, `deleted`, `profile_updated_at` | akun yang punya baris di `customers` |
| `phone`, `email` | akun yang punya baris di `customers` **dan** `AYO_EXPOSE_CUSTOMER_CONTACT=true` |

`total_booking_success` dan `total_booking_cancelled` berasal dari AYO (seluruh riwayat) dan **tidak sama** dengan `slot_count` (hanya booking yang tersimpan di sini, per slot). `credit_balance` dan `avatar` tidak pernah diekspos.

```json
{ "total": 3, "count": 3, "limit": 100, "offset": 0,
  "customers": [
    { "customer_id": 555, "type": "account", "name": "Pelanggan Dua",
      "slot_count": 1, "active_slot_count": 1,
      "first_booking_date": "2026-11-23", "last_booking_date": "2026-11-23", "sources": ["order"],
      "first_name": "Pelanggan", "username": "pelanggan.dua",
      "total_booking_success": 4, "total_booking_cancelled": 1,
      "ayo_latest_booking_date": "2026-11-23", "deleted": false,
      "phone": "6281200000002", "email": "pelanggan.dua@example.com",
      "profile_updated_at": "2026-11-23T02:00:00Z" },
    { "customer_id": 9001, "type": "account", "name": "Pelanggan Baru",
      "slot_count": 1, "active_slot_count": 1,
      "first_booking_date": "2026-11-24", "last_booking_date": "2026-11-24", "sources": ["order"] },
    { "customer_id": 0, "type": "guest", "name": "Pelanggan Tiga",
      "slot_count": 2, "active_slot_count": 2,
      "first_booking_date": "2026-11-22", "last_booking_date": "2026-11-22", "sources": ["reservation"] } ] }
```

Contoh di atas memperlihatkan tiga keadaan: akun dengan profil dari AYO (`phone` dan `email` hanya tampil bila flag kontak aktif), akun yang hanya dikenal dari booking, dan tamu. Saat `AYO_CUSTOMER_ENABLED=false`, hanya keadaan kedua dan ketiga yang ada.

### 7.8 `POST /webhooks/ayo/{token}` — Notify Booking (masuk dari AYO)

Menerima notifikasi booking yang dikirim AYO ke layanan ini (kebalikan dari
Open API; lihat §3.7). Tidak memakai `X-API-Key` karena AYO tidak akan
mengirimkannya; endpoint punya autentikasi sendiri.

Dokumen resmi AYO (`docs/AYO_API_DOC.md`) **tidak** mendokumentasikan
signature/header autentikasi untuk webhook. Karena itu autentikasi dapat
dipilih lewat `AYO_WEBHOOK_AUTH`:

| Mode | Cara kerja |
|---|---|
| `signature` (bawaan) | Header `X-AYO-Signature` berisi heksadesimal `HMAC-SHA512(raw_body, AYO_WEBHOOK_SECRET)`. Dibandingkan waktu-konstan. Token path harus `booking` |
| `path` | `{token}` adalah `AYO_WEBHOOK_SECRET` (URL rahasia). Dibandingkan waktu-konstan |

Webhook mati secara bawaan (`AYO_WEBHOOK_ENABLED=false`); saat mati, endpoint
membalas 404 agar tidak membocorkan keberadaannya.

Body: array JSON objek booking sesuai dokumen AYO. Field yang dipakai:
`booking_source` (`order`/`orders`/`reservation`), `order_detail_id`,
`date`, `field_id`, `start_time`, `end_time`, `booker_name`, `status`,
`total_price`, `created_at`. Field lain (mis. `field_name`) disimpan dalam
kolom `raw` dan tidak dipakai untuk membuat data baru.

Pemetaan penyimpanan:

| Webhook | Kolom `bookings` |
|---|---|
| `booking_source` | `source` (`orders` disamakan menjadi `order`) |
| `order_detail_id` | `booking_id` (kunci unik bersama `source`) |
| `date` | `booking_date` |
| `field_id` | `field_id` |
| `start_time` / `end_time` | `start_time` / `end_time` (`HH:MM`) |
| `booker_name` | `customer` (kosong atau `"-"` tidak menimpa nama lama) |
| `status` | `status` (huruf besar) |
| `total_price` | `price` |
| `created_at` | `created_at` |
| seluruh objek | `raw` |

Semantik:

- **All-or-nothing**: seluruh batch divalidasi lebih dahulu; bila ada satu item
  tidak valid, tak satu pun ditulis (422).
- **Idempotent**: payload sama yang dikirim ulang tidak membuat event baru.
- Status batal (mis. `CANCELLED`) disimpan sebagai status, **tidak** mengisi
  `removed_at`; ketersediaan tetap menganggap status batal sebagai slot kosong.
- Data yang tidak dikirim webhook (`customer_id`, `payment_method`,
  `payment_rule`, `addons`) dipertahankan dari baris yang sudah ada.
- Webhook bukan sumber kebenaran tunggal: scheduler polling tetap berjalan dan
  akan mengoreksi data.
- Event `booking_events` hanya dicatat bila baseline selesai (sama seperti
  snapshot kalender).

Respons sukses (sesuai kontrak AYO): `{"error": false, "status_code": 200, "message": "Success"}`.

| HTTP | `code` | Kapan |
|---|---|---|
| 404 | `not_found` | Webhook dimatikan, atau token path salah pada mode `signature` |
| 401 | `unauthorized` | Signature/secret salah atau tidak ada |
| 413 | `payload_too_large` | Body melebihi `AYO_WEBHOOK_MAX_BODY_BYTES` |
| 415 | `unsupported_media_type` | `Content-Type` bukan `application/json` |
| 422 | `invalid_payload` | Body bukan array/JSON valid atau field wajib tidak valid |
| 429 | `rate_limited` | Melebihi `AYO_WEBHOOK_RATE_LIMIT` (ada header `Retry-After`) |
| 503 | `service_unavailable` | Database gagal; AYO boleh mencoba ulang |

Log hanya memuat jumlah item dan hasil (`created/updated/restored/unchanged`),
tanpa nama/telepon/email pelanggan dan tanpa secret. Pada mode `path`, filter
redaksi dipasang pada logger akses uvicorn, dan Caddyfile mematikan log akses
untuk seluruh domain `api.fitcitypadel.com` (`log { output discard }`; Caddy 2.6
tidak bisa membatasi log per-path, dan tanpa direktif ini pun Caddy tidak
menulis log akses).

### 7.9 Kelola lapangan (M8)

Memerlukan `X-API-Key`. Detail endpoint dan bentuk form ada di §3.8.

**`POST /fields/sync`** → panggil `field-list` AVM lalu upsert tabel lokal.
Tidak menimpa `open_time`/`close_time` (dikelola sinkron kalender). Lapangan
lokal yang tidak ada lagi di daftar ditandai `deleted_at`/`is_active=0`
(`deleted` pada respons); daftar kosong **tidak** menandai apa pun.

```json
{ "synced": true, "created": 0, "updated": 6, "deleted": 1, "total": 6, "at": "2026-12-01T03:00:00Z" }
```

**`DELETE /fields/{field_id}`** → hapus permanen lewat AVM
(`delete_field=true`). Bila AVM menolak karena jadwal aktif → `409
field_has_active_schedule`. Setelah sukses baris lokal ditandai `deleted_at`
(tidak dihapus fisik); sinkron berikutnya memulihkan bila lapangan masih ada di
AVM.

**`POST /fields`** → tambah lapangan. Body `multipart/form-data` dengan file
`image` (atau JSON dengan `image_id` gambar yang sudah ada). Wajib `name` dan
gambar. Sukses:

```json
{ "saved": true, "action": "created", "field_id": 1687, "message": "Berhasil menyimpan Data", "synced": true }
```

**`PATCH /fields/{field_id}`** → ubah lapangan. Body JSON atau form (gambar
opsional). Field yang tidak dikirim memakai nilai baris lokal; `field_id` harus
ada di tabel lokal (selain itu 404). Sukses: `{"saved": true, "action": "updated", ...}`.

Catatan:

- Gate tulis: `403 write_disabled` bila `AVM_WRITE_ENABLED=false` (tanpa
  memanggil AYO).
- Sesudah create/update sukses, baris lokal disegarkan dari `field-list`. Bila
  penyegaran gagal, penulisan tetap sukses dan respons memuat `synced:false`.
- `field_id` baru pada create ditebak dari selisih `field-list` sebelum/sesudah;
  bisa `null` bila tak dapat ditentukan (penulisan tetap sukses).
- Tidak ada penghapusan lapangan. Lapangan yang hilang di AYO dibiarkan apa
  adanya.

### 7.10 Penulisan booking (Open API resmi)

Memerlukan `X-API-Key`. Menulis **booking** ke AYO lewat **Open API resmi**
(§3.7) atas perintah dashboard. Bukan endpoint internal dan bukan hasil sadapan.
"Booking" di sini selalu **reservasi** (`booking_source=reservation`); Open API
tidak dapat membuat `order`.

**Pengaman berlapis** (semuanya wajib, dicek berurutan):

| Kondisi | Respons |
|---|---|
| `AYO_WRITE_ENABLED=false` | `403 write_disabled` (AYO tidak dipanggil) |
| `"confirm"` bukan `true` | `400 confirm_required` |
| `AYO_ENV=production` dan `"confirm_production"` bukan `true` | `403 confirm_production_required` |
| `AYO_API_TOKEN` atau `AYO_PRIVATE_KEY` kosong | `503 ayo_not_configured` |

**`POST /bookings`** — buat reservasi. Body JSON:

```json
{ "field_id": 10479, "date": "2026-12-05", "start_time": "10:00", "end_time": "11:00",
  "total_price": 150000,
  "user": { "name": "Nama Pemesan", "email": "opsional@example.com", "phone": "0812..." },
  "source_ref": "ORDER-123", "confirm": true }
```

Validasi (422 `invalid_parameter`): `field_id` bilangan bulat; `date` format
`YYYY-MM-DD`; `start_time`/`end_time` format `HH:MM` dan `end_time > start_time`;
`total_price` bilangan bulat ≥ 0; `user.name` wajib. Lapangan wajib ada di tabel
`fields` lokal (selain itu 404 `not_found`). Jam dikirim ke AYO dalam format
`HH:MM:SS` (tambahan `:00`) sesuai dokumen Open API.

- **Anti-dobel**: bila `source_ref` sudah ada untuk tenant ini, layanan tidak
  memanggil AYO dan mengembalikan hasil tersimpan dengan `"duplicate": true`.
- **Bentrok slot**: ditolak `409 slot_taken` bila ada booking aktif (`removed_at`
  kosong) pada lapangan & tanggal sama yang tumpang tindih.
- Sukses 200:

```json
{ "saved": true, "action": "created", "order_detail_id": 50586,
  "booking_id": "MN/1330/261201/0000001", "field_id": 10479, "date": "2026-12-05",
  "start_time": "10:00", "end_time": "11:00", "status": "SUCCESS",
  "message": "Success", "duplicate": false, "refreshed": true }
```

`refreshed` = data lokal tanggal itu berhasil disegarkan dari kalender AYO
setelah tulis (best-effort; `false` tidak berarti tulis gagal).

**`POST /bookings/{order_detail_id}/cancel`** — batalkan reservasi. Body JSON
`{ "confirm": true }`. Sukses 200:

```json
{ "saved": true, "action": "cancelled", "order_detail_id": 50586,
  "booking_id": "MN/1330/261201/0000001", "message": "Success",
  "refreshed": true }
```

**`POST /bookings/{order_detail_id}/replace`** — ubah booking (batal lalu buat
ulang). Body sama seperti `POST /bookings`. Urutan: panggil `cancel-reservation`
lebih dulu; bila AYO menolak, booking baru **tidak** dibuat. Lalu
`create-reservation` dengan pengecualian bentrok untuk `order_detail_id` yang
sedang diganti. Sukses 200:

```json
{ "saved": true, "action": "replaced",
  "cancelled": { "order_detail_id": 50586, "booking_id": "MN/...", "message": "Success" },
  "created": { "saved": true, "action": "created", "order_detail_id": 50587 },
  "duplicate": false, "refreshed": true }
```

Rujukan lengkap untuk dashboard (semua endpoint, parameter, contoh respons):
`docs/API_SERVICE.md`.

Pemetaan error AYO: `AuthError` → `502 ayo_auth_failed`; `FetchError` → `502
ayo_unavailable`; respons HTTP sukses tetapi `error` bernilai `true` → `422
ayo_rejected` (pesan AYO apa adanya).

**Audit & anti-dobel.** Setiap penulisan dicatat di tabel `booking_writes`
(kunci `(tenant_id, source_ref)`). Bila `source_ref` tidak diisi, layanan membuat
ref internal dari aksi + `order_detail_id`/`booking_id`. Kolom `raw` menyimpan
respons AYO **tanpa** `token`/`signature` (dibuang sebelum disimpan); nama dan
kontak pemesan tidak pernah masuk log.

### 7.11 Payment link single (`/payment-links`)

Dashboard **wajib** memanggil endpoint ini, bukan AYO langsung. Host/token
memakai AVM internal; tidak ada `mobile_token` yang diberikan ke dashboard.

| Method | Path | Keterangan |
|---|---|---|
| GET | `/payment-links?start_date=&end_date=&status=&start_from=&limit=` | Daftar link; filter `start_date`/`end_date` = **tanggal link dibuat/transaksi** (bukan tanggal main); tanggal bawaan hari ini (zona venue), `limit` 1–50 |
| GET | `/payment-links/recommended-price?reservation_time_id=` | Harga rekomendasi AYO (nominal default) |
| GET | `/payment-links/expiry-options` | Opsi `expired_in` (jam), diurutkan menaik |
| GET | `/payment-links/tnc` | `{data: 1|0, approved: bool}` |
| POST | `/payment-links` | Buat single link |
| POST | `/payment-links/multiple` | Buat satu link untuk beberapa slot (`reservation_time_ids`, min 2) |

**Gate `POST /payment-links`** (semua wajib):

| Kondisi | Hasil |
|---|---|
| `AYO_PAYMENT_WRITE_ENABLED=false` | `403 write_disabled` (AYO tidak dipanggil) |
| `"confirm"` bukan `true` | `400 confirm_required` |
| `AYO_ENV=production` tanpa `AYO_PAYMENT_ALLOW_PRODUCTION=true` | `403 payment_production_disabled` |
| `AYO_ENV=production` dan `"confirm_production"` bukan `true` | `403 confirm_production_required` |
| token AVM tidak ada | `503 ayo_token_missing` |

Body JSON:

```json
{ "reservation_time_id": 1295911, "expired_in": 24, "amount": 150000,
  "is_dp": 0, "note": "opsional", "source_ref": "ORDER-123",
  "date": "2026-12-05", "confirm": true }
```

- `reservation_time_id`, `expired_in`, dan `amount` wajib (`amount` = jumlah
  yang harus dibayar; tidak ada fallback ke `get-recommended-price`);
  `is_dp` 0/1; `date` opsional hanya untuk audit; `source_ref` opsional untuk
  anti-dobel.
- `reservation_time_id` = `order_detail_id`/`id` reservasi. **Terverifikasi
  sandbox** 6 Des 2026: reservasi uji `1295913` berhasil dibuatkan link. Tetap
  jangan menebak untuk data production; verifikasi ulang bila perlu.
- `payment_link_type` diisi layanan persis `"Hanya jadwal ini"`.
- Sukses 200:

```json
{ "saved": true, "action": "created", "duplicate": false,
  "payment_link_id": 1951499, "reservation_time_id": 1295911,
  "venue_id": 3749, "amount": 150000, "amount_source": "explicit",
  "expired_in": 24, "expired_date": "2026-12-06 15:48:48",
  "is_dp": 0, "payment_link_type": "Hanya jadwal ini", "status": "CREATED",
  "source_ref": "ORDER-123", "booking_date": "2026-12-05",
  "message": "Berhasil membuat link pembayaran" }
```

- `status: "CREATED"` adalah status lokal (AYO tidak mengembalikan status pada
  create). Status berubah menjadi nilai AYO (mis. `PENDING`) setelah
  `GET /payment-links` menyebutkan `payment_link_id` yang sama. Setelah
  `expired_date` terlewati, AYO dapat melaporkan `FAILED` (sandbox 6 Des 2026);
  reservasi tidak ikut batal (`removed_at` NULL, status `MANUAL`).
- `transaction_date`, `expired_date`, dan `created_at` dikembalikan dalam
  **WITA**; `updated_at` tetap UTC. Audit menyimpan nilai mentah AYO (WIB).
- Bila `source_ref` sudah pernah ditulis: `"duplicate": true`, hasil tersimpan
  dikembalikan, AYO **tidak** dipanggil lagi.
- AYO menolak slot yang masih punya link belum lunas →
  `409 payment_link_pending` (pesan AYO ditampilkan). Terlihat dua pesan:
  `"Masih terdapat payment link yang belum dilunasi!"` (dokumen) dan
  `"Terdapat pembayaran jadwal reservasi yang masih pending."` (sandbox,
  6 Des 2026).
- Daftar link memuat `random_token`, `url`, dan (bila diizinkan) `phone`.
  Ketiganya sensitif: tidak masuk log/tabel audit; `phone` hanya bila
  `AYO_EXPOSE_CUSTOMER_CONTACT=true`.
- Payment link **tidak** membuat/membatalkan reservasi dan tidak mengubah
  okupansi. Pembatalan saat link kedaluwarsa belum diotomatiskan (OD-13).

## 8. Keamanan

- Aplikasi bind ke `127.0.0.1`; hanya Caddy (443) yang terbuka ke internet. Firewall: 22, 80, 443.
- Kunci API: acak minimal 32 karakter (contoh: `openssl rand -hex 32`), disimpan di `/etc/ayo-sync/env` (izin 600). Jika `AYO_API_KEY` kosong atau pendek, aplikasi menolak start (gagal tertutup).
- Token AYO di `/etc/ayo-sync/mobile_token`, izin 600, dimiliki user `ayo`. Tidak pernah diteruskan ke klien API dan tidak pernah muncul dalam respons atau log.
- Dokumentasi otomatis FastAPI dimatikan (`docs_url=None`, `redoc_url=None`, `openapi_url=None`). Tidak ada CORS (komunikasi server ke server).
- Pesan error ke klien tidak memuat jejak tumpukan (stack trace), path internal, atau detail AYO.
- Rate limit sederhana pada API (bawaan 600 request per menit per kunci, `API_RATE_LIMIT`/`API_RATE_WINDOW`) agar bug di aplikasi pemilik tidak membanjiri AYO lewat pengambilan ulang; pembagian pengambilan di §6.5 sudah membatasi dampaknya ke AYO. `/health` tidak dibatasi.
- Pekerjaan SQLite (parser/diff, ketersediaan, scheduler) dipindahkan ke thread lewat `db.run_blocking` (`asyncio.to_thread`) agar event loop tidak terblokir oleh transaksi tulis. Koneksi memakai `check_same_thread=False`; akses ke satu koneksi bersama dijaga kunci eksplisit (`FetchCoordinator.db_lock`).
- Logger `httpx`, `httpcore`, `urllib3` diset ke WARNING. Ada test yang memastikan token uji tidak muncul di log.
- Nama dan ID pelanggan hanya di `/schedule`, `/changes`, dan `/customer` (bila `AYO_EXPOSE_CUSTOMER=true`). `/schedule/availability` dan `/schedule/availability/day` tidak pernah memuatnya.
- Telepon dan email pelanggan hanya tampil bila `AYO_EXPOSE_CUSTOMER_CONTACT=true` (bawaan `false`). Keduanya tidak pernah masuk log, `/health`, atau `booking_events`.
- Token pelanggan **memakai berkas yang sama** dengan kalender, `/etc/ayo-sync/mobile_token` (izin 600, milik `ayo`). Kredensial penanda tangan (`customer_private_key`) memakai file terpisah dengan aturan yang sama.
- Token AVM (kelola lapangan) memakai berkas per lingkungan. Sandbox memakai berkas **terpisah** (`/etc/ayo-sync/avm_mobile_token.sandbox`) agar token uji tidak pernah terpakai di production; **production memakai token kalender yang sama** (`/etc/ayo-sync/mobile_token`, dikonfirmasi pemilik 2026-12-01). Token ini tidak pernah diteruskan ke klien API dan tidak muncul di log atau respons.
- Penulisan lapangan gagal-tertutup: `AVM_WRITE_ENABLED=false` secara bawaan, dan production menuntut `AVM_ALLOW_PRODUCTION=true` (aplikasi menolak start bila tidak).
- Penulisan booking (Open API resmi) gagal-tertutup: `AYO_WRITE_ENABLED=false` secara bawaan, wajib `"confirm": true`, dan production menuntut `"confirm_production": true`. `token`/`signature` dari respons AYO dibuang sebelum disimpan ke tabel audit `booking_writes`.
- Penulisan payment link gagal-tertutup: `AYO_PAYMENT_WRITE_ENABLED=false` secara bawaan, wajib `"confirm": true`, dan production menuntut `AYO_PAYMENT_ALLOW_PRODUCTION=true` + `"confirm_production": true`. `mobile_token`, `random_token`, URL pembayaran, dan nomor telepon pelanggan tidak masuk log atau tabel audit `payment_links`.
- Database dan berkas backup berisi data pribadi bila fitur pelanggan aktif: direktori backup berizin 700 milik `ayo`, dan backup tidak boleh disalin ke layanan pihak ketiga tanpa persetujuan pemilik.

### 8.1 Konkurensi dan skala (prinsip)

Rancangan harus tahan **banyak pengguna bersamaan**, bukan sekadar "jalan untuk
satu orang". Batasan yang mengikat:

- SQLite hanya punya **satu penulis**. WAL mengizinkan banyak pembaca, tetapi
  setiap tulis diserialkan oleh `db_lock` (terpisah untuk DB serve dan DB sync
  produksi). Tulis harus singkat dan tidak menahan `await` jaringan.
- Batas AYO: **maksimal 3 request bersamaan**. Semua jalur (kalender, Open API
  tulis, AVM) harus tunduk pada batas global yang sama.
- Satu proses uvicorn (satu worker). Semua kunci/semaphore/rate-limiter bersifat
  in-process; jangan menambah worker tanpa memindahkan state bersama.
- Pembuatan booking harus **idempoten** (`source_ref` unik) dan dicek bentrok
  per slot; cek lokal tidak atomik dengan panggilan AYO, jadi ada kunci per
  `(tenant, field_id, date)` yang menyerialkan cek bentrok, tulis, dan
  penyegaran agar tidak terjadi balapan antar pengguna.

Rincian model, risiko, dan rencana ada di `docs/CONCURRENCY.md`.

## 9. Deploy

### 9.1 Lokasi dan user

| Item | Lokasi |
|---|---|
| Kode dan virtualenv | `/opt/ayo-sync` (`.venv` di dalamnya) |
| Database | `/var/lib/ayo-sync/bookings.db` |
| Konfigurasi | `/etc/ayo-sync/env` (600) |
| Token AYO | `/etc/ayo-sync/mobile_token` (600) |
| Token AVM (per lingkungan) | `/etc/ayo-sync/avm_mobile_token.sandbox` dan `.production` (600); hanya bila `AVM_WRITE_ENABLED=true` |
| Backup | `/var/backups/ayo-sync/` |
| User sistem | `ayo` (tanpa login shell) |

### 9.2 systemd (`/etc/systemd/system/ayo-sync.service`)

```ini
[Unit]
Description=AYO Booking Sync
After=network-online.target
Wants=network-online.target

[Service]
User=ayo
Group=ayo
WorkingDirectory=/opt/ayo-sync
EnvironmentFile=/etc/ayo-sync/env
ExecStart=/opt/ayo-sync/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --loop uvloop --http httptools
Restart=always
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/ayo-sync
MemoryMax=512M

[Install]
WantedBy=multi-user.target
```

### 9.3 Caddy (`/etc/caddy/Caddyfile`)

```
api.fitcitypadel.com {
    encode gzip
    reverse_proxy 127.0.0.1:8000
}
```

Domain produksi: `api.fitcitypadel.com`. Syarat sebelum Caddy dijalankan: A record (dan AAAA bila VPS punya IPv6) mengarah ke IP VPS, dan port 80 dan 443 terbuka dari internet agar Caddy dapat menerbitkan sertifikat. Periksa dengan `dig +short api.fitcitypadel.com` (hasilnya harus IP VPS). Caddy mengurus sertifikat otomatis.

### 9.4 Firewall (butuh konfirmasi pemilik)

```
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

Pastikan sesi SSH aktif tetap terbuka saat mengaktifkan.

### 9.5 Backup

Cron `/etc/cron.d/ayo-sync-backup` (butuh paket `sqlite3`; instalasi paket butuh konfirmasi):

```
15 2 * * * ayo sqlite3 /var/lib/ayo-sync/bookings.db ".backup '/var/backups/ayo-sync/bookings-$(date +\%F).db'" && find /var/backups/ayo-sync -name 'bookings-*.db' -mtime +7 -delete
```

### 9.6 Prosedur rutin

- **Ganti token kedaluwarsa**: pemilik menulis token baru ke `/etc/ayo-sync/mobile_token` (agen tidak boleh menerima token lewat chat). Tidak perlu restart. Periksa `/health` dalam 1 menit sampai `auth_failed` hilang.
- **Update versi**: `git pull` → `pip install -r requirements.txt` (di venv) → `pytest` → `systemctl restart ayo-sync` → periksa `/health` dan `journalctl`.
- **Rollback**: kembali ke commit sebelumnya, lalu restart. Skema database hanya boleh berubah dengan migrasi yang kompatibel mundur (tambah kolom, bukan hapus).

## 10. Observabilitas

- Log ke stdout (ditangkap journald). Satu baris per kejadian, tanpa rahasia dan tanpa nama pelanggan. Contoh:
  `INFO sync date=2026-11-23 created=0 updated=1 removed=0 restored=0 ms=240`
  `WARNING sync date=2026-11-23 error=FetchError code=timeout fail_count=2`
  `ERROR auth state=auth_failed reason=token_rejected`
- Perintah pemeriksaan: `systemctl status ayo-sync`, `journalctl -u ayo-sync -n 100`, `curl -s https://api.fitcitypadel.com/health`.
- Pemantauan eksternal (sebaiknya): layanan uptime gratis yang memanggil `/health` dan memberi tahu pemilik bila `status` bukan `ok` atau tidak ada respons.
- Pemakaian memori diperiksa saat M5 (`systemctl status` atau `ps`), target ≤ ~200 MB total pada pemakaian normal (plafon systemd `MemoryMax=512M`; VPS dipakai bersama aplikasi lain).

## 11. Pengujian dan kriteria penerimaan

Test memakai `tests/mock_ayo.py` (server lokal yang meniru endpoint kalender, responsnya dapat diubah per test, dapat mengembalikan 401, 5xx, atau respons rusak, dan menghitung jumlah request yang diterima).

| ID | Kasus uji | Milestone |
|---|---|---|
| T1 | Parser mengubah fixture (Lampiran A) menjadi baris `bookings` yang benar; tanggal berasal dari parameter | M1 |
| T2 | Pengambilan baseline tidak menulis event | M1 |
| T3 | Setelah baseline: booking baru → `created`; ubah pemesan/jam/status/harga → `updated`; hilang dari respons → `removed`; muncul lagi → `restored`; tanpa perubahan → tidak ada event dan tidak ada tulisan | M1 |
| T4 | Booking pindah tanggal menghasilkan `updated` (atau `removed` lalu `restored`) dan tidak meninggalkan duplikat | M1 |
| T5 | Lapangan yang tidak ada di respons tidak memicu `removed` pada lapangan itu | M1 |
| T6 | Respons tidak valid (bukan JSON, `error: true`, `data` bukan array, HTTP 500) tidak mengubah data sama sekali | M1 |
| T7 | HTTP 401 → `auth_ok = 0`, data tidak berubah, polling berhenti; setelah file token diubah polling lanjut dan `auth_ok = 1` | M2 |
| T8 | Token uji (mis. `TESTTOKEN123`) tidak muncul di log selama skenario sukses, gagal koneksi, dan 401 (`grep` pada log yang ditangkap) | M2 |
| T9 | Rolling: dengan jam simulasi melewati tengah malam, jendela bergeser dan tanggal baru terambil; tanggal yang keluar dari jendela berhenti diambil tetapi datanya tetap ada | M2 |
| T10 | Interval berjenjang: jumlah request per tanggal sesuai §5.2 pada jam simulasi | M2 |
| T11 | Backoff `min(300, 5×2^n)` pada FetchError; reset saat sukses | M2 |
| T12 | API: tanpa kunci atau kunci salah → 401; tanpa `AYO_API_KEY` aplikasi menolak start; `/health` terbuka tanpa kunci | M3 |
| T13 | `/schedule` (filter, `include_removed`), `/fields`, `/changes` (`since`, `has_more`, `next_since`) | M3 |
| T14 | Ketersediaan: contoh di Lampiran B | M4 |
| T15 | 20 panggilan `/schedule/availability` bersamaan untuk tanggal yang sama dengan data basi → **1** request ke mock | M4 |
| T16 | Data masih segar (≤ `AVAIL_MAX_AGE`, bawaan 45 detik) → 0 request ke AYO | M4 |
| T15b | Data basi tetapi ada: jawaban `< 0,2 detik` walau mock AYO lambat (0,4 detik) → stale-while-revalidate | M4 |
| T15c | Tanggal tanpa data: pemanggil menunggu pengambilan pertama (`data_source = "live"`) | M4 |
| T15d | `force=True` (setara `refresh=true`): pemanggil menunggu dan hasilnya `"live"` | M4 |
| T15e | `refresh=true` di dalam jeda `AVAIL_MIN_RETRY` setelah sukses tetap mengambil data baru (`"live"`) | M4 |
| T15f | `refresh=true` saat `fail_count > 0` dan baru dicoba → tidak memanggil AYO (`"stale"`) | M4 |
| T18b | Bawaan tanpa `refresh`: `data_source = "stale"` dan `data_age_seconds > AVAIL_MAX_AGE` | M4 |
| T17 | Pengambilan ulang gagal: `data_source = "stale"` bila umur ≤ `AVAIL_STALE_LIMIT`, selebihnya status `unknown` | M4 |
| T18 | Pengambilan on-demand memperbarui `last_ok_at` sehingga scheduler melewati tanggal itu | M4 |
| T19 | `date` melebihi jendela → 422 `date_out_of_window`; `date` masa lalu → semua `past` | M4 |
| T20 | `AYO_FREE_STATUSES`: booking berstatus batal tidak menempati slot; status tak dikenal menempati slot | M4 |
| T21 | `/customer` mode turunan (`AYO_CUSTOMER_ENABLED=false`): `customer_id > 0` dikelompokkan per ID dan memakai nama terbaru; `customer_id = 0` dikelompokkan per nama ternormalisasi; kedua jenis tidak digabung; hitungan dalam slot; `q`, `from`/`to`, `limit`/`offset`; 403 `feature_disabled` saat `AYO_EXPOSE_CUSTOMER=false` | M3 |
| T22 | `/schedule` dan `/schedule/` sama-sama dilayani tanpa redirect (status 200, bukan 307/308) | M3 |
| T23 | Parser `customer-lists` (Lampiran C): field terpetakan ke `customers`; `avatar` dan `credit_balance` hanya di `raw` | M6 |
| T24 | Paginasi: `start_from` maju sesuai jumlah baris yang diterima; berhenti saat halaman kosong atau jumlah unik ≥ `total`; deduplikasi; bila server memotong `limit`, tidak ada baris terlewat; batas 500 halaman | M6 |
| T25 | Satu halaman gagal di tengah sinkronisasi penuh → tidak ada perubahan database | M6 |
| T26 | Penandaan hilang: tidak ada pada satu sinkronisasi penuh → `missed_syncs = 1` tanpa `removed_at`; dua kali berturut-turut → `removed_at`; muncul lagi → pulih | M6 |
| T27 | Sinkronisasi ringan tidak pernah menandai hilang | M6 |
| T28 | Isolasi: 401 pada endpoint pelanggan → `customers_auth_ok = '0'` dan kalender tetap berjalan; sebaliknya; `/health` menampilkan blok `customers` terpisah | M6 |
| T29 | Token pelanggan, `signature`, telepon, dan email uji tidak muncul di log; `/health` tidak memuat data pelanggan | M6 |
| T30 | `/customer` gabungan: himpunan (a), (b), (c); `type`; `q` (tidak mencocokkan telepon/email saat flag kontak `false`); `include_deleted`; `updated_since`; `sort`; paginasi; `phone` dan `email` hanya saat `AYO_EXPOSE_CUSTOMER_CONTACT=true` | M6 |
| T31 | `AYO_CUSTOMER_ENABLED=false`: tidak ada satu pun request ke host pelanggan (dihitung di mock) | M6 |
| T32 | Batas laju API: permintaan melebihi `API_RATE_LIMIT` per jendela per kunci → 429 `rate_limited`; kunci lain dan `/health` tidak terpengaruh; jendela pulih setelah `API_RATE_WINDOW` | M5 |
| T33 | Pekerjaan SQLite dijalankan di thread lain lewat `db.run_blocking`; kunci bersama menyerialkan akses ke satu koneksi | M5 |
| T34 | `POST /fields/sync`: `field-list` dipanggil, tabel lokal di-upsert; `open_time`/`close_time` **tidak** ditimpa; tanpa kunci → 401; token ditolak → 502; token belum ada → 503 | M8 |
| T35 | Migrasi `fields`: `init_schema` menambah kolom manajemen ke tabel lama lewat `ALTER TABLE ADD COLUMN` dan idempoten | M8 |
| T36 | `POST /fields`: multipart `image` → body AYO memuat part `images[0]`; create JSON dengan `image_id`; tanpa gambar → 422 `image_required`; body AYO memuat `field_id`; ID baru ditebak dari `field-list` | M8 |
| T37 | `PATCH /fields/{id}`: body form-urlencoded penuh (memuat `field_id`), nilai tak dikirim memakai baris lokal; field tak ada → 404 `not_found`; `AVM_WRITE_ENABLED=false` → 403 `write_disabled` tanpa memanggil AYO | M8 |
| T38 | Pemetaan error AYO: `ayo_rejected` (422, pesan AYO), `ayo_auth_failed` (502), `ayo_no_access` (403); token AVM uji tidak muncul di log | M8 |
| T39 | `GET /meta`: butuh kunci; `env`, `venue_id`, `fields_count`, dan saklar tulis sesuai mode/DB serve; tanpa kunci → 401 | M3/M8 |
| T40 | Respons API mengirim `Cache-Control: no-store`, `X-Response-Time-Ms`, dan `X-AYO-Env`; `GET /fields` memuat `env` yang sama dengan `/meta` | M3/M5 |
| T41 | Payment link baca: `GET /payment-links` memakai `venue_id`/tanggal/`start_from`; `phone` hanya bila `AYO_EXPOSE_CUSTOMER_CONTACT=true`; status lokal disegarkan dari daftar; rentang tanggal terbalik → 422 | M9 |
| T42 | Payment link tulis: `AYO_PAYMENT_WRITE_ENABLED=false` → 403 tanpa memanggil AYO; tanpa `confirm` → 400; production tanpa izin/`confirm_production` → 403; `expired_in` tidak valid → 422 | M9 |
| T43 | Nominal wajib eksplisit: tanpa `amount`/`amounts` → `422`; `amounts` menyalin nominal per slot ke body AYO; `payment_link_type` persis `"Hanya jadwal ini"`/`"Hanya Jadwal Ini"`; `source_ref` kedua → `duplicate: true` tanpa panggilan AYO kedua | M9 |
| T44 | Penolakan AYO slot pending (pesan "belum dilunasi" atau "masih pending") → `409 payment_link_pending`; `mobile_token`, `random_token`, URL pembayaran, dan telepon tidak muncul di log maupun kolom `raw` | M9 |

Kriteria penerimaan per milestone:

- **M0**: user `ayo` dan direktori ada dengan izin benar; virtualenv jalan; Caddy terpasang; firewall aktif tanpa memutus SSH.
- **M1 sampai M4**: seluruh test pada tabel untuk milestone itu lulus; tidak ada test lama yang rusak.
- **M2 tambahan**: satu putaran `python -m app.sync --once` terhadap AYO asli (atas persetujuan pemilik) berhasil; hasilnya dilaporkan, termasuk status booking yang terlihat.
- **M5**: layanan hidup otomatis setelah `reboot`; `https://api.fitcitypadel.com/health` merespons; backup pertama terbentuk; uji 20 pemanggil bersamaan `/schedule/availability` memenuhi NFR-3; RAM total ≤ ~200 MB (plafon `MemoryMax=512M`); token uji tidak ada di `journalctl`; T40 lulus.
- **M6** (hanya setelah OD-9 dan OD-10 terjawab): T23 sampai T31 lulus; satu sinkronisasi penuh terhadap AYO asli atas persetujuan pemilik, dengan jumlah pelanggan tersimpan mendekati `total` dari AYO; batas `limit` yang diterima AYO dicatat (OD-11); `/health.customers` sehat; tidak ada data pribadi di `journalctl`.
- **M8**: T34 sampai T39 lulus; uji terkontrol di **sandbox AYO** (satu update no-op dan satu create lapangan uji, atas persetujuan pemilik) berhasil; production hanya setelah OD-12 disetujui; token AVM tidak ada di `journalctl`.
- **M9**: T41 sampai T44 lulus; **uji sandbox terbatas selesai** 6 Des 2026 (satu reservasi uji `1295913` + satu single link `1951500`, status `PENDING`); `reservation_time_id` terverifikasi dengan bukti; production hanya setelah OD-13 dijelaskan dan disetujui; token/URL/random_token tidak ada di `journalctl`.

---

## Lampiran A: fixture minimal

```json
{
  "error": false,
  "message": "Berhasil",
  "data": [
    {
      "field_name": "Lapangan A", "session_duration": 60, "sport_name": "Padel",
      "sport_id": 12, "field_id": 10479,
      "data": [
        { "id": 1001, "field_id": 10479, "user_id": 0, "user_name": "Pelanggan Satu",
          "reservation_type": "Normal", "start_time": "07:00:00", "end_time": "08:00:00",
          "created_at": "2026-11-21T06:59:35.000000Z", "status": null, "total_price": 1,
          "payment_method": "Transfer", "payment_type": "MANUAL", "final_status": "MANUAL",
          "payment_rule": "MANUAL", "source_table": "reservation", "add_on_group_name": null },
        { "id": 2001, "field_id": 10479, "user_id": 555, "user_name": "Pelanggan Dua",
          "reservation_type": "", "start_time": "08:00:00", "end_time": "09:00:00",
          "created_at": "2026-11-21T14:16:02.000000Z", "status": "FINISHED", "total_price": 150000,
          "payment_method": "", "payment_type": "", "final_status": "FINISHED",
          "payment_rule": "BAYAR LUNAS", "source_table": "order", "add_on_group_name": null },
        { "id": 1002, "field_id": 10479, "user_id": 0, "user_name": "Pelanggan Tiga",
          "reservation_type": "Normal", "start_time": "14:00:00", "end_time": "15:00:00",
          "created_at": "2026-11-22T02:04:42.000000Z", "status": null, "total_price": 0,
          "payment_method": null, "payment_type": "", "final_status": "MANUAL",
          "payment_rule": "MANUAL", "source_table": "reservation", "add_on_group_name": ["Sewa Raket"] }
      ],
      "start_time": "07:00:00", "end_time": "22:00:00"
    },
    {
      "field_name": "Lapangan B", "session_duration": 60, "sport_name": "Padel",
      "sport_id": 12, "field_id": 10480, "data": [],
      "start_time": "07:00:00", "end_time": "22:00:00"
    }
  ],
  "status_code": 200, "signature": null, "execution_time": 0.003
}
```

Pemilik dapat memberikan contoh respons nyata (nama pelanggan diganti nama samaran) untuk melengkapi fixture, terutama contoh booking dengan status batal atau tertunda (OD-7).

## Lampiran B: kasus uji ketersediaan (T14)

Data: Lapangan A (buka 07:00 sampai 22:00, sesi 60 menit) memiliki satu booking aktif `08:00–09:00`. Hari uji: hari ini, jam simulasi 06:00 kecuali disebut lain.

| `time` | `duration` | Hasil Lapangan A | Alasan |
|---|---|---|---|
| 08:00 | 60 | `booked` | Sama persis |
| 07:30 | 60 | `booked` | Tumpang tindih 08:00 sampai 08:30 |
| 08:30 | 30 | `booked` | Berada di dalam booking |
| 07:00 | 60 | `available` | Selesai tepat saat booking mulai |
| 09:00 | 60 | `available` | Mulai tepat saat booking selesai |
| 21:00 | 60 | `available` | Selesai tepat pada jam tutup |
| 21:30 | 60 | `closed` | Berakhir 22:30, melewati jam tutup |
| 06:00 | 60 | `closed` | Sebelum jam buka |
| 07:00 (jam simulasi 10:00) | 60 | `past` | Sudah lewat |
| 08:00, booking berstatus batal | 60 | `available` | Status batal tidak menempati slot (bila termasuk `AYO_FREE_STATUSES`) |
| 08:00, booking `removed_at` terisi | 60 | `available` | Booking sudah hilang |

## Lampiran C: fixture daftar pelanggan (data samaran)

Semua nilai di bawah rekaan. `id` 555 sengaja sama dengan `user_id` pelanggan di Lampiran A agar uji penggabungan dapat dilakukan. **Jangan menyalin data pelanggan asli ke repositori.** Anonimkan dahulu (nama, username, email, telepon).

```json
{
  "data": [
    { "avatar": "upload/default-avatar-contoh1.png", "combined_name": "Pelanggan Dua", "credit_balance": 0,
      "deleted_date": null, "email": "pelanggan.dua@example.com", "first_name": "Pelanggan",
      "id": 555, "is_deleted_account": 0, "latest_booking_date": "2026-11-23",
      "phone": "6281200000002", "total_booking_cancelled": 1, "total_booking_success": 4,
      "username": "pelanggan.dua" },
    { "avatar": "upload/default-avatar-contoh2.png", "combined_name": "Pelanggan Lima", "credit_balance": 0,
      "deleted_date": null, "email": "pelanggan.lima@example.com", "first_name": "Pelanggan",
      "id": 556, "is_deleted_account": 0, "latest_booking_date": "2026-11-20",
      "phone": "6281200000005", "total_booking_cancelled": 0, "total_booking_success": 1,
      "username": "pelanggan.lima" },
    { "avatar": "upload/default-avatar-contoh3.png", "combined_name": "Pelanggan Enam", "credit_balance": 0,
      "deleted_date": "2026-10-01", "email": "pelanggan.enam@example.com", "first_name": "Pelanggan",
      "id": 557, "is_deleted_account": 1, "latest_booking_date": "2026-09-15",
      "phone": "6281200000006", "total_booking_cancelled": 0, "total_booking_success": 2,
      "username": "pelanggan.enam" }
  ],
  "error": false,
  "message": "Data pelanggan venue",
  "signature": null,
  "status_code": 200,
  "total": 3
}
```

Skenario paginasi (T24): `limit` 2 → halaman 1 (`start_from=0`) berisi id 555 dan 556; halaman 2 (`start_from=2`) berisi id 557; halaman 3 (`start_from=3`) kosong.
