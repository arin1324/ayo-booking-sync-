# API Layanan AYO Booking Sync

Dokumen ini adalah rujukan **lengkap** API layanan ini untuk dashboard pemilik
dan agen/aplikasi lain. Semua endpoint, parameter, dan bentuk respons di sini
diambil dari kode `app/api.py` dan sudah diuji dengan mock (`pytest`).

- Versi layanan: `1.0.0` (lihat `GET /health` → `version`)
- Versi dokumen: 1.7 — 6 Desember 2026 (payment link: timestamp WITA; status
  `FAILED` setelah kedaluwarsa, reservasi tetap aktif)
- Dokumen terkait: `SPECS.md` (spesifikasi), `docs/RUNBOOK.md` (operasional),
  `docs/API_CRM.md` (kebutuhan dashboard), `docs/AYO_API_DOC.md` (dokumen
  vendor AYO — **rahasia**, tidak di-commit).

> Dokumen ini **bukan** dokumentasi AYO. Layanan ini hanya perantara: membaca
> kalender AYO, mengelola data lapangan lewat AVM, menulis booking lewat AYO
> Open API resmi, dan membuat single payment link lewat endpoint internal AYO.
> **Dashboard tidak boleh memanggil AYO langsung**; semua akses lewat API
> layanan ini.

---

## 1. Umum

### 1.1 Base URL

| Lingkungan | Base URL |
|---|---|
| Produksi (HTTPS, Caddy) | `https://api.fitcitypadel.com` |
| Di dalam VPS (tanpa TLS) | `http://127.0.0.1:8000` |

Aplikasi hanya mendengarkan di `127.0.0.1`; akses dari server lain harus lewat
Caddy (443). Tidak ada `/docs`, `/redoc`, atau `/openapi.json` — gunakan dokumen
ini.

### 1.2 Autentikasi

Semua endpoint **kecuali** `GET /health` dan webhook memerlukan header:

```
X-API-Key: <kunci API layanan>
```

Kunci dibandingkan waktu-konstan. Kunci yang salah/tidak ada → `401
unauthorized`. Kunci ini **berbeda** dari token AYO dan tidak pernah diteruskan
ke AYO.

### 1.3 Format, tanggal, dan zona waktu

- Body: JSON UTF-8 (`Content-Type: application/json`), kecuali tambah lapangan
  yang juga menerima `multipart/form-data`.
- Tanggal: `YYYY-MM-DD`. Jam: `HH:MM` (detik opsional pada input; respons
  selalu `HH:MM`).
- Tanggal/jam booking adalah **waktu lokal venue** (`AYO_TZ`, bawaan
  `Asia/Makassar`).
- Timestamp sistem (`created_at`, `updated_at`, `checked_at`, `ts`) adalah UTC
  ISO 8601 berakhiran `Z`.
- Nama field JSON memakai `snake_case`.

### 1.4 Format error

Semua error memakai amplop yang sama:

```json
{
  "error": {
    "code": "kode_snake_case",
    "message": "Pesan untuk manusia (bahasa Indonesia)."
  }
}
```

`code` stabil untuk program; `message` boleh berubah. Daftar lengkap ada di
§7.

### 1.5 Batas laju

Bawaan: **600 permintaan per 60 detik per kunci API** (`API_RATE_LIMIT`,
`API_RATE_WINDOW`). Melebihi batas → `429 rate_limited`. Webhook punya batas
sendiri (`AYO_WEBHOOK_RATE_LIMIT`, bawaan 120/60 detik).

Terlepas dari batas API, layanan membatasi **maksimal 3 request AYO
bersamaan** untuk semua jalur (kalender, booking tulis, kelola lapangan).
Permintaan tambahan menunggu, bukan ditolak. Permintaan `POST /bookings` dan
`POST /bookings/{id}/replace` untuk **lapangan dan tanggal yang sama**
diproses berurutan agar dua pengguna tidak memesan slot yang sama.

Semua respons API mengirim `Cache-Control: no-store` agar browser/proxy tidak
menyajikan data mode lama, `X-Response-Time-Ms` berisi durasi pemrosesan dalam
milidetik, dan `X-AYO-Env` berisi lingkungan aktif (`sandbox`/`production`).
`GET /fields` juga memuat `env` di body. Dashboard wajib mencocokkan nilai ini
dengan `/meta`; bila berbeda, batalkan sync dan tampilkan error.

### 1.6 Mode sandbox dan production

Layanan memakai satu saklar `AYO_ENV`:

| | `AYO_ENV=sandbox` | `AYO_ENV=production` |
|---|---|---|
| Sumber tampilan (dashboard) | API AVM sandbox `beta-1.ayodev.xyz`, venue `1330` | API AVM produksi `api-new.ayo.co.id`, venue `3749` |
| Lapangan (AVM) | sandbox, venue `1330` | produksi, venue `3749` |
| Booking (Open API) | host sandbox AYO | host production AYO |
| Database serve (dibaca dashboard) | `/var/lib/ayo-sync/sandbox.db` | `/var/lib/ayo-sync/bookings.db` |
| Tabel `fields` | sama dengan DB serve | sama dengan DB serve |
| Sync kalender produksi | tetap jalan ke `/var/lib/ayo-sync/bookings.db` | DB serve yang sama |

Artinya: **satu mode = satu kumpulan data**. Di mode sandbox, seluruh tampilan
(lapangan, jadwal, booking, angka) berasal dari sandbox; sync kalender produksi
tetap berjalan di latar ke `bookings.db` (terlihat di
`/health.production_sync`). Di mode production, tampilan dan sync memakai
`bookings.db`.

Istilah yang dipakai di dokumen ini:

- **AVM** = dashboard AYO untuk pemilik venue. Sandbox: `https://avm-sandbox.ayodev.xyz/`.
- **API AVM** = API yang dipanggil layanan untuk data lapangan dan kalender internal.
  Sandbox: `https://beta-1.ayodev.xyz/api/`. Layanan **tidak** membuka UI AVM.
- **Open API** = API resmi untuk tulis booking. Sandbox: `https://sandbox.ayodev.xyz`.
  Ini jalur `create-reservation`/`cancel-reservation`, terpisah dari API AVM.

Tabel `fields` menyatu dengan DB serve, sehingga nama lapangan yang berubah di
AYO ikut diperbarui oleh sync kalender pada `/fields` **dan** `/schedule`
(alur sama di kedua mode). `POST /fields/sync` hanya untuk melengkapi detail
lapangan, bukan syarat agar nama tampil.

---

## 2. Daftar endpoint

| Method | Path | Auth | Fungsi |
|---|---|---|---|
| GET | `/health` | — | Status layanan |
| GET | `/meta` | ✓ | Lingkungan aktif (sandbox/production) |
| GET | `/fields` | ✓ | Daftar lapangan lokal |
| POST | `/fields/sync` | ✓ | Segarkan lapangan dari AYO |
| POST | `/fields` | ✓ | Tambah lapangan (tulis AYO) |
| PATCH | `/fields/{field_id}` | ✓ | Ubah lapangan (tulis AYO) |
| POST | `/bookings` | ✓ | Buat booking (tulis AYO) |
| POST | `/bookings/{order_detail_id}/cancel` | ✓ | Batalkan booking (tulis AYO) |
| POST | `/bookings/cancel-order` | ✓ | Batalkan beberapa slot satu order; ada `refund_amount` |
| POST | `/bookings/{order_detail_id}/replace` | ✓ | Ubah booking = batal + buat ulang |
| GET | `/schedule` | ✓ | Jadwal booking tersimpan |
| GET | `/changes` | ✓ | Perubahan booking (polling) |
| GET | `/schedule/availability` | ✓ | Cek ketersediaan satu slot |
| GET | `/schedule/availability/day` | ✓ | Ketersediaan seharian |
| GET | `/customer` | ✓ | Daftar pelanggan (fitur opsional) |
| GET | `/crm/meta` | ✓ | Label, ambang, dan kapabilitas CRM |
| GET | `/crm/summary` | ✓ | Ringkasan pelanggan, aktivitas, transaksi |
| GET | `/crm/customers` | ✓ | Daftar pelanggan CRM |
| GET | `/crm/customers/{key}` | ✓ | Profil pelanggan CRM |
| GET | `/crm/customers/{key}/bookings` | ✓ | Riwayat kunjungan |
| GET | `/crm/customers/{key}/activity` | ✓ | Seri aktivitas bulanan |
| GET | `/crm/customers/{key}/transactions` | ✓ | Nilai transaksi tercatat |
| GET | `/crm/habits` | ✓ | Analisis kebiasaan |
| GET | `/crm/retention` | ✓ | Retensi dan pelanggan berisiko |
| GET | `/crm/segments` | ✓ | Ringkasan segmen pelanggan |
| GET | `/crm/segments/{segment}` | ✓ | Anggota segmen |
| GET | `/crm/follow-ups` | ✓ | Pelanggan yang perlu dihubungi |
| GET | `/crm/customers/duplicate-suggestions` | ✓ | Saran gabung tamu |
| GET | `/crm/customers/{key}/interactions` | ✓ | Riwayat interaksi |
| POST | `/crm/customers/{key}/interactions` | ✓ | Catat interaksi (tulis lokal) |
| POST | `/crm/customers/{key}/merge` | ✓ | Gabung tamu (tulis lokal) |
| POST | `/crm/customers/{key}/unmerge` | ✓ | Pisah tamu (tulis lokal) |
| GET | `/crm/campaigns` | ✓ | Daftar kampanye |
| POST | `/crm/campaigns` | ✓ | Buat kampanye (tulis lokal) |
| GET | `/crm/campaigns/{id}` | ✓ | Detail kampanye |
| PATCH | `/crm/campaigns/{id}` | ✓ | Ubah kampanye (tulis lokal) |
| GET | `/crm/campaigns/{id}/targets` | ✓ | Target kampanye |
| POST | `/webhooks/ayo/{token}` | signature/path | Webhook AYO (bawaan mati) |

