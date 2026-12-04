# Tugas untuk Agen Dashboard — Menu Lapangan `/internal/field` (4 Des 2026)

## Pembuka

Anda bertugas di **VPS-DASH**, server Dashboard. Saat ini data lapangan masih
menyatu di dalam menu Coaching. Pemilik ingin menu **Lapangan** yang terpisah,
dengan route **`/internal/field`**, agar daftar lapangan (nama, harga dasar,
harga coret) bisa dilihat, ditambah, diedit, dan dihapus tanpa masuk ke
Coaching.

Layanan `ayo-sync` di **VPS-API** sudah menyediakan endpoint daftar, detail,
tambah, ubah, hapus, dan sinkron lapangan. Tugas Anda membangun UI dan alur
data di VPS-DASH; **jangan mengubah layanan di VPS-API** dan jangan memanggil
AVM langsung dari browser.

Dokumen ini adalah acuan kerja **gabungan**: tugas awal, ringkasan laporan
agen Dashboard, keputusan atas laporan, dan pekerjaan lanjutan. Baca seluruhnya
sebelum mengubah kode.

## Tugas awal (sudah dikerjakan sebagian)

Bagian ini adalah tugas awal. Status pelaksanaannya ada di §Status laporan agen;
pekerjaan yang tersisa ada di §Pekerjaan lanjutan.

1. **Buat menu dan route** `/internal/field`, terpisah dari Coaching.
2. **Tampilkan daftar lapangan** dari `GET /fields?detail=true`: nama, harga
   dasar, harga coret, status, jumlah gambar, dan aksi.
3. **Buat form tambah/edit** yang mengirim **semua** parameter form AVM, bukan
   hanya nama dan gambar (rincian di §6).
4. **Implementasikan hapus permanen** lewat `DELETE /fields/{field_id}` dengan
   dialog konfirmasi; tangani `409 field_has_active_schedule` (rincian di §10).
5. **Panggil sync saat halaman dibuka** dan rekonsiliasi mirror `ayo_fields`
   agar lapangan yang dihapus langsung di AVM ikut hilang (rincian di §5.4 dan
   §9.2a).
6. **Jaga lingkungan dan rahasia**: cocokkan `env` dari `/meta`, jangan
   menaruh `X-API-Key` di browser.
7. **Siapkan bukti** sesuai §11 sebelum menyatakan selesai.

Rincian teknis, kontrak API, contoh body, dan kriteria terima ada di bagian
berikut.

## Status laporan agen Dashboard

Laporan terakhir ada di
`docs/REPORT_AGENT_DASHBOARD_FIELD_2025-12-05.md` dengan status
**“Sebagian”**. Ringkasnya:

- **Sudah dibangun:** alur satu pintu Browser → VPS-DASH → VPS-API → AVM;
  backend `backend/api/internal/…` + `setup.sql`; `AyoClient` untuk
  list/detail/sync/create/patch/delete; endpoint BFF
  `/v1/internal/fields/*`; guard env/`X-AYO-Env`/`field_write_enabled`;
  mirror `ayo_fields.deleted_at`; audit `dash_audit`; validasi payload;
  multi-gambar; dialog hapus + `409`.
- **Dashboard:** menu `/internal/field`, urutan Internal = Schedule · Lapangan ·
  Coaching · CRM · Penjualan; gerbang peran; FieldBoard; notifikasi `deleted`;
  dialog Tambah/Ubah/Hapus/Nonaktifkan.
- **Bukti unit:** backend 383 pytest, dashboard 671 npm test, `tsc` bersih,
  `next build` lulus; smoke tanpa sesi 307/401; grep rahasia bersih.
- **Blocker yang dilaporkan:** kunci sandbox tidak terbaca, AVM tidak dapat
  dijangkau dari VPS-DASH, tidak ada browser, tidak bisa deploy (sudo).
- **Status blocker sekarang:** pemilik sudah menjalankan deploy Dashboard dan
  menu `/internal/field` bisa dibuka. VPS-API sudah diverifikasi:
  `sync=0,55 dtk`, `sync_detail=4,0 dtk`, `list=0,008 dtk`. AVM **tidak perlu**
  diakses dari VPS-DASH; screenshot AVM disediakan pemilik.

## Keputusan atas laporan

1. **Base64 → multipart: disetujui**, dengan syarat:
   - maksimal 5 MB per gambar dan 20 MB total per request;
   - hanya MIME PNG/JPEG yang valid;
   - Data API menolak base64 rusak/terlalu besar sebelum memanggil VPS-API.
2. **Tab lama “Lapangan AYO” di Coaching: hapus setelah menu baru lolos
   verifikasi.** Jangan hapus sebelum bukti live lengkap.
3. **Rekonsiliasi mirror di Data API: disetujui**, karena hanya Data API yang
   punya akses MariaDB.
4. **Akses live:** `AYO_SYNC_API_KEY` tetap di environment VPS-DASH, jangan
   dikirim ke chat. VPS-DASH tidak perlu token AVM.