---

## 3. Endpoint baca

### 3.1 `GET /health` (tanpa kunci)

Status layanan dan kesegaran data.

```bash
curl -s https://api.fitcitypadel.com/health
```

```json
{
  "status": "ok",
  "auth_ok": true,
  "last_success_at": "2026-12-01T03:12:00Z",
  "baseline_done": true,
  "version": "1.0.0",
  "production_sync": null,
  "webhook": {
    "enabled": false,
    "last_received_at": null,
    "last_count": 0
  },
  "customers": {
    "enabled": false,
    "auth_ok": null,
    "last_full_sync_at": null
  }
}
```

| Field | Arti |
|---|---|
| `status` | `ok` (data segar), `stale` (terlalu lama), `auth_failed` (token AYO ditolak) untuk DB serve |
| `auth_ok` | `false` bila token kalender AYO ditolak |
| `baseline_done` | `true` bila pengambilan awal 30 hari sudah selesai |
| `last_success_at` | UTC; null bila belum pernah sukses |
| `production_sync` | Di `AYO_ENV=sandbox`: status sync kalender produksi (`status`, `auth_ok`, `last_success_at`) di DB terpisah; `null` di production |

> Di `AYO_ENV=sandbox`, seluruh endpoint dashboard (jadwal, booking, lapangan,
> angka) membaca **database sandbox**; blok `production_sync` memastikan sync
> produksi tetap berjalan. Ganti `AYO_ENV=production` untuk menampilkan data
> produksi.

### 3.1a `GET /meta` (butuh kunci)

Identitas lingkungan aktif. **Dashboard wajib memakai ini** untuk memilih
kumpulan data lokal (sandbox vs production), bukan menebak dari ID lapangan.

```bash
curl -s -H "X-API-Key: $KUNCI" https://api.fitcitypadel.com/meta
```

```json
{
  "env": "sandbox",
  "venue_id": 1330,
  "timezone": "Asia/Makassar",
  "window_days": 30,
  "booking_write_enabled": true,
  "field_write_enabled": false,
  "payment_write_enabled": false,
  "fields_count": 9
}
```

| Field | Arti |
|---|---|
| `env` | `sandbox` atau `production`; penentu kumpulan data dashboard |
| `venue_id` | Venue lingkungan aktif (sandbox `1330`, production `3749`) |
| `booking_write_enabled` | `AYO_WRITE_ENABLED`; `false` → tombol tulis booking harus nonaktif |
| `field_write_enabled` | `AVM_WRITE_ENABLED`; `false` → tombol kelola lapangan nonaktif |
| `payment_write_enabled` | `AYO_PAYMENT_WRITE_ENABLED`; `false` → tombol buat payment link nonaktif |
| `fields_count` | Jumlah lapangan di DB lingkungan aktif |

Bila `/meta` tidak dapat dihubungi, dashboard **tidak boleh menebak mode**:
tampilkan status "mode tidak diketahui" dan blokir penulisan.

### 3.2 `GET /fields`

Daftar lapangan dari tabel lokal (database lapangan, lihat §1.6). Jalankan
`POST /fields/sync` lebih dulu bila masih kosong.

| Query | Tipe | Bawaan | Arti |
|---|---|---|---|
| `detail` | bool | `false` | `true` menampilkan kolom manajemen |

```bash
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/fields?detail=true"
```

```json
{
  "env": "sandbox",
  "fields": [
    {
      "field_id": 10479,
      "name": "Lapangan A",
      "sport": "Padel",
      "session_duration": 60,
      "open_time": "08:00",
      "close_time": "23:00",
      "description": "",
      "base_price": 150000,
      "strike_price": 0,
      "specific_prices": [],
      "holiday_prices": null,
      "special_notes": "",
      "is_active": 1,
      "is_duplicate": 0,
      "is_web": 1,
      "field_type": "indoor",
      "field_mat_type": "vinyl",
      "sport_ids": [12],
      "image_id": 123456,
      "image_url": null,
      "images": [
        {"id": 123456, "priority": 1},
        {"id": 123457, "priority": 2}
      ],
      "image_ids": [123456, 123457],
      "managed_at": "2026-12-01T02:00:00Z"
    }
  ]
}
```

Tanpa `detail`, hanya `field_id`, `name`, `sport`, `session_duration`,
`open_time`, `close_time`. **Harga dan galeri gambar tidak ikut tanpa
`detail=true`.** Dashboard yang menampilkan atau mengedit harga/gambar wajib
memakai `?detail=true` atau `GET /fields/{field_id}`.

`specific_prices` dan `holiday_prices` adalah array JSON dari input dashboard
(bentuknya ditentukan AVM); `null` berarti belum pernah diisi. Layanan mengisi
`field_id`/`venue_id` pada tiap entri agar selalu menunjuk ke lapangan target.
`is_duplicate`/`is_web` disimpan sebagai 0/1.

`images` adalah daftar objek gambar dari AVM; `image_ids` adalah ID gambar
berurutan yang dipakai untuk `ordered_network_images`. `image_id` tetap ada
sebagai gambar utama (kompatibilitas). Untuk menampilkan/mengubah semua foto,
Dashboard memakai `images`/`image_ids`, bukan hanya `image_id`.

Layanan melengkapi URL gambar: tiap objek `images` diberi `url` (URL penuh =
`AYO_IMAGE_BASE_URL` + `image`, bawaan `https://asset.ayo.co.id`), dan
`image_url` di level lapangan = URL gambar utama. Path `assets/...` adalah aset
bawaan aplikasi AYO, bukan file server, sehingga **tidak** diberi `url`
(dashboard memakai gambar defaultnya sendiri).

`env` harus sama dengan `env` dari `/meta` dan header `X-AYO-Env`. Dashboard
wajib membandingkannya sebelum menulis mirror `ayo_fields`; jika berbeda,
batalkan sync. Ini menutup celah bila layanan restart dengan mode lain di
antara panggilan `/meta` dan `/fields`.

Data di atas adalah **cache lokal**. Untuk memastikan `specific_prices` terbaru
dari AVM, panggil `GET /fields/{field_id}` saat membuka form edit.

### 3.2a `GET /fields/{field_id}` — detail lapangan (cache)

Bawaan membaca **cache lokal** (cepat), termasuk `specific_prices` dan
`images`. Tambahkan `refresh=true` untuk mengambil detail segar dari AVM
(sekali request AVM), misalnya pada tombol Sinkron.

```bash
# cache lokal (bawaan)
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/fields/1686"

# paksa segar dari AVM
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/fields/1686?refresh=true"
```

```json
{
  "env": "sandbox",
  "fresh": false,
  "source": "cache",
  "field": {
    "field_id": 1686,
    "name": "Test-0",
    "base_price": 200000,
    "strike_price": 0,
    "specific_prices": [
      { "title": "Special Price", "price": 135000 }
    ],
    "special_notes": null,
    "image_id": 2440,
    "images": [
      { "id": 2440, "priority": 1 },
      { "id": 2441, "priority": 2 }
    ],
    "image_ids": [2440, 2441]
  }
}
```

- `fresh`/`source` menunjukkan cache lokal (`false`/`cache`) atau AVM
  (`true`/`avm`).
- `404 not_found` bila lapangan belum ada di tabel lokal; jalankan
  `POST /fields/sync` dulu.
- `refresh=true` dan `502 ayo_unavailable`/`ayo_auth_failed` bila AVM gagal;
  jangan menebak harga.
- Cache disegarkan setelah create/update (`remember_field_extras`) dan oleh
  `POST /fields/sync?detail=true`. Dipakai form edit agar tidak memanggil AVM
  tiap kali dibuka.

### 3.3 `GET /schedule`

Jadwal booking yang tersimpan (hasil sinkronisasi kalender + webhook).

| Query | Tipe | Bawaan | Arti |
|---|---|---|---|
| `from` | `YYYY-MM-DD` | hari ini (venue) | Awal rentang |
| `to` | `YYYY-MM-DD` | `from + 29` hari | Akhir rentang (maks. 62 hari) |
| `field_id` | int (boleh diulang) | semua | Filter lapangan |
| `include_removed` | bool | `false` | Ikutkan booking yang sudah hilang di AYO |

```bash
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/schedule?from=2026-12-01&to=2026-12-07&field_id=10479"
```

```json
{
  "from": "2026-12-01",
  "to": "2026-12-07",
  "count": 1,
  "bookings": [
    {
      "source": "reservation",
      "booking_id": 1001,
      "date": "2026-12-05",
      "field_id": 10479,
      "field_name": "Lapangan A",
      "start_time": "07:00",
      "end_time": "08:00",
      "customer_id": 0,
      "customer": "Nama Tamu",
      "status": "MANUAL",
      "price": 0,
      "payment_method": "",
      "payment_rule": "",
      "addons": "",
      "created_at": "2026-11-30T10:00:00Z",
      "updated_at": "2026-12-01T02:00:00Z",
      "removed": false
    }
  ]
}
```

Catatan:

- `source` = `reservation` (reservasi manual) atau `order` (pesanan aplikasi
  AYO). Kunci unik = `(source, booking_id)`; ID bisa sama di kedua sumber.
- `booking_id` adalah ID AYO, **bukan** ID pesanan dashboard.
- `customer` dan `customer_id` hanya muncul bila `AYO_EXPOSE_CUSTOMER=true`.
- `removed: true` berarti booking tidak lagi muncul di AYO (tidak dihapus dari
  database).
- Satu booking dua jam muncul sebagai dua baris (satu slot per baris).
- `status` untuk `reservation` berasal dari `final_status` (mis. `MANUAL`,
  `FINISHED`); nilai batal bergantung pada data AYO.

### 3.4 `GET /changes`

Perubahan booking sejak ID event tertentu; cocok untuk polling dashboard
(hemat, tanpa menarik seluruh jadwal).

| Query | Tipe | Bawaan | Arti |
|---|---|---|---|
| `since` | int | `0` | Ambil event dengan `id > since` |
| `limit` | int | `500` (1–1000) | Jumlah maksimum |

```json
{
  "events": [
    {
      "id": 91,
      "ts": "2026-12-01T03:00:00Z",
      "event": "created",
      "source": "reservation",
      "booking_id": 1001,
      "date": "2026-12-05",
      "field_id": 10479,
      "start_time": "07:00",
      "end_time": "08:00",
      "status": "MANUAL"
    }
  ],
  "next_since": 91,
  "latest_event_id": 91,
  "has_more": false
}
```

Alur polling: simpan `next_since`, kirim sebagai `since` pada permintaan
berikutnya. `event` berisi `created`, `updated`, `removed`, atau `restored`.

### 3.5 `GET /schedule/availability`

Cek satu slot pada satu tanggal untuk semua/beberapa lapangan.

| Query | Wajib | Arti |
|---|---|---|
| `date` | ya | `YYYY-MM-DD` (maks. jendela 30 hari) |
| `time` | ya | Jam mulai `HH:MM` |
| `duration` | tidak | Menit (15–480); bawaan durasi sesi lapangan |
| `field_id` | tidak | Boleh diulang untuk beberapa lapangan |
| `refresh` | tidak | `true` = tunggu data live dari AYO (tombol muat ulang). Bawaan `false`: jawab segera dari cache |

```bash
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/schedule/availability?date=2026-12-05&time=10:00&duration=60"
```

```json
{
  "date": "2026-12-05",
  "time": "10:00",
  "duration_minutes": 60,
  "checked_at": "2026-12-01T03:00:00Z",
  "data_age_seconds": 12,
  "data_source": "live",
  "fields": [
    { "field_id": 10479, "name": "Lapangan A", "status": "available" },
    { "field_id": 10480, "name": "Lapangan B", "status": "booked", "next_available": "11:00" }
  ]
}
```

`data_source`: `live` (baru diambil dari AYO pada permintaan ini), `cache`
(masih segar), `stale` (sudah lebih tua dari ambang; data lama tetap dipakai
dan disegarkan di belakang).

**Penting untuk dashboard:** endpoint ini **tidak menunggu AYO** pada pemuatan
halaman biasa — data basi dijawab seketika sebagai `stale` sambil disegarkan.
Pakai `refresh=true` hanya pada tombol "muat ulang". Jangan memanggil endpoint
ini per slot dalam satu halaman; pakai `GET /schedule/availability/day`
(seluruh hari, satu panggilan) dan pakai ulang satu koneksi HTTPS (keep-alive),
karena setiap koneksi baru menambah ±40 ms handshake TLS.

Status slot (urutan prioritas):

| Status | Arti |
|---|---|
| `past` | Waktu sudah lewat |
| `unknown` | Lapangan tidak dikenal ATAU data terlalu lama |
| `closed` | Di luar jam buka |
| `booked` | Sudah terisi booking aktif |
| `available` | Bisa dipesan |

`next_available` hanya ada saat `booked`: perkiraan jam mulai berikutnya yang
masih muat satu durasi.

### 3.6 `GET /schedule/availability/day`

Ketersediaan seharian per lapangan (slot per durasi sesi).

Jam buka/tutup mengikuti **jadwal operasional venue per hari** (dari cache `GET /operation-times`, mis. Minggu beda dari Senin–Sabtu), bukan satu nilai dari `GET /fields`. Bila cache belum ada, layanan memakai `open_time`/`close_time` lapangan sebagai fallback. Dashboard sebaiknya membangun grid dari `hours`/`slots[]` di respons ini.

| Query | Wajib | Arti |
|---|---|---|
| `date` | ya | `YYYY-MM-DD` |
| `duration` | tidak | Menit (15–480) |
| `field_id` | tidak | Boleh diulang |
| `refresh` | tidak | `true` = tunggu data live dari AYO; bawaan `false` |

```json
{
  "date": "2026-12-05",
  "data_age_seconds": 12,
  "data_source": "cache",
  "schedule_source": "operation_times",
  "schedule_updated_at": "2026-12-05T05:00:00Z",
  "hours": [ { "open": "08:00", "close": "22:00" } ],
  "fields": [
    {
      "field_id": 10479,
      "name": "Lapangan A",
      "slots": [
        { "start": "08:00", "end": "09:00", "status": "available" },
        { "start": "09:00", "end": "10:00", "status": "booked" }
      ]
    }
  ]
}
```

### 3.7 `GET /customer`

Daftar pelanggan gabungan: akun (dari booking) + tamu (tanpa akun) + profil AYO
bila sinkronisasi pelanggan aktif.

| Query | Bawaan | Arti |
|---|---|---|
| `q` | — | Cari nama/username (min. 2 karakter); telepon/email hanya bila kontak diekspos |
| `type` | `all` | `all`, `account`, `guest` |
| `include_deleted` | `false` | Ikutkan akun yang dihapus di AYO |
| `from`, `to` | — | Filter tanggal booking (keduanya harus diisi) |
| `updated_since` | — | Hanya yang berubah setelah timestamp ini |
| `sort` | `latest` | `latest` atau `name` |
| `limit` | `100` (1–500) | Ukuran halaman |
| `offset` | `0` | Mulai halaman |