5. **Kinerja:** page load wajib `POST /fields/sync` **tanpa** `detail`;
   `?detail=true` hanya untuk tombol Sinkron manual. Jangan ada double sync.
6. **Validasi:** `specific_prices`/`holiday_prices` harus bentuk lengkap AVM,
   bukan hanya “array objek”.
7. **Mirror guard:** respons `/fields` kosong tidak boleh menandai semua baris
   mirror deleted.
8. **Timeout 30 detik:** cukup untuk plain sync; manual Sinkron detail sekitar
   4 detik.

## Pekerjaan lanjutan (prioritas)

1. **Perbaiki kinerja buka halaman**:
   - page load: `POST /fields/sync` tanpa detail → `GET /fields?detail=true`;
   - `GET /v1/internal/fields` hanya baca cache/mirror, jangan memicu sync;
   - hilangkan double sync;
   - tampilkan daftar cache dulu, sync di latar belakang;
   - target: buka halaman < 2 detik pada kondisi normal.
2. **Batas base64/gambar** sesuai keputusan §Keputusan no. 1.
3. **Validasi bentuk lengkap** `specific_prices`/`holiday_prices` (hari
   Indonesia, `special_price_slots`, `is_deleted_all`, dll.).
4. **Guard mirror** untuk respons kosong/partial.
5. **Hapus tab lama** setelah verifikasi live selesai.
6. **Lengkapi bukti live §11**, termasuk hapus langsung di AVM lalu Sinkron.

## Istilah (penting)

- **VPS-API** — server layanan `ayo-sync`: kode di `/opt/ayo-sync`, service
  `ayo-sync`, mendengarkan `127.0.0.1:8000`, database lapangan di
  `/var/lib/ayo-sync`, menyimpan token AVM. **Semua endpoint `/fields`,
  `/meta`, `/bookings` ada di sini.** Perintah `systemctl`/`journalctl`/
  `curl 127.0.0.1:8000` dijalankan di VPS ini.
- **VPS-DASH** — server Dashboard: route `/internal/field`, tabel mirror
  `ayo_fields`, memanggil VPS-API lewat `https://api.fitcitypadel.com` dengan
  `X-API-Key` di sisi server. Perubahan kode Dashboard dijalankan di VPS ini.
- **AVM sandbox** — `beta-1.ayodev.xyz` / `avm-sandbox.ayodev.xyz`, tujuan
  request tulis lapangan yang diteruskan VPS-API. Bukan AYO Open API.

Alur: **Browser → VPS-DASH → VPS-API → AVM**.

Jangan menyebut “VPS” tanpa keterangan; selalu tulis VPS-API atau VPS-DASH.

**Ruang lingkup data:** semua data lapangan berasal dari **API internal AVM**
(`beta-1.ayodev.xyz`), **bukan AYO Open API** dan bukan endpoint kalender AYO.
Jangan memakai endpoint Open API/kalender AYO untuk menu ini.

## Status layanan (penting)

Per 4 Desember 2026 21:30 WIB, **VPS-API sudah menjalankan kode terbaru** untuk
harga, detail lapangan, multi-gambar, rekonsiliasi hapus, dan hapus permanen.
Meski demikian, verifikasi live tetap harus dilakukan di **sandbox**; jangan
menganggap fitur selesai hanya karena kode sudah terpasang.

Jangan menguji ke production. Semua uji memakai `AYO_ENV=sandbox`.

## Perubahan terbaru (wajib dibaca)

1. **Daftar lapangan adalah cache lokal.** `POST /fields/sync` sekarang
   merekonsiliasi daftar: lapangan yang tidak ada lagi di `field-list` AVM
   ditandai `deleted_at`/`is_active=0` dan **hilang dari `GET /fields`**.
   Respons sync memuat `deleted`. Jadi lapangan yang dihapus **langsung dari
   AVM** baru hilang dari Dashboard setelah Sinkron/muat ulang.
2. **Hapus permanen sudah tersedia** lewat `DELETE /fields/{field_id}`.
   Layanan mengirim `delete_field=true` ke AVM. Bila masih ada jadwal aktif,
   AVM menolak dan layanan membalas `409 field_has_active_schedule`.
3. **Baris lokal tidak dihapus fisik.** Setelah hapus, baris ditandai
   `deleted_at` (tombstone). Jangan menghapus baris mirror Dashboard secara
   fisik; tandai deleted agar riwayat/booking lama tidak kehilangan referensi.
4. **Jangan memakai `GET /fields` saja saat membuka halaman.** Panggil sync
   lebih dulu agar daftar sama dengan AVM.

## Aturan keras

1. **Rahasia tidak boleh masuk browser/log/test.** `AYO_API_KEY`, token AYO, dan
   `X-API-Key` hanya boleh ada di server Dashboard (proxy/BFF). Jangan pernah
   mengirimkannya ke JavaScript klien, log, screenshot, atau pesan commit.
2. **Jangan menebak mode.** Baca `GET /meta`; jika gagal, tampilkan “mode tidak
   diketahui” dan blokir semua tulis.
3. **Jangan mencampur sandbox dan production.** Cocokkan `env` dari `/meta`,
   `env` dari respons `/fields`, dan header `X-AYO-Env`. Jika berbeda, batalkan
   tulis dan tampilkan pesan.
4. **Hapus hanya lewat `DELETE /fields/{field_id}`.** Jangan memanggil AVM
   langsung dan jangan mengarang method/path AVM.
5. **Jangan mengubah kontrak layanan** dan jangan menambah fallback `field_id`
   tebakan.
6. **Jangan menyentuh menu Dashboard dan Analisis.**

## Endpoint layanan yang dipakai

Base URL contoh: `https://api.fitcitypadel.com` (produksi) atau URL sandbox
yang diberikan pemilik. Semua endpoint butuh `X-API-Key` **di server**.

| Kebutuhan | Method + path | Catatan |
|---|---|---|
| Identitas lingkungan | `GET /meta` | `env`, `field_write_enabled`, `venue_id`, `fields_count` |
| Daftar lapangan | `GET /fields?detail=true` | Nama, harga, gambar, status |
| Detail untuk form edit | `GET /fields/{field_id}` | Detail **segar** dari AVM, termasuk `specific_prices` & `images` |
| Sinkron + rekonsiliasi | `POST /fields/sync` | Read-only ke AVM; tandai lapangan yang hilang (`deleted`) |
| Sinkron + detail | `POST /fields/sync?detail=true` | Seperti di atas + `specific_prices` tiap lapangan |
| Tambah | `POST /fields` | JSON atau `multipart/form-data` |
| Ubah | `PATCH /fields/{field_id}` | JSON atau `multipart/form-data`; field yang tidak dikirim memakai nilai lokal |
| Hapus permanen | `DELETE /fields/{field_id}` | Tanpa body; 409 bila jadwal aktif |

### 5.1 `GET /meta`

```json
{
  "env": "sandbox",
  "venue_id": 1330,
  "timezone": "Asia/Makassar",
  "window_days": 30,
  "booking_write_enabled": true,
  "field_write_enabled": true,
  "fields_count": 9
}
```

- `field_write_enabled=false` → tombol Tambah/Edit/Hapus **nonaktif**.
- `env` menentukan kumpulan data. Jangan menebak dari ID lapangan.

### 5.2 `GET /fields?detail=true`

```json
{
  "env": "sandbox",
  "fields": [
    {
      "field_id": 1664,
      "name": "Padel #1",
      "sport": "Padel",
      "session_duration": 60,
      "open_time": "08:00",
      "close_time": "23:00",
      "description": "Lapangan indoor",
      "base_price": 150000,
      "strike_price": 200000,
      "specific_prices": [],
      "holiday_prices": null,
      "special_notes": "Harga akhir pekan",
      "is_active": 1,
      "is_duplicate": 0,
      "is_web": 1,
      "field_type": "indoor",
      "field_mat_type": "vinyl",
      "sport_ids": [12],
      "image_id": 2440,
      "images": [
        {"id": 2440, "priority": 1},
        {"id": 2441, "priority": 2}
      ],
      "image_ids": [2440, 2441],
      "managed_at": "2026-12-01T02:00:00Z"
    }
  ]
}
```

Tanpa `detail=true`, harga dan gambar **tidak** ikut. Menu Lapangan wajib
memakai `detail=true`.

### 5.3 `GET /fields/{field_id}`

Dipakai saat membuka form edit. Response:

```json
{
  "env": "sandbox",
  "fresh": true,
  "field": {
    "field_id": 1686,
    "name": "Test-0",
    "base_price": 200000,
    "strike_price": 0,
    "specific_prices": [],
    "holiday_prices": null,
    "special_notes": null,
    "image_id": 2440,
    "images": [
      {"id": 2440, "priority": 1},
      {"id": 2441, "priority": 2}
    ],
    "image_ids": [2440, 2441]
  }
}
```

- `404 not_found` → lapangan belum ada di cache lokal; jalankan
  `POST /fields/sync?detail=true` lalu coba lagi.
- Jangan menampilkan form edit dengan harga kosong hanya karena memakai
  `GET /fields` biasa.

### 5.4 `POST /fields/sync?detail=true`

Menyegarkan daftar dan mengambil detail tiap lapangan. Contoh respons:

```json
{
  "synced": true,
  "created": 0,
  "updated": 9,
  "deleted": 1,
  "total": 9,
  "details": {"ok": 9, "failed": 0},
  "at": "2026-12-04T12:00:00Z"
}
```

- Tidak menulis ke AVM.
- `deleted` = lapangan lokal yang tidak ada lagi di AVM dan ditandai
  `deleted_at`; daftar kosong tidak menandai apa pun.