```json
{
  "total": 1,
  "count": 1,
  "limit": 100,
  "offset": 0,
  "customers": [
    {
      "customer_id": 0,
      "type": "guest",
      "name": "Nama Tamu",
      "slot_count": 3,
      "active_slot_count": 2,
      "first_booking_date": "2026-11-10",
      "last_booking_date": "2026-12-05",
      "sources": ["reservation"]
    }
  ]
}
```

Bila `AYO_EXPOSE_CUSTOMER=false` → `403 feature_disabled`. Telepon/email hanya
muncul bila `AYO_EXPOSE_CUSTOMER_CONTACT=true`.

### 3.8 CRM pelanggan (P1 + P2)

Endpoint `/crm/*` disajikan dari database lokal dan **tidak** memanggil AYO.
Kontrak lengkap (parameter, bentuk respons, definisi metrik) ada di
`docs/API_CRM.md`.

> **Dibekukan 11 Desember 2026.** Pemilik memutuskan CRM dihitung di DB
> dashboard. Endpoint ini dipertahankan sebagai legacy agar dashboard lama tidak
> rusak, tetapi **tidak** menjadi sumber angka CRM baru. Kontrak kerja dashboard:
> `docs/DASHBOARD_CRM.md`.

Ringkasnya:

- semua endpoint memakai `X-API-Key` dan dapat dimatikan dengan
  `CRM_ENABLED=false` (`403 feature_disabled`);
- identitas pelanggan: akun `c:<customer_id>`, tamu/manual
  `g:<nama-ternormalisasi>` dengan penanda belum terverifikasi;
- kunjungan = blok slot bersambung, durasi terjadwal, booking batal dan masa
  depan tidak dihitung sebagai kunjungan;
- nilai transaksi hanya dari harga booking yang diketahui (`price > 1`), jadi
  tampilkan cakupannya;
- kontak (telepon/email/`wa_link`) hanya muncul bila
  `AYO_EXPOSE_CUSTOMER_CONTACT=true`;
- P2 menambah segmen, follow-up, interaksi, kampanye, dan gabung/pisah tamu.
  Endpoint tulis (interaksi, kampanye, merge/unmerge) hanya mengubah tabel CRM
  lokal dan menuntut `CRM_WRITE_ENABLED=true`; selain itu `403 feature_disabled`.
  Gabung/pisah juga menuntut `CRM_ALIAS_ENABLED=true`;
- gabung hanya berlaku untuk tamu (`g:`); kontak berakun (`c:`) tidak pernah
  digabung lewat nama. Baris `bookings` tidak diubah — alias dipetakan saat
  pembacaan.

---

## 4. Kelola lapangan (tulis ke AYO lewat AVM)

Endpoint ini meneruskan perintah dashboard ke **aplikasi internal AYO (AVM)**
`venue-owner/venue-field`. Dimatikan secara bawaan
(`AVM_WRITE_ENABLED=false`); di `AYO_ENV=production` juga menuntut
`AVM_ALLOW_PRODUCTION=true` (kalau tidak, layanan menolak start).

### 4.1 `POST /fields/sync`

Segarkan tabel lokal dari `field-list` AYO. **Tidak menulis ke AYO.**
Panggil ini dulu sebelum memakai `field_id` untuk booking.

Query `detail=true` juga mengambil detail tiap lapangan (termasuk
`specific_prices`) satu per satu. Tanpa `detail`, hanya kolom dari
`field-list` yang diperbarui. Kegagalan detail tidak membatalkan hasil daftar;
jumlahnya dilaporkan di `details`.

```json
{ "synced": true, "created": 8, "updated": 0, "deleted": 0, "total": 8,
  "details": { "ok": 8, "failed": 0 }, "at": "2026-12-01T03:00:00Z" }
```

`deleted` = jumlah lapangan lokal yang **tidak ada lagi** di `field-list` AVM
dan ditandai `deleted_at`. Daftar kosong tidak menandai apa pun (pengaman agar
respons rusak tidak menghapus semua lapangan). Jalankan sync ini setelah
menghapus lapangan langsung dari AVM agar daftar Dashboard ikut hilang.

### 4.2 `POST /fields`

Tambah lapangan. Body JSON **atau** `multipart/form-data` (untuk file gambar).

| Field | Tipe | Wajib | Arti |
|---|---|---|---|
| `name` | string | ya | Nama lapangan |
| `description` | string | tidak | Deskripsi |
| `sport_ids` | int[] | tidak | Bawaan `[12]` (Padel) |
| `field_type` | string | tidak | Bawaan `indoor` |
| `field_mat_type` | string | tidak | Jenis alas |
| `duration_per_session` | int | tidak | Bawaan `60` menit |
| `base_price` | int | tidak | Harga dasar (rupiah); disimpan dan dikirim ke AVM |
| `strike_price` | int | tidak | Harga coret; disimpan dan dikirim ke AVM |
| `specific_prices` | array | tidak | Daftar harga khusus (JSON); disimpan lokal |
| `holiday_prices` | array | tidak | Daftar harga libur (JSON); entri aman dikirim bila kosong |
| `is_active` | bool | tidak | Bawaan `true` |
| `is_duplicate` | int | tidak | Bawaan `0` |
| `is_web` | bool | tidak | Bawaan `true` |
| `image_id` | int | tidak* | ID gambar utama (kompatibilitas) |
| `image_ids` | int[] | tidak* | Urutan **semua** gambar yang sudah ada; JSON array |
| `special_notes` | string | tidak | Catatan; disimpan lokal |
| `image` | file | tidak* | Part `image`, `images[0]`, atau `file` |
| `images[n]` | file | tidak* | Banyak gambar: `images[0]`, `images[1]`, ... (maks. 10) |

\* Minimal satu gambar: file (`image`/`images[n]`) atau ID (`image_id`/
`image_ids`); tanpa itu → `422 image_required`. Format yang terbukti diterima
AYO sandbox: **PNG**; JPEG belum diuji. Tanpa file valid, AYO membalas pesan
`"Wajib Upload Gambar"`.

`image_ids` dipakai untuk mengatur urutan dan mempertahankan semua foto saat
update. `image_id` tetap diisi otomatis dari gambar pertama. Create mengirim
file pada part `images[0]`, `images[1]`, ...; update dengan file baru memakai
`multipart/form-data` (upload gambar baru saat update **belum diuji** ke AVM
asli).

Bentuk `holiday_prices` (contoh dari AVM):

```json
[
  {
    "field_id": 1669,
    "venue_id": 1330,
    "is_deleted_all": false,
    "holiday_price_data": [
      {
        "title": "Harga Libur",
        "duration": 60,
        "price": "150.000",
        "strike_price": "250.000",
        "holiday_price_history_id": 0,
        "times": [
          {
            "duration": 60,
            "price": 150000,
            "strike_price": 250000,
            "start_time": "00:00",
            "end_time": "00:00"
          }
        ],
        "time_slots": [
          {
            "day": "Senin",
            "is_open": true,
            "hours": [{"start": "08:00", "end": "21:00"}]
          },
          {"day": "Selasa", "is_open": false}
        ]
      }
    ]
  }
]
```

Layanan mengubah struktur itu menjadi kunci form berindeks, mis.
`holiday_prices[0][holiday_price_data][0][title]` dan
`holiday_prices[0][holiday_price_data][0][time_slots][0][hours][0][start]`.
`specific_prices` tetap dikirim sebagai **satu string JSON**.

- Hari tutup pada `time_slots[]` sebaiknya **tanpa** `hours`; layanan menghapus
  `hours` kosong otomatis.
- Detail AVM mengembalikan `specific_prices[].day_slot` (string JSON); layanan
  menormalkannya menjadi `special_price_slots[]` + `days[]` agar bentuk baca
  sama dengan bentuk tulis.
- Lapangan seed AVM (`1664–1669`) menolak update; gunakan lapangan baru.

Harga dikirim sebagai **bilangan bulat rupiah** (contoh `150000`, bukan
`"Rp150.000"`). Pada `multipart/form-data`, `specific_prices`/`holiday_prices`
dikirim sebagai **string JSON**, bukan `specific_prices[0][...]`. Bentuk tiap
entri `specific_prices` mengikuti AVM (`title`, `price`, `strike_price`,
`type`, `days[]`, `special_price_slots[]`, dst.); contoh lengkap ada di
`docs/INSTRUKSI_FIELD_HARGA_DASHBOARD_2026-12-04.md`. `field-list` AVM tidak
mengembalikan `specific_prices`/`holiday_prices`; layanan mengingat nilai yang
dikirim agar `PATCH` berikutnya tidak mengosongkannya, dan
`GET /fields/{field_id}` mengambil nilai sebenarnya dari AVM.