- Bisa lambat (satu request AVM per lapangan); tampilkan loading dan tombol
  nonaktif selama proses.
- **Panggil sync saat halaman dibuka** (minimal `POST /fields/sync` tanpa
  `detail`, atau `?detail=true` bila perlu harga khusus), lalu
  `GET /fields?detail=true`. Ini membuat lapangan yang dihapus langsung dari
  AVM ikut hilang dari daftar Dashboard.

## 6. Payload lengkap — semua yang ada di form AVM

Menu Lapangan **bukan hanya nama dan harga**. Isi form harus memuat semua
parameter yang dikirim ke AVM. Gunakan tabel ini sebagai checklist.

| Parameter API | Tipe | Wajib | Contoh | Keterangan |
|---|---|---|---|---|
| `name` | string | ya | `"Lapangan G"` | Nama lapangan |
| `description` | string | tidak | `"Indoor, vinyl"` | Deskripsi |
| `sport_ids` | int[] | tidak | `[12]` | Bawaan `[12]` (Padel). Multipart: string JSON `"[12]"` |
| `field_type` | string | tidak | `"indoor"` | Jenis lapangan |
| `field_mat_type` | string | tidak | `"vinyl"` | Jenis alas |
| `duration_per_session` | int | tidak | `60` | Menit |
| `base_price` | int | ya (form) | `150000` | Rupiah, tanpa titik/koma |
| `strike_price` | int | tidak | `200000` | `0` bila tidak ada harga coret |
| `specific_prices` | array | tidak | lihat §6.1 | Harga khusus; JSON string pada multipart |
| `holiday_prices` | array | tidak | lihat §6.2 | Harga libur; layanan mengirim entri aman bila kosong |
| `is_active` | bool/int | tidak | `1` | `0` = nonaktif |
| `is_duplicate` | int | tidak | `0` | Bawaan `0` |
| `is_web` | bool | tidak | `true` | Bawaan `true` |
| `special_notes` | string | tidak | `"Harga akhir pekan"` | Catatan |
| `image_ids` | int[] | tidak* | `[2441, 2440]` | Urutan semua gambar lama; JSON array |
| `images[0]`, `images[1]`, … | file | tidak* | file PNG | Maks. 10 file; create wajib minimal satu |

\* Create wajib punya minimal satu gambar: file `images[0]` (disarankan) atau
`image_id`/`image_ids` yang sudah ada. `image_id` hanya gambar utama
(kompatibilitas); jangan dipakai untuk mengelola galeri.

`venue_id` **tidak perlu** dikirim Dashboard; layanan mengisinya dari
lingkungan aktif. `field_id` pada PATCH diambil dari URL, bukan body.

### 6.1 Bentuk `specific_prices`

Kirim array objek. Bentuk tiap objek mengikuti AVM:

```json
[
  {
    "id": 0,
    "field_id": 1688,
    "venue_id": 1330,
    "duration_per_session": 60,
    "is_priority": 0,
    "title": "Special Price 2",
    "price": 135000,
    "strike_price": 150000,
    "field_specific_price_history_id": 0,
    "id_update_lapangan_terpengaruh": null,
    "type": "day",
    "days": [
      {"day": "Senin",  "session_type": "unavailable", "time_slots": []},
      {"day": "Selasa", "session_type": "unavailable", "time_slots": []},
      {"day": "Rabu",   "session_type": "unavailable", "time_slots": []},
      {"day": "Kamis",  "session_type": "unavailable", "time_slots": []},
      {"day": "Jum'at", "session_type": "unavailable", "time_slots": []},
      {"day": "Sabtu",  "session_type": "unavailable", "time_slots": []},
      {"day": "Minggu", "session_type": "unavailable", "time_slots": []}
    ],
    "start_date": null,
    "end_date": null,
    "is_deleted_all": false,
    "special_price_slots": [
      {"day": "Senin",  "is_open": true,  "hours": [{"start": "18:00", "end": "19:00"}]},
      {"day": "Selasa", "is_open": false, "hours": []},
      {"day": "Rabu",   "is_open": false, "hours": []},
      {"day": "Kamis",  "is_open": false, "hours": []},
      {"day": "Jum'at", "is_open": false, "hours": []},
      {"day": "Sabtu",  "is_open": false, "hours": []},
      {"day": "Minggu", "is_open": false, "hours": []}
    ]
  }
]
```

- Nama hari memakai bahasa Indonesia persis seperti di atas (`Jum'at` memakai
  apostrof).
- `id` = `0` untuk entri baru.
- Layanan mengisi/menimpa `field_id`/`venue_id` agar menunjuk ke lapangan
  target.
- Jika form belum siap menyusun struktur ini, gunakan **textarea JSON** dengan
  validasi “harus array objek”. Jangan mengirim objek sederhana
  `{"day":1,"price":...}`.

### 6.2 Bentuk `holiday_prices`

Array objek dengan kunci yang dikirim sebagai `holiday_prices[i][key]` ke AVM.
Minimal:

```json
[
  {
    "field_id": 1688,
    "venue_id": 1330,
    "is_deleted_all": false
  }
]
```

- Boolean harus `true`/`false`.
- Bila Dashboard tidak mengisi, layanan mengirim satu entri aman
  (`is_deleted_all=false`) agar tidak menghapus harga libur.
- Jangan mengirim `holiday_prices: []` saat PATCH kecuali pengguna memang
  bermaksud mengosongkan.

### 6.3 Gambar

- Baca `images`/`image_ids` dari `GET /fields/{field_id}`.
- Tampilkan semua gambar sesuai urutan `image_ids`.
- Untuk menyusun ulang, kirim `image_ids` (JSON array) tanpa file.
- Untuk menambah foto, kirim file `images[0]`, `images[1]`, … bersama
  `image_ids` foto lama. Request menjadi `multipart/form-data`.
- Create: minimal satu file; gunakan `images[0]`, `images[1]`, ….
- Maksimal 10 gambar. Lebih dari itu → `422 too_many_images`.
- `image_id` hanya gambar utama; jangan mengandalkannya untuk galeri.
- Fitur **hapus satu gambar** belum tersedia di layanan; jangan tampilkan
  tombol hapus gambar sampai layanan menyediakannya.

### 6.4 Field AVM yang belum masuk kontrak tulis

Respons AVM juga memuat `status`, `date_published`, `is_permanent_active`,
`is_permanent_active_by`, `is_manual_duration`, `has_matchcam`, `ordering`,
`venue_sport_id`, `desc_points`, `certification`, dan `venue`. Dokumentasi form
yang diberikan **belum memastikan** nama parameter tulis untuk field-field itu.

- Jangan menambahkan input untuk field tersebut sebelum pemilik/AVM
  mengonfirmasi nama parameter tulisnya.
- Untuk status aktif/nonaktif, gunakan `is_active` (0/1).
- Jangan mengirim `has_matchcam`/`ordering`/`is_permanent_active` sebagai
  tebakan.

## 7. Contoh request

### 7.1 Create JSON (hanya gambar lama)

Gunakan ini hanya bila gambar sudah ada. Untuk create normal, pakai multipart.

```bash
curl -s -X POST "https://api.fitcitypadel.com/fields" \
  -H "X-API-Key: $AYO_SYNC_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Lapangan G",
    "description": "Indoor, vinyl",
    "sport_ids": [12],
    "field_type": "indoor",
    "field_mat_type": "vinyl",
    "duration_per_session": 60,
    "base_price": 150000,
    "strike_price": 200000,
    "specific_prices": [],
    "holiday_prices": [],
    "is_active": 1,
    "is_duplicate": 0,
    "is_web": true,
    "special_notes": "Harga akhir pekan",
    "image_ids": [2440]
  }'
```

### 7.2 Create multipart (dua gambar) — bentuk yang disarankan

```bash
curl -s -X POST "https://api.fitcitypadel.com/fields" \
  -H "X-API-Key: $AYO_SYNC_API_KEY" \
  -F "name=Lapangan G" \
  -F "description=Indoor, vinyl" \
  -F "sport_ids=[12]" \
  -F "field_type=indoor" \
  -F "field_mat_type=vinyl" \
  -F "duration_per_session=60" \
  -F "base_price=150000" \
  -F "strike_price=200000" \
  -F "specific_prices=[]" \
  -F "holiday_prices=[]" \
  -F "is_active=1" \
  -F "is_duplicate=0" \
  -F "is_web=true" \
  -F "special_notes=Harga akhir pekan" \
  -F "images[0]=@lapangan-g-1.png" \
  -F "images[1]=@lapangan-g-2.png"
```

### 7.3 PATCH nama saja (harga & gambar harus tetap)

```bash
curl -s -X PATCH "https://api.fitcitypadel.com/fields/1686" \
  -H "X-API-Key: $AYO_SYNC_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name": "Lapangan D Baru"}'
```

Layanan mengambil `base_price`, `strike_price`, `specific_prices`,
`holiday_prices`, `special_notes`, `image_ids`, dan field lain yang tidak
dikirim dari baris lokal.

### 7.4 PATCH urutan gambar

```bash
curl -s -X PATCH "https://api.fitcitypadel.com/fields/1686" \
  -H "X-API-Key: $AYO_SYNC_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name": "Lapangan D", "image_ids": [2441, 2440]}'
```

### 7.5 PATCH tambah gambar

```bash
curl -s -X PATCH "https://api.fitcitypadel.com/fields/1686" \
  -H "X-API-Key: $AYO_SYNC_API_KEY" \
  -F "name=Lapangan D" \
  -F "image_ids=[2440,2441]" \
  -F "images[0]=@foto-baru.png"
```

## 8. Respons dan error

Sukses create:

```json
{"saved": true, "action": "created", "field_id": 1688, "message": "Berhasil menyimpan Data", "synced": true}
```

Sukses update:

```json
{"saved": true, "action": "updated", "field_id": 1686, "message": "Berhasil menyimpan Data", "synced": true}
```

Kode error yang harus ditangani:

| HTTP | `code` | Arti |
|---|---|---|
| 403 | `write_disabled` | `AVM_WRITE_ENABLED=false`; nonaktifkan tombol tulis |
| 403 | `ayo_no_access` | Token sah tetapi tidak punya akses venue |
| 404 | `not_found` | Lapangan tidak ada di cache lokal |
| 422 | `invalid_parameter` | Body/parameter tidak valid |
| 422 | `image_required` | Create belum punya gambar |
| 422 | `too_many_images` | Lebih dari 10 gambar |
| 422 | `ayo_rejected` | AVM menolak payload; tampilkan pesan aman dari layanan |
| 502 | `ayo_auth_failed` | Token AVM ditolak/kedaluwarsa (kode layanan tetap `ayo_auth_failed`) |
| 502 | `ayo_unavailable` | AVM tidak dapat dihubungi |
| 503 | `ayo_not_configured` | Token AVM belum dikonfigurasi |

Jangan menampilkan token, URL lengkap berisi token, atau body mentah AVM.

## 9. UI yang diminta

### 9.1 Navigasi

- Tambah menu **“Lapangan”** dengan route **`/internal/field`**.
- Menu ini **terpisah** dari Coaching; jangan menaruhnya di dalam halaman
  Coaching.
- Jangan mengubah menu Dashboard dan Analisis.

### 9.2 Daftar

Kolom minimal:

| Kolom | Sumber |
|---|---|
| Nama | `name` |
| Harga Dasar | `base_price`, format `Rp150.000` |
| Harga Coret | `strike_price`; tampilkan `-` bila `0` |
| Status | `is_active` (Aktif/Nonaktif) |
| Gambar | jumlah `image_ids` |
| Aksi | Edit, Hapus, Nonaktifkan (opsional) |

- Saat halaman dibuka, jalankan urutan ini:
  1. `GET /meta` — jika gagal, tampilkan “mode tidak diketahui” dan blokir tulis.
  2. `POST /fields/sync` — rekonsiliasi daftar dengan AVM.
  3. `GET /fields?detail=true` — tampilkan data lokal yang sudah disegarkan.
  4. Bandingkan `env` `/meta` dengan `env` `/fields`; jika beda, batalkan.
- Tombol **Sinkron** memanggil `POST /fields/sync?detail=true`.
- Tombol **Tambah** membuka form create.
- Baris kosong → tampilkan panduan menjalankan Sinkron.
- `field_write_enabled=false` → sembunyikan/nonaktifkan tombol tulis.
- Bila `POST /fields/sync` mengembalikan `deleted > 0`, tampilkan notifikasi
  ringan: “N lapangan yang sudah dihapus di AVM disembunyikan dari daftar.”

### 9.2a Jika Dashboard punya mirror `ayo_fields`

Kalau daftar lapangan Dashboard dibaca dari tabel mirror (mis. `ayo_fields`)
dan bukan langsung dari respons API, mirror itu **wajib direkonsiliasi**:

1. Panggil `POST /fields/sync`.
2. Panggil `GET /fields?detail=true`.
3. Bandingkan ID di respons dengan ID di mirror:
   - ID baru → insert/update.
   - ID yang hilang dari respons → **tandai deleted** di mirror (jangan hapus
     fisik jika ada booking lama yang menunjuk ID itu).
4. Baru tampilkan daftar dari mirror yang sudah direkonsiliasi.

Jangan hanya melakukan insert/update ke mirror. Lapangan yang dihapus di AVM
tidak akan pernah hilang jika mirror tidak melakukan diff. `deleted` pada
respons sync adalah jumlah yang ditandai di layanan, bukan pengganti diff
mirror Dashboard.

### 9.2b Kinerja halaman

- **Saat halaman dibuka, jangan pakai `?detail=true`.** Cukup
  `POST /fields/sync` (satu request `field-list` AVM), lalu
  `GET /fields?detail=true` (baca cache lokal, cepat).
- `POST /fields/sync?detail=true` memanggil **satu request AVM per lapangan**
  (8 lapangan ≈ 9 request). Itu boleh untuk tombol **Sinkron** manual, bukan
  untuk setiap page load.
- Saat edit, baru panggil `GET /fields/{field_id}` (satu request AVM untuk
  lapangan itu).
- **`GET /v1/internal/fields` hanya membaca cache/mirror.** Jangan memanggil
  sync AVM dari endpoint daftar. Sync hanya di endpoint `/sync`.
- Pastikan **tidak ada double sync**: halaman dan BFF tidak sama-sama memanggil
  `POST /fields/sync` pada satu kali buka.
- Tampilkan daftar cache lebih dulu, lalu jalankan sync di latar belakang;
  jangan biarkan halaman kosong menunggu sync.