> Nama parameter tulis `specific_prices` adalah yang dipakai layanan dan sudah
> lolos uji sandbox; dokumen AYO menampilkannya terpotong (`specific_pric`).
> Konfirmasi akhir dilakukan dengan membaca kembali `specific_prices` lewat
> `GET /fields/{field_id}` setelah update.

Contoh JSON:

```bash
curl -s -X POST -H "X-API-Key: $KUNCI" -H "Content-Type: application/json" \
  -d '{"name":"Lapangan G","field_type":"indoor","base_price":150000,
       "duration_per_session":60,"sport_ids":[12],"image_id":123456}' \
  https://api.fitcitypadel.com/fields
```

Contoh multipart:

```bash
curl -s -X POST -H "X-API-Key: $KUNCI" \
  -F "name=Lapangan G" -F "base_price=150000" -F "duration_per_session=60" \
  -F "images[0]=@lapangan-g-1.png" \
  -F "images[1]=@lapangan-g-2.png" \
  https://api.fitcitypadel.com/fields
```

Respons:

```json
{ "saved": true, "action": "created", "field_id": 1688, "message": "Success", "synced": true }
```

Catatan:

- Respons create AYO **tidak** mengembalikan `field_id`; layanan menebaknya
  dengan membandingkan `field-list` sebelum/sesudah. Bila gagal menebak,
  `field_id` bernilai `null` — jalankan `POST /fields/sync` lalu cari dari
  `GET /fields`.
- `synced` = apakah baris lokal berhasil disegarkan setelah simpan. `false`
  tidak berarti penulisan AYO gagal.

### 4.3 `PATCH /fields/{field_id}`

Ubah lapangan. Body sama seperti create; semua field **opsional** (nilai yang
tidak dikirim diambil dari baris lokal). `name` tidak boleh kosong. Nilai
`base_price`, `strike_price`, `specific_prices`, `special_notes`, `is_web`, dan
`is_duplicate` yang tidak dikirim dipertahankan dari baris lokal, jadi PATCH
nama saja tidak mengosongkan harga.

```json
{ "saved": true, "action": "updated", "field_id": 10479, "message": "Success", "synced": true }
```

Error penting: `404 not_found` (lapangan tidak ada di tabel lokal),
`422 image_required` (lapangan belum punya gambar dan tidak ada `image`/
`image_ids`), `422 too_many_images` (lebih dari 10 gambar).

### 4.4 `DELETE /fields/{field_id}`

Hapus permanen lapangan lewat **API internal AVM**, bukan AYO Open API. Body
tidak diperlukan; layanan membangun payload lengkap dari baris lokal dan
mengirim `delete_field=true` ke `venue-owner/venue-field`.

```bash
curl -s -X DELETE -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/fields/1686"
```

```json
{
  "deleted": true,
  "field_id": 1686,
  "message": "Berhasil menghapus Data",
  "synced": true,
  "local_marked": true
}
```

- Butuh `AVM_WRITE_ENABLED=true` (sama seperti create/update).
- AVM **menolak** hapus bila lapangan masih punya jadwal aktif. Layanan
  mengembalikan `409 field_has_active_schedule` dengan pesan AVM, misalnya
  “Tidak dapat menghapus lapangan karena masih memiliki jadwal aktif …”.
  Booking tersebut harus dibatalkan/dipindahkan lebih dulu.
- Setelah AVM sukses, baris lokal ditandai `deleted_at` (bukan dihapus fisik),
  `is_active=0`, dan disembunyikan dari `GET /fields`, `GET /fields/{id}`,
  `PATCH`, serta pencarian ketersediaan.
- Bila `POST /fields/sync` berikutnya masih menemukan lapangan itu di AVM,
  tanda `deleted_at` dibersihkan dan lapangan tampil kembali.
- `synced=false`/`local_marked=false` berarti AVM sudah menghapus tetapi cache
  lokal gagal diperbarui; jalankan `POST /fields/sync?detail=true`.

Error penting: `403 write_disabled`, `404 not_found`,
`409 field_has_active_schedule`, `502 ayo_auth_failed`/`ayo_unavailable`.

---

### 4.5 `GET /operation-times`

Jadwal operasional **venue** (bukan per lapangan): `regular` (7 hari) dan
`specific` (pengecualian tanggal). Bawaan membaca **cache lokal**; panggilan
pertama mengisi cache dari AVM.

```bash
# cache (bawaan)
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/operation-times"

# paksa segar dari AVM
curl -s -H "X-API-Key: $KUNCI" \
  "https://api.fitcitypadel.com/operation-times?refresh=true"
```

```json
{
  "env": "sandbox",
  "venue_id": 1330,
  "fresh": false,
  "updated_at": "2026-12-05T05:00:00Z",
  "regular": [
    {"day": "Senin", "is_open": true,
     "hours": [{"id": 3647, "open": "08:00", "close": "22:00"}]}
  ],
  "specific": []
}
```

- `fresh=true`/`source` saat mengambil dari AVM; `fresh=false` dari cache.
- Cache disimpan di tabel `operation_times` (per tenant+venue).

### 4.5a `POST /operation-times/sync`

Tarik jadwal dari AVM, simpan ke cache, lalu kembalikan. Dipakai tombol
Sinkron pada halaman Atur hari & jam. Tidak butuh gerbang tulis.

```json
{
  "synced": true,
  "at": "2026-12-05T05:00:00Z",
  "regular": [ ... ],
  "specific": []
}
```

### 4.6 `POST /operation-times`

Simpan jadwal operasional venue lalu **segarkan cache**. **Gerbang terpisah**:
`AVM_SCHEDULE_WRITE_ENABLED=false` (bawaan) → `403 schedule_write_disabled`.
Di production juga butuh `AVM_ALLOW_PRODUCTION=true`.

```bash
curl -s -X POST -H "X-API-Key: $KUNCI" -H "Content-Type: application/json" \
  -d '{
    "type": "regular",
    "deleted_ids": [],
    "operation_times": [
      {"day": "Senin", "is_open": true,
       "hours": [{"id": 3647, "open": "08:00", "close": "22:00"}]}
    ]
  }' \
  https://api.fitcitypadel.com/operation-times
```

```json
{
  "saved": true,
  "cached": true,
  "message": "Berhasil menyimpan Data",
  "type": "regular",
  "regular": [ ... ],
  "specific": []
}
```

- `type`: `regular` (bawaan) atau `specific`.
- `operation_times`: untuk `regular` wajib memuat 7 hari; tiap hari
  `{"day", "is_open", "hours":[{"id"?,"open","close"}]}`; jam `HH:MM` dan
  tutup harus setelah buka.
- `deleted_ids`: ID jam yang dihapus (dari `hours[].id`).
- Layanan mengirim form berindeks ke AVM:
  `operation_times[0][day]`, `operation_times[0][hours][0][open]`,
  `deleted_ids[0]`, `type`, `mobile_token`.
- Mengubah jadwal **memengaruhi ketersediaan semua lapangan**. Uji sandbox
  lebih dulu; jangan nyalakan di production tanpa persetujuan.
- Error: `403 schedule_write_disabled`, `422 invalid_parameter`,
  `502 ayo_auth_failed`/`ayo_unavailable`.

## 5. Booking (tulis ke AYO lewat Open API resmi)

Menulis **reservasi** (`booking_source=reservation`) lewat AYO Open API
`create-reservation` / `cancel-reservation`. **Bukan** endpoint internal dan
bukan untuk membuat `order` aplikasi AYO.

### 5.1 Pengaman berlapis

Semua dicek berurutan; AYO **tidak** dipanggil bila gagal:

| Kondisi | Respons |
|---|---|
| `AYO_WRITE_ENABLED=false` (bawaan) | `403 write_disabled` |
| `"confirm"` bukan `true` | `400 confirm_required` |
| `AYO_ENV=production` dan `"confirm_production"` bukan `true` | `403 confirm_production_required` |
| `AYO_API_TOKEN`/`AYO_PRIVATE_KEY` kosong | `503 ayo_not_configured` |