- Jika perlu, tambahkan cooldown sync 30–60 detik agar pindah-pindah halaman
  tidak memanggil AVM terus-menerus. Tombol Sinkron manual tetap boleh memaksa.
- Ukur dan catat durasi `POST /fields/sync` vs `?detail=true` di log Dashboard.

Contoh hasil ukur VPS-API (4 Des 2026): `sync=0,55 dtk`,
`sync_detail=4,0 dtk`, `list=0,008 dtk`. Artinya page load harus memakai sync
tanpa detail; `?detail=true` hanya untuk Sinkron manual.

### 9.3 Form tambah/edit

Bagian form:

1. **Informasi dasar**: nama, deskripsi, olahraga, jenis lapangan, jenis alas,
   durasi sesi.
2. **Harga**: harga dasar, harga coret, catatan harga.
3. **Harga khusus**: editor `specific_prices` (textarea JSON yang tervalidasi
   atau editor baris).
4. **Harga libur**: editor `holiday_prices`.
5. **Gambar**: galeri, urutan, tambah file.
6. **Pengaturan**: aktif/nonaktif, duplikat, web.

Validasi:

- `name` wajib, tidak boleh kosong.
- `base_price`/`strike_price` bilangan bulat ≥ 0; jangan kirim
  `"Rp150.000"`/`"150.000"`.
- `duration_per_session` bilangan bulat > 0.
- `specific_prices`/`holiday_prices` harus array objek.
- Create minimal satu gambar.
- Maksimal 10 gambar.

Saat edit:

- Ambil data dari `GET /fields/{field_id}`.
- Jangan mengirim `specific_prices: []`/`holiday_prices: []` kecuali pengguna
  mengosongkannya.
- Kirim `image_ids` agar foto lama tidak hilang.
- Setelah simpan, panggil ulang `GET /fields/{field_id}` dan
  `GET /fields?detail=true` untuk menampilkan hasil sebenarnya.

## 10. Hapus permanen

Hapus permanen **sudah tersedia** lewat layanan, memakai API internal AVM
(`delete_field=true` pada `venue-owner/venue-field`), bukan AYO Open API.

### 10.1 Endpoint

```http
DELETE /fields/{field_id}
X-API-Key: <kunci server Dashboard>
```

Tidak ada body. Layanan membangun payload lengkap dari baris lokal:
`field_id`, `venue_id`, `name`, `description`, `sport_ids`, `field_type`,
`field_mat_type`, `duration_per_session`, `base_price`, `specific_prices`,
`is_active`, `delete_field=true`, `holiday_prices[...]`,
`ordered_network_images[...]`, dan `mobile_token` AVM.

Jangan mengirim payload AVM dari Dashboard. Jangan memanggil AVM langsung.

### 10.2 Respons sukses

```json
{
  "deleted": true,
  "field_id": 1686,
  "message": "Berhasil menghapus Data",
  "synced": true,
  "local_marked": true
}
```

Setelah sukses: tutup dialog, hapus baris dari tabel, atau panggil ulang
`GET /fields?detail=true`.

### 10.3 Ditolak karena jadwal aktif

AVM menolak hapus bila lapangan masih punya jadwal aktif. Layanan membalas:

```json
{
  "error": {
    "code": "field_has_active_schedule",
    "message": "Tidak dapat menghapus lapangan karena masih memiliki jadwal aktif pada 2026-12-05 12:00 - 13:00 (reservation)"
  }
}
```

- HTTP `409`.
- Tampilkan pesan tersebut apa adanya (bukan “gagal sistem”).
- Jangan mengulang otomatis.
- Arahkan pengguna membatalkan/memindahkan booking lebih dulu, lalu coba lagi.
- Lapangan **tetap ada** dan tetap tampil.

### 10.4 Error lain

| HTTP | `code` | Tindakan |
|---|---|---|
| 403 | `write_disabled` | Nonaktifkan tombol hapus |
| 404 | `not_found` | Segarkan daftar; lapangan sudah tidak ada |
| 502 | `ayo_auth_failed` | Tampilkan token AVM bermasalah; jangan ulang agresif |
| 502 | `ayo_unavailable` | Tampilkan gangguan sementara; sediakan coba lagi |

### 10.5 UI

- Tombol **Hapus** merah, hanya untuk pengguna yang berwenang.
- Wajib dialog konfirmasi yang menyebut nama lapangan dan “permanen”.
- Jangan sediakan undo.
- Sediakan juga **Nonaktifkan** (`PATCH /fields/{id}` dengan
  `{"is_active": 0}`) sebagai alternatif saat hapus ditolak karena jadwal
  aktif.
- Catat aksi di audit log Dashboard (siapa, kapan, `field_id`, nama).

### 10.6 Hapus langsung dari AVM

Jika lapangan dihapus **langsung di AVM sandbox** (bukan lewat Dashboard):