Catatan: AYO memakai **403** untuk dua hal — kredensial ditolak **dan** kesalahan
validasi (mis. `start_time` bukan format `H:i:s`). Layanan memisahkannya dari
pesan: 403 yang menyebut kredensial/token → `502 ayo_auth_failed`; 403 lain →
`422 ayo_rejected` dengan `message` AYO. Layanan selalu mengirim jam ke AYO
sebagai `HH:MM:SS` (body API tetap menerima `HH:MM`).

### 5.2 `POST /bookings` — buat booking

| Field | Tipe | Wajib | Arti |
|---|---|---|---|
| `field_id` | int | ya | Harus ada di tabel `fields` pada DB serve mode aktif (ambil dari `GET /fields`) |
| `date` | `YYYY-MM-DD` | ya | Tanggal booking |
| `start_time` | `HH:MM` | ya | Jam mulai |
| `end_time` | `HH:MM` | ya | Jam selesai, harus > `start_time` |
| `total_price` | int ≥ 0 | ya | Total harga (rupiah) |
| `user.name` | string | ya | Nama pemesan |
| `user.email` | string | tidak | Email pemesan |
| `user.phone` | string | tidak | Telepon pemesan |
| `source_ref` | string | tidak* | ID pesanan dashboard untuk anti-dobel |
| `order_ref` | string | tidak | ID order pengelompokan (mis. satu order 5 sesi); lokal saja |
| `confirm` | bool | ya | Harus `true` |
| `confirm_production` | bool | di production | Harus `true` |

\* Sangat disarankan. Tanpa `source_ref`, pengiriman ulang bisa membuat booking
ganda.

```bash
curl -s -X POST -H "X-API-Key: $KUNCI" -H "Content-Type: application/json" \
  -d '{
        "field_id": 10479,
        "date": "2026-12-05",
        "start_time": "10:00",
        "end_time": "11:00",
        "total_price": 150000,
        "user": {"name": "Nama Pemesan", "phone": "081200000000"},
        "source_ref": "ORDER-2026-0001",
        "confirm": true
      }' \
  https://api.fitcitypadel.com/bookings
```

Sukses `200`:

```json
{
  "saved": true,
  "action": "created",
  "order_detail_id": 50586,
  "booking_id": "MN/1330/261201/0000001",
  "field_id": 10479,
  "date": "2026-12-05",
  "start_time": "10:00",
  "end_time": "11:00",
  "status": "SUCCESS",
  "message": "Success",
  "duplicate": false,
  "refreshed": true
}
```

- `order_detail_id` dipakai untuk cancel/replace. Simpan nilainya di pesanan
  dashboard. Untuk booking lama yang tidak pernah dibuat lewat layanan ini,
  dashboard belum tentu punya `order_detail_id`; lihat catatan di §8.
- `duplicate: true` berarti `source_ref` sudah pernah ditulis; AYO **tidak**
  dipanggil lagi dan hasil tersimpan dikembalikan.
- `refreshed` = data lokal tanggal itu berhasil disegarkan dari kalender AYO.

Perilaku:

- **Anti-dobel** per tenant berdasarkan `source_ref`.
- **Bentrok slot**: `409 slot_taken` bila ada booking aktif yang tumpang tindih
  di lapangan/tanggal sama (booking batal tidak dihitung). Pengecekan memakai
  salinan lokal, jadi AYO tetap penentu akhir; bila AYO menolak → `422
  ayo_rejected`.
- Semua penulisan dicatat di tabel audit `booking_writes` (tanpa
  token/signature).

### 5.3 `POST /bookings/{order_detail_id}/cancel` — batal

Body:

```json
{ "confirm": true, "source_ref": "ORDER-2026-0001-BATAL" }
```

`source_ref` opsional (jejak audit). Jangan memakai `source_ref` create di sini;
gunakan nilai terpisah (mis. `...-BATAL`) atau kosongkan, agar baris audit
create tidak tertimpa. Sukses `200`:

```json
{
  "saved": true,
  "action": "cancelled",
  "order_detail_id": 50586,
  "booking_id": "MN/1330/261201/0000001",
  "payment_link_id": 1951509,
  "refund_amount": 150000,
  "message": "Success",
  "refreshed": true
}
```

`payment_link_id`/`refund_amount` diisi bila slot itu tercatat di peta
`payment_link_slots` (acuan refund manual). Hanya berlaku untuk
`booking_source=reservation`. Pesanan aplikasi AYO (`order`) tidak dapat
dibatalkan lewat Open API; AYO akan menolak (`422 ayo_rejected`).

### 5.3a `POST /bookings/cancel-order` — batal beberapa slot satu order

Body:

```json
{ "order_ref": "ORDER-2026-0001", "confirm": true }
```

atau daftar eksplisit:

```json
{ "order_detail_ids": [1295920, 1295921, 1295922], "confirm": true }
```

- `order_ref` diambil dari slot aktif yang dibuat dengan `order_ref` sama.
- Tiap slot dibatalkan satu per satu lewat Open API; kegagalan satu slot
  dilaporkan, tidak menghentikan slot lain.
- Respons memuat `cancelled[]` (dengan `refund_amount`), `failed[]`,
  `cancelled_count`, `failed_count`, dan `refund_total`.
- Kebijakan paket: belum bayar + cancel sebagian → link lama otomatis
  `CANCELLED`; buat link baru untuk sesi tersisa. Sudah bayar → refund manual.

### 5.4 `POST /bookings/{order_detail_id}/replace` — ubah

Body **sama** seperti `POST /bookings` (field/tanggal/jam/harga/pemesan +
`confirm`). Alur: **batalkan dulu**, lalu buat ulang.

```json
{
  "saved": true,
  "action": "replaced",
  "cancelled": {
    "order_detail_id": 50586,
    "booking_id": "MN/1330/261201/0000001",
    "message": "Success"
  },
  "created": {
    "saved": true,
    "action": "created",
    "order_detail_id": 50587,
    "booking_id": "MN/1330/261201/0000002",
    "field_id": 10479,
    "date": "2026-12-06",
    "start_time": "10:00",
    "end_time": "11:00",
    "status": "SUCCESS",
    "message": "Success",
    "duplicate": false
  },
  "duplicate": false,
  "refreshed": true
}
```

Peringatan penting untuk dashboard:

- **Bersifat destruktif.** Bila pembatalan ditolak AYO, booking baru tidak
  dibuat (aman). Tetapi bila pembatalan **berhasil** lalu pembuatan gagal
  (mis. AYO menolak slot), booking lama sudah batal. Tampilkan pesan yang jelas
  dan sarankan pengguna membuat ulang secara manual.
- Validasi lokal (field, format, bentrok slot) dilakukan **sebelum**
  pembatalan, untuk mengurangi risiko itu.
- Slot booking yang sedang diganti dikecualikan dari cek bentrok.

### 5.5 Payment link single (`/payment-links`)

Pembuatan **single payment link** tersedia lewat layanan ini, bukan lewat
panggilan langsung dashboard ke AYO.

> **Wajib:** dashboard/aplikasi pemilik tidak boleh terhubung langsung ke AYO.
> `mobile_token` AYO tidak boleh diberikan, disimpan, atau dipakai di
> dashboard/browser. Cakupan: **single link** dan **multiple link**.

Semua endpoint di bawah memakai `X-API-Key` dan host/token AVM internal.
**Status uji:** mock **lulus**; **sandbox teruji** (6–7 Des 2026, venue
`1330`): single `1951500`; multiple `1951501`/`1951502`/`1951509`/`1951513`;
alur order `UJI-ORDER-154352` (link `1951511` → cancel 1 slot → `CANCELLED`
→ link baru `1951512`). **Production belum diuji.**

> **Zona waktu:** field waktu yang berasal dari AYO (`transaction_date`,
> `expired_date`, `created_at`) dikembalikan dalam **WITA** (zona venue,
> `AYO_TZ`). AYO mengirimnya dalam WIB; nilai mentah tetap disimpan di tabel
> audit. `updated_at` tetap **UTC** (akhiran `Z`). Setiap respons payment
> menyertakan `timezone`.

#### `GET /payment-links` — daftar link

Query:

| Nama | Wajib | Bawaan | Keterangan |
|---|---|---|---|
| `start_date` | tidak | hari ini (zona venue) | `YYYY-MM-DD` |
| `end_date` | tidak | hari ini | `YYYY-MM-DD`, tidak boleh sebelum `start_date` |
| `status` | tidak | `all` | Huruf/garis bawah, mis. `all` atau `PENDING` |
| `start_from` | tidak | `0` | Offset paginasi |
| `limit` | tidak | `10` | 1–50 |
| `is_recurring_schedule` | tidak | `0` | `0`/`1` |

> **Penting:** `start_date`/`end_date` memfilter berdasarkan **tanggal link
> dibuat/transaksi**, bukan tanggal main reservasi. Untuk menampilkan link
> milik sebuah booking, pakai rentang tanggal pembuatan link (umumnya hari
> ini), bukan tanggal booking.

Respons:

```json
{
  "env": "sandbox",
  "timezone": "Asia/Makassar",
  "start_date": "2026-12-05", "end_date": "2026-12-05",
  "status": "all", "start_from": 0, "limit": 10, "count": 1,
  "links": [
    {
      "payment_link_id": 1951499, "transaction_number": "AVMDEV...",
      "amount": 150000, "status": "PENDING", "transaction_status": "",
      "is_dp": 0, "is_multiple": 0, "payment_name": "Latihan",
      "note": "ERERE", "total_fields": 1, "total_slots": 1,
      "venue_id": 3749, "transaction_date": "2026-12-05 16:48:48",
      "expired_date": "2026-12-06 16:48:48", "created_at": "...",
      "updated_at": "...", "url": "", "random_token": "...",
      "phone": "62812..."
    }
  ]
}
```

- `url` dan `random_token` **sensitif**; jangan di-log, jangan disimpan di
  browser/log dashboard, dan jangan diteruskan ke pihak ketiga.
- **Temuan sandbox 8 Des 2026:** daftar dapat mengembalikan `url` **kosong**
  sementara `random_token` terisi (link `1951515`, multiple, 3 slot, status
  `PENDING`); tidak ada field URL lain. Bila `AYO_PAYMENT_LINK_BASE` diisi,
  layanan menyusun `url = <base>/<random_token>`; bila kosong, `url` dibiarkan
  kosong (tidak menebak). Production belum dikonfirmasi AYO, jadi bawaannya
  kosong.
- `phone` hanya muncul bila `AYO_EXPOSE_CUSTOMER_CONTACT=true`.
- `transaction_date`, `expired_date`, dan `created_at` sudah dalam **WITA**;
  jangan menambah 1 jam lagi. `updated_at` tetap UTC.
- Status lokal (`payment_links`) ikut diperbarui bila `payment_link_id` yang
  sama muncul di daftar.

#### `GET /payment-links/recommended-price` — nominal default

Query: `reservation_time_id` (wajib), `is_recurring_schedule` (bawaan `0`).
Respons memuat `field_price` (termasuk `price`, `field_id`, `date`,
`start_time`, `end_time`) dan `add_on_prices`.

Harga final slot = **`field_price.price`** (sudah termasuk pajak). Jangan
menjumlahkan `price_before_tax` + `total_tax`. Harga khusus (per hari/jam) dan
holiday sudah diterapkan AYO di nilai ini.

Slot yang sudah dibatalkan/tidak ada di AYO → `422` dengan
`{"error":{"code":"ayo_rejected","message":"Data jadwal tidak ditemukan"}}`
(terverifikasi sandbox 7 Des 2026). Ini bukan gangguan layanan; slot memang
tidak punya harga lagi.

#### `GET /payment-links/expiry-options` — masa berlaku

Respons `{"env": "...", "options": [{"id": 6, "name": "1 Jam", "value": 1}, ...]}`,
diurutkan menaik berdasarkan `value` (jam). Kirim `value`, bukan `id`.

#### `GET /payment-links/tnc` — persetujuan TnC

Respons `{"env": "...", "data": 1, "approved": true}`. `data = 0` berarti TnC
venue belum disetujui.

#### `POST /payment-links` — buat single link

Body:

```json
{
  "reservation_time_id": 1295911,
  "expired_in": 24,
  "amount": 150000,
  "is_dp": 0,
  "note": "opsional",
  "source_ref": "ORDER-123",
  "date": "2026-12-05",
  "confirm": true
}
```

| Nama | Wajib | Keterangan |
|---|---|---|
| `reservation_time_id` | ya | ID slot reservasi = `order_detail_id`/`id` reservasi. **Terverifikasi sandbox** (reservasi uji `1295913`); jangan menebak untuk production |
| `expired_in` | ya | Jam, 1–8760 |
| `amount` | **ya** | Jumlah yang harus dibayar untuk slot ini (rupiah) |
| `is_dp` | tidak | `0`/`1` |
| `note` | tidak | Maks. 255 karakter |
| `source_ref` | tidak | ID pesanan dashboard; mencegah dobel kirim |
| `date` | tidak | `YYYY-MM-DD`, hanya untuk audit |
| `confirm` | ya | Harus `true` |
| `confirm_production` | production | Harus `true` bila `AYO_ENV=production` |

Gate: `AYO_PAYMENT_WRITE_ENABLED=true` (bawaan `false`); production juga
`AYO_PAYMENT_ALLOW_PRODUCTION=true`. Tanpa itu:

- `403 write_disabled` — saklar tulis mati (AYO tidak dipanggil)
- `400 confirm_required` — tanpa `"confirm": true`
- `403 payment_production_disabled` — production belum disetujui
- `403 confirm_production_required` — production tanpa `"confirm_production": true`

Respons sukses:

```json
{
  "saved": true, "action": "created", "duplicate": false,
  "payment_link_id": 1951499, "reservation_time_id": 1295911,
  "venue_id": 3749, "amount": 150000, "amount_source": "explicit",
  "expired_in": 24, "expired_date": "2026-12-06 16:48:48",
  "timezone": "Asia/Makassar",
  "is_dp": 0, "payment_link_type": "Hanya jadwal ini", "status": "CREATED",
  "source_ref": "ORDER-123", "booking_date": "2026-12-05",
  "message": "Berhasil membuat link pembayaran"
}
```

- `status: "CREATED"` = status lokal setelah create; AYO tidak mengembalikan
  status. Nilai AYO (mis. `PENDING`) muncul setelah daftar link disegarkan.
  Setelah `expired_date` terlewati, status dapat menjadi `FAILED` (sandbox
  6 Des 2026).
- `expired_date` sudah dalam **WITA**. Nilai mentah AYO (WIB) disimpan di
  tabel audit, bukan dikembalikan ke dashboard.
- `duplicate: true` bila `source_ref` sudah pernah ditulis; AYO tidak dipanggil
  lagi dan hasil tersimpan dikembalikan.
- `409 payment_link_pending` bila AYO menolak karena slot masih punya link
  belum lunas (pesan AYO ditampilkan). Dua bentuk pesan yang pernah terlihat:
  `"Masih terdapat payment link yang belum dilunasi!"` (dokumen) dan
  `"Terdapat pembayaran jadwal reservasi yang masih pending."` (sandbox,
  6 Des 2026).
- `422 recommended_price_unavailable` bila harga rekomendasi tidak berisi
  nominal valid; isi `amount` eksplisit.
- Payment link **tidak** membuat/membatalkan reservasi dan tidak mengubah
  okupansi. Sandbox 6 Des 2026: setelah link `FAILED` (kedaluwarsa), reservasi
  tetap aktif (`removed_at` NULL, status `MANUAL`). Pembatalan saat link
  kedaluwarsa belum diotomatiskan (PRD OD-13).

#### `POST /payment-links/multiple` — satu link untuk beberapa sesi

Untuk pelanggan yang memesan beberapa sesi sekaligus agar cukup bayar sekali.
Body:

```json
{
  "reservation_time_ids": [1295920, 1295921, 1295922, 1295923, 1295924],
  "amounts": [150000, 150000, 200000, 200000, 150000],
  "expired_in": 24,
  "is_dp": 0,
  "payment_link_name": "5 sesi - ORDER-123",
  "source_ref": "ORDER-123",
  "confirm": true
}
```

- **`amounts` wajib**: satu angka per slot, urut sama dengan
  `reservation_time_ids`; jumlah elemen harus sama; tiap nilai >= 1.
- Total link = jumlah seluruh `amounts` (layanan yang menghitung).
- Tidak ada pembagian rata; nominal tiap sesi memakai angkanya sendiri.
- Sudah termasuk tambahan (raket/layanan) pada sesi terkait.
- AYO menerima nominal ≠ harga rekomendasi (sandbox `1951513`).

- `reservation_time_ids` minimal 2, maksimal 20, tidak boleh duplikat.
- `reservation_id` (`order_or_reservation_id`) diambil dari detail reservasi;
  `field_id` dari `get-recommended-price`. Dashboard cukup mengirim ID slot dan
  nominal.
- Gate sama dengan `POST /payment-links`.
- Sukses 200:

```json
{
  "saved": true, "action": "created", "duplicate": false, "is_multiple": true,
  "payment_link_id": 1951502,
  "reservation_time_ids": [1295920, 1295921, 1295922, 1295923, 1295924],
  "amounts": [150000, 150000, 200000, 200000, 150000],
  "amount": 850000, "amount_source": "explicit", "expired_in": 24,
  "expired_date": "2026-12-07 13:14:46", "timezone": "Asia/Makassar",
  "is_dp": 0, "payment_link_type": "Hanya Jadwal Ini", "status": "CREATED",
  "source_ref": "ORDER-123", "total_slots": 5,
  "message": "Berhasil membuat link pembayaran"
}
```

- `amount` = jumlah seluruh `amounts`; `amounts` = rincian per slot (acuan
  refund). `amount_source` selalu `"explicit"`.
  `status: "CREATED"` lokal; `PENDING`/`FAILED` muncul setelah daftar disegarkan.
- Slot bisa berasal dari `reservation_id` **berbeda** (teruji sandbox
  `1951502`); AYO menerima.
- **Cancel satu slot** dari multiple link membuat **seluruh** link menjadi
  `CANCELLED` (bukan berkurang sebagian). Untuk sesi tersisa, buat link baru
  (boleh langsung, tidak perlu menunggu kedaluwarsa).
- `409 payment_link_pending` bila salah satu slot masih punya link belum lunas.

> **Catatan durasi booking:** `POST /bookings` menolak `422` bila durasi tidak
> sama dengan `session_duration` lapangan (mis. 15:00–20:00 ditolak). Kirim satu
> request per sesi.

---

## 6. Webhook AYO (`POST /webhooks/ayo/{token}`)

Bawaan **mati** (`AYO_WEBHOOK_ENABLED=false`) → `404 not_found`.

Dua mode (`AYO_WEBHOOK_AUTH`):

| Mode | Cara verifikasi |
|---|---|
| `signature` (bawaan) | Path harus `/webhooks/ayo/booking`; header `X-AYO-Signature` = HMAC-SHA512(body mentah, `AYO_WEBHOOK_SECRET`) hex |
| `path` | `{token}` harus sama dengan `AYO_WEBHOOK_SECRET` |

Body: array JSON berisi objek booking (bentuk sama seperti respons kalender
AYO). Respons sukses:

```json
{ "error": false, "status_code": 200, "message": "Success" }
```

Error: `400 invalid_request`, `401 unauthorized`, `413 payload_too_large`,
`415 unsupported_media_type`, `422` (payload tidak valid), `429 rate_limited`,
`503 service_unavailable`.

---

## 7. Kode error

| HTTP | `code` | Arti |
|---|---|---|
| 400 | `confirm_required` | Endpoint tulis booking tanpa `"confirm": true` |
| 400 | `invalid_request` | Header `Content-Length` webhook tidak valid |
| 401 | `unauthorized` | `X-API-Key` salah/tidak ada |
| 403 | `feature_disabled` | `GET /customer` saat `AYO_EXPOSE_CUSTOMER=false` |
| 403 | `write_disabled` | Saklar tulis mati (`AYO_WRITE_ENABLED` / `AVM_WRITE_ENABLED`) |
| 403 | `confirm_production_required` | Production tanpa `"confirm_production": true` |
| 403 | `ayo_no_access` | Token AYO sah tetapi tidak punya akses venue |
| 404 | `not_found` | Lapangan/booking tidak ada di salinan lokal |
| 409 | `slot_taken` | Slot sudah terisi booking aktif lain |
| 413 | `payload_too_large` | Body webhook melebihi batas ukuran |
| 415 | `unsupported_media_type` | Webhook bukan JSON |
| 422 | `invalid_parameter` | Parameter tidak valid / format salah |
| 422 | `date_out_of_window` | Tanggal di luar jendela data |
| 422 | `image_required` | Tambah/ubah lapangan tanpa gambar |
| 422 | `ayo_rejected` | AYO menolak payload; `message` dari AYO |
| 429 | `rate_limited` | Melebihi batas laju |
| 500 | `internal_error` | Kesalahan tak terduga (tanpa detail internal) |
| 502 | `ayo_auth_failed` | Token/kredensial AYO ditolak |
| 502 | `ayo_unavailable` | Gagal menghubungi AYO |
| 503 | `service_unavailable` | Database sementara tidak tersedia |
| 503 | `ayo_token_missing` | Berkas token AYO belum ada/kosong |
| 503 | `ayo_not_configured` | Kredensial Open API/AVM belum diisi |

---

## 8. Catatan integrasi dashboard

1. **Urutan awal**: `GET /health` → `GET /fields` (isi dropdown lapangan).
   `POST /bookings` menerima `field_id` yang ada di tabel `fields` pada DB serve
   mode aktif (`GET /fields`); jika tidak ada, ditolak `404 not_found`.
2. **Idempotensi**: buat `source_ref` sekali per pesanan (mis. `ORDER-2026-0001`)
   dan pakai nilai yang sama saat retry. Jangan membuat `source_ref` baru untuk
   percobaan ulang.
3. **Jangan kirim ulang replace otomatis** setelah timeout: status bisa tidak
   pasti. Cek `GET /schedule`/`GET /changes` dulu.
4. **Konfirmasi pengguna**: tampilkan ringkasan lapangan, tanggal, jam, harga,
   dan nama pemesan sebelum mengirim `confirm: true`.
5. **Production**: kirim `confirm_production: true` hanya setelah pengguna
   menyetujui dialog konfirmasi kedua.
6. **Privasi**: jangan tampilkan telepon/email pelanggan kecuali
   `AYO_EXPOSE_CUSTOMER_CONTACT=true`; jangan menaruh `X-API-Key` di URL,
   log browser, atau repositori.
7. **Polling**: gunakan `GET /changes?since=<next_since>` setiap 30–60 detik;
   jauh lebih ringan daripada menarik `/schedule` berulang.
8. **Zona waktu**: semua tanggal/jam booking adalah waktu venue
   (`Asia/Makassar`), bukan UTC.
9. **Booking lama**: `order_detail_id` hanya dikembalikan saat create. Untuk
   reservasi yang sudah ada, `GET /schedule` memberikan `booking_id` numerik
   AYO; nilainya **belum diverifikasi** sama dengan `order_detail_id`. Sebelum
   mengandalkan cancel/replace booking lama, uji satu kasus di sandbox dan
   catat hasilnya di sini.

### Idempotensi per slot

Untuk coaching yang dikirim per slot, `source_ref` harus unik per reservasi:
`coaching:<order_id>:<sesi_id>:<slot_index>`. Jangan memakai satu `source_ref`
untuk dua slot. Retry create yang gagal memakai nilai yang sama; `duplicate:
true` mengembalikan `order_detail_id` tersimpan tanpa memanggil AYO lagi.

- **Cancel**: jangan kirim `source_ref` create; layanan memakai
  `cancel:<order_detail_id>`.
- **Replace**: kirim `source_ref` yang sama; layanan memperbarui baris audit ke
  id baru. Replace tidak atomik: bila create pengganti gagal, slot lama sudah
  batal. Tandai `replace_failed` dan gunakan akhiran percobaan baru (`:r2`),
  bukan `source_ref` lama.

### Alur create

```
dashboard → POST /bookings (confirm=true, source_ref=ORDER-…)
          → 200 saved=true, order_detail_id=50586
          → simpan order_detail_id + booking_id di pesanan dashboard
```

### Alur cancel

```
dashboard → POST /bookings/50586/cancel (confirm=true)
          → 200 action=cancelled
```

### Alur replace

```
dashboard → POST /bookings/50586/replace (body booking baru + confirm=true)
          → 200 action=replaced, created.order_detail_id=50587
          → perbarui order_detail_id pesanan dashboard
```