- Dashboard tidak menerima event apa pun dari AVM.
- Cache lokal belum berubah sampai `POST /fields/sync` dijalankan.
- Setelah sync, lapangan itu ditandai `deleted_at` dan hilang dari
  `GET /fields`; respons sync memuat `deleted >= 1`.
- Jangan menghapus baris mirror Dashboard secara fisik; tandai deleted agar
  riwayat/booking lama tetap punya referensi.
- Karena itu, halaman Lapangan wajib memanggil sync saat dibuka dan menyediakan
  tombol **Sinkron**.

## 11. Bukti yang wajib dikirim agen Dashboard

Jangan menyatakan selesai tanpa bukti berikut:

1. Screenshot menu **Lapangan** di `/internal/field`, terpisah dari
   Coaching.
2. Respons `GET /meta` dan `GET /fields?detail=true` (tanpa `X-API-Key`).
3. Form tambah dengan **semua** field di §6 terisi; screenshot form.
4. Request body create (redaksi kunci/token) dan respons sukses.
5. Screenshot AVM sandbox yang menunjukkan lapangan baru, harga, dan kedua
   gambar.
6. `GET /fields/{field_id}` setelah create: harga, `specific_prices`,
   `image_ids`.
7. Edit **nama saja**: before/after `base_price`, `strike_price`,
   `specific_prices`, `image_ids` — harus sama.
8. Reorder gambar: before/after `image_ids` berubah, jumlah gambar tetap.
9. `specific_prices` diisi lalu dibaca balik; nilainya sama.
10. Hapus lapangan uji **tanpa jadwal aktif** → `200 deleted=true`; buktikan
    lapangan hilang dari daftar. Hapus lapangan **dengan jadwal aktif** → `409
    field_has_active_schedule`; lapangan tetap tampil.
10b. Hapus satu lapangan uji **langsung dari AVM sandbox**, lalu tekan
    **Sinkron** di Dashboard: lapangan harus hilang dari daftar dan respons
    `POST /fields/sync` memuat `deleted` minimal `1`. Ini membuktikan
    rekonsiliasi cache berjalan.
10c. Jika Dashboard memakai mirror `ayo_fields`: tunjukkan diff mirror
    sebelum/sesudah sync dan buktikan baris yang hilang dari AVM ikut
    ditandai/hilang dari daftar.
11. Nama test yang dijalankan dan jumlah lulus.
12. `grep` bukti tidak ada `X-API-Key`/token di kode klien, log, atau test.
13. **Bukti kinerja**: log/timing page load menunjukkan `POST /fields/sync`
    tanpa detail, bukan `?detail=true`; tidak ada double sync; buka halaman
    < 2 detik pada kondisi normal.
14. **Bukti batas gambar**: unggah gambar > 5 MB dan MIME tidak didukung →
    ditolak dengan pesan jelas; total > 20 MB ditolak.
15. **Bukti validasi bentuk**: `specific_prices`/`holiday_prices` dengan
    struktur lengkap AVM diterima; objek asal-asalan ditolak.
16. **Bukti guard mirror**: respons `/fields` kosong/partial tidak menandai
    semua baris mirror deleted.

## 12. Kriteria terima

- Route `/internal/field` ada dan menu terpisah dari Coaching.
- Daftar menampilkan nama, harga dasar, dan harga coret dari
  `GET /fields?detail=true`.
- Tambah lapangan mengirim **semua** parameter form AVM, bukan hanya nama dan
  gambar.
- Edit nama saja tidak mengosongkan harga, harga khusus, atau gambar.
- Multi-gambar dan urutannya tersimpan.
- `specific_prices`/`holiday_prices` berbentuk sesuai AVM.
- Mode sandbox/production tidak tercampur; `/meta` gagal → tulis diblokir.
- Tidak ada rahasia di browser/log/test.
- Hapus permanen memakai `DELETE /fields/{field_id}`; konfirmasi jelas, dan
  `409 field_has_active_schedule` ditampilkan apa adanya.
- Buka halaman < 2 detik pada kondisi normal; page load memakai sync tanpa
  detail dan tidak double sync.
- Gambar > 5 MB, MIME tidak didukung, atau total > 20 MB ditolak dengan pesan
  jelas.
- `specific_prices`/`holiday_prices` divalidasi bentuk lengkap AVM.
- Respons `/fields` kosong/partial tidak menandai semua mirror deleted.
- Tab lama “Lapangan AYO” di Coaching sudah dihapus/disembunyikan setelah
  verifikasi selesai.

## 13. Cara menjawab

Pilih salah satu, jangan mencampur:

- **“Selesai”** → sertakan 16 bukti di §11.
- **“Sebagian”** → sebutkan nomor yang belum, alasannya, dan jangan menyatakan
  menu Lapangan selesai.
- **“Terblokir”** → sebutkan blocker (mis. `/meta` tidak dapat dihubungi,
  token AVM ditolak, atau akses sandbox tidak tersedia) dan pekerjaan lain yang
  tetap selesai.