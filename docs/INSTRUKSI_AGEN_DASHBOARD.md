# Instruksi untuk Agen Dashboard — Satu Alur untuk Sandbox dan Production

Dokumen ini untuk agen yang memelihara **aplikasi dashboard** (server terpisah),
bukan layanan `ayo-sync`. Prinsipnya: **satu mode = satu kumpulan data**, dan
perpindahan mode (`AYO_ENV`) **tidak** memerlukan perubahan kode dashboard.

## 0. Ruang lingkup

Aturan environment di dokumen ini berlaku untuk **menu layanan internal**:

- Schedule
- Coaching (termasuk jadwal, paket, sesi, mapping lapangan)
- CRM
- Penjualan

Termasuk submenu, dropdown, filter, export, dan laporan di dalamnya. Semua wajib
mengikuti `env` dari `GET /meta`.

**Khusus CRM (keputusan 11 Desember 2026):** CRM dihitung dari **DB dashboard**,
bukan dari `/crm/*`. Kontrak kerja, label cakupan, dan uji terima ada di
`docs/DASHBOARD_CRM.md`. Endpoint `/crm/*` di `ayo-sync` dibekukan sebagai
legacy; jangan memakainya untuk angka CRM baru.

**Dikecualikan:** menu **Dashboard** dan **Analisis**. Keduanya adalah menu
khusus yang mengambil data publik AYO untuk analisis. Jangan mengubah sumber
data, filter env, atau alurnya berdasarkan dokumen ini. Menu itu juga tidak boleh
dipakai untuk menulis data operasional.

## 1. Perilaku layanan (berlaku sama di sandbox dan production)

- Layanan selalu menyajikan **satu lingkungan aktif**:
  - `AYO_ENV=sandbox` → lapangan (`1664`+), jadwal, booking = data sandbox.
  - `AYO_ENV=production` → lapangan (`10479`+), jadwal, booking = data produksi.
- Endpoint baca yang dipakai dashboard:
  - `GET /meta` → lingkungan aktif (`env`), venue, dan saklar tulis.
  - `GET /fields` → daftar lapangan lingkungan aktif (sumber `field_id`).
  - `GET /schedule?from=&to=` → booking pada rentang tanggal.
  - `GET /schedule/availability` / `.../day` → status slot.
- **Sumber daftar lapangan = tabel lokal layanan.** Perubahan lewat API layanan
  (`POST /fields`, `PATCH /fields/{field_id}`) langsung memperbarui `/fields`
  **dan** `/schedule` setelah request selesai. Perubahan yang dilakukan langsung
  di dashboard AYO (AVM) **tidak** otomatis terdeteksi; jalankan
  `POST /fields/sync` sekali untuk menyegarkan.
- Semua respons API mengirim `Cache-Control: no-store` dan header
  `X-AYO-Env` (lingkungan aktif). `GET /fields` juga memuat `env` di body.

## 2. Aturan wajib di dashboard

1. **Sumber `field_id` = `GET /fields`.** Jangan hardcode `10479`+ atau `1664`+.
2. **Sumber mode = `GET /meta`.** Jangan menebak mode dari ID lapangan atau dari
   konfigurasi browser. Bila `/meta` gagal, tampilkan "mode tidak diketahui" dan
   blokir penulisan sampai berhasil.
3. **Jangan meng-cache daftar lapangan** melewati muat ulang halaman. Bila
   memakai localStorage, sertakan penanda mode/waktu dan refetch saat halaman
   dibuka; jangan menahan daftar lama setelah mode berubah.
4. **Dropdown lapangan** di semua form diisi dari `GET /fields`; simpan
   `field_id` (angka), bukan nama.
5. **Tangani `status: "unknown"`** (artinya id tidak dikenal pada mode aktif):
   tampilkan "muat ulang daftar lapangan", panggil ulang `GET /fields`, lalu
   ulangi. Jangan menganggap `unknown` = tersedia.
6. **Jangan mencampur** data sandbox dan produksi dalam satu tampilan.
7. **Dashboard tidak boleh terhubung langsung ke AYO.** Jangan memanggil
   endpoint internal AYO (termasuk payment link) dari browser/server dashboard;
   semua lewat REST API `ayo-sync`. Jangan menyimpan atau menerima
   `mobile_token`, `api_token`, atau `private_key` AYO di dashboard. Payment
   link single hanya boleh dibuat lewat `POST /payment-links` (lihat
   `docs/API_SERVICE.md` §5.5); jangan menebak atau memanggil endpoint AYO.
8. **Verifikasi env saat sync lapangan.** Bandingkan `env` dari `GET /fields`
   (atau header `X-AYO-Env`) dengan `env` dari `GET /meta`. Jika berbeda,
   batalkan sync dan tampilkan error; jangan menulis mirror `ayo_fields`.
9. **Dashboard tidak punya saklar env sendiri.** Satu-satunya sumber mode adalah
   `GET /meta` dari layanan. Jangan menambahkan `AYO_ENV` di `.env` dashboard,
   tombol pilih sandbox/production, atau default tersembunyi. Bila layanan
   sandbox, seluruh dashboard (lapangan, jadwal, coaching, booking) memakai
   sandbox; begitu layanan dipindah ke production, dashboard ikut tanpa
   perubahan kode.
10. **Mode dibaca ulang, bukan disimpan.** Ambil `GET /meta` minimal saat halaman
   dibuka dan sebelum setiap penulisan. Jangan menyimpan `env` di cookie,
   localStorage, atau cache lintas sesi; simpanan lama bisa membuat dashboard
   menampilkan sandbox padahal layanan sudah production (atau sebaliknya).

## 3. Kontrak singkat

| Endpoint | Keterangan |
|---|---|
| `GET /fields` | `{ "env": "sandbox", "fields": [ { "field_id", "name", "sport", "session_duration", "open_time", "close_time" } ] }` |
| `GET /schedule/availability?date=YYYY-MM-DD&time=HH:MM[&duration][&field_id]` | `fields[].status`: `available`/`booked`/`past`/`unknown` |
| `GET /schedule/availability/day?date=YYYY-MM-DD[&duration][&field_id]` | slot per jam |
| `GET /schedule?from=&to=` | daftar booking (`field_name` sudah terisi) |
| `GET /payment-links?start_date=&end_date=` | daftar payment link (single/multiple yang sudah ada); filter = **tanggal link dibuat**, bukan tanggal main; `phone` hanya bila diizinkan |
| `GET /payment-links/recommended-price?reservation_time_id=` | nominal default |
| `GET /payment-links/expiry-options` | pilihan masa berlaku (jam) |
| `POST /payment-links` | buat single link; wajib `"confirm": true` dan saklar tulis layanan aktif |
| `POST /payment-links/multiple` | buat satu link untuk beberapa slot (`reservation_time_ids`, min 2) |

Booking multi-sesi: kirim satu `POST /bookings` per jam (durasi harus sama
dengan `session_duration`), pakai `order_ref` sama dan `source_ref` unik.
Batalkan satu order sekaligus dengan `POST /bookings/cancel-order`.

Catatan waktu: `transaction_date`, `expired_date`, dan `created_at` pada payment
link sudah dalam **WITA**; `updated_at` tetap UTC. Jangan menambah 1 jam lagi di
dashboard.

Semua butuh header `X-API-Key`.

## 4. Verifikasi (laporkan bukti)

1. `GET /fields` → hanya id lingkungan aktif.
2. Ubah nama lapangan **lewat API layanan** (`PATCH /fields/{field_id}`), lalu
   `GET /fields` dan `/schedule`: nama baru langsung tampil tanpa
   `POST /fields/sync`.
3. Availability dengan `field_id` dari `/fields` → `available`/`booked`/`past`,
   bukan `unknown`.
4. Di DevTools → Network, pastikan dashboard memakai `field_id` dari `/fields`
   dan tidak ada `10479` saat mode sandbox.
5. Uji mode production: `GET /fields` otomatis `10479`+; dashboard tidak perlu
   diubah.

## 5. Larangan

- Jangan hardcode `venue_id`, `field_id`, atau host AYO di dashboard.
- Jangan menulis data produksi atau mengubah layanan `ayo-sync`.
- Jangan menampilkan/menyimpan rahasia (`mobile_token`, `api_token`,
  `private_key`, `X-API-Key`) di frontend, log, atau commit.
- Jangan memanggil AYO langsung untuk payment link; semua lewat API layanan.
  Multiple payment link belum termasuk cakupan.

## 6. Kelola lapangan (nama, tambah, ubah) lewat API layanan

Kedepannya dashboard AYO (AVM) **tidak dipakai**; semua perubahan lapangan
dilakukan dari dashboard Anda melalui API layanan:

- Tambah lapangan: `POST /fields`
- Ubah lapangan (termasuk nama): `PATCH /fields/{field_id}`

Setelah setiap tulis, layanan langsung membaca ulang `field-list` dan
memperbarui tabel `fields` lokal (`save_and_sync`). Karena `/fields` dan
`/schedule` memakai DB yang sama, perubahan **langsung** terlihat di keduanya —
tanpa `/fields/sync` dan tanpa sync berkala.

Yang perlu diperhatikan:
1. Jangan mengubah lapangan langsung di AYO; perubahan di luar layanan tidak
   otomatis terdeteksi (butuh `POST /fields/sync` manual).
2. `PATCH /fields/{id}` memakai `field_id` dari `GET /fields`.
3. Tambah lapangan: respons AYO tidak mengembalikan `field_id` baru; layanan
   menebaknya dari selisih `field-list`. Bila hasil `field_id` null, jalankan
   `POST /fields/sync` sekali lalu ambil ID-nya dari `GET /fields`.
4. Tulis lapangan bergerbang `AVM_WRITE_ENABLED` (production juga butuh
   `AVM_ALLOW_PRODUCTION`).

## 7. Optimasi di sisi dashboard

Tujuan: banyak pengguna tetap lancar tanpa membanjiri layanan/AYO.

1. **`GET /fields` sekali per halaman** (bukan per ketikan, per komponen, atau
   per baris). Simpan hasil di memori halaman selama halaman terbuka.
2. **Cek ketersediaan harian**: gunakan
   `GET /schedule/availability/day?date=...` (satu request per hari) alih-alih
   memanggil per slot/per lapangan.
3. **Debounce** input pencarian/pilihan (mis. 300–500 ms) sebelum memanggil API.
4. **Interval polling wajar**: minimal 30–60 detik, atau pakai tombol refresh
   manual. Jangan polling tiap detik.
5. Jangan menyimpan daftar lapangan lintas mode di localStorage; API sudah
   mengirim `Cache-Control: no-store`. Bila menyimpan, sertakan penanda mode dan
   refetch saat halaman dibuka.
6. Gunakan header `X-Response-Time-Ms` pada respons untuk memantau request yang
   lambat; hindari mengulang request yang sama berkali-kali dalam satu render.

## 8. Sumber lapangan dan pemetaan coaching → AYO (wajib eksplisit)

**Sumber daftar lapangan untuk menjadwalkan = `GET /fields`** (atau mirror
`ayo_fields` yang difilter `env` aktif), sama dengan menu Schedule. Jangan
memakai `coaching_lapangan` sebagai sumber dropdown jadwal; master lokal itu
hanya untuk referensi paket/sesi dan data lama.

`coaching_lapangan` **tidak memiliki `env`**, sedangkan jumlah dan nama lapangan
bisa berbeda antar environment (contoh: sandbox 9 lapangan, production 6). Karena
itu tabel ini tidak bisa menjadi sumber daftar jadwal: mapping hanya
menerjemahkan baris yang sudah ada, ia tidak bisa memunculkan lapangan yang tidak
ada di master. Kalau form memakai master lokal, lapangan sandbox yang tidak punya
baris lokal tidak akan pernah tampil.

`coaching_lapangan` boleh tetap ada untuk data bisnis (kode/nama/relasi paket),
tetapi:
- ID-nya lokal (1,2,3,...), bukan `field_id` AYO.
- **Jangan pernah** memakai id/nama master coaching sebagai `field_id` AYO.
  Bila dikirim ke `POST /bookings`, layanan menolak `404 not_found` atau salah
  lapangan.
- Jika paket/sesi lama masih menyimpan `lapangan_id` lokal, terjemahkan lewat
  `coaching_lapangan_ayo` per environment.
- Jika tidak ada sesi/paket lama yang menyimpan `lapangan_id`, tabel mapping
  boleh kosong; alur baru tidak membutuhkannya. Jangan membuat tab mapping hanya
  untuk mengisi tabel kosong.
- Jika mapping tidak ada, blokir dengan pesan jelas; jangan fallback ke nama.
  Pencocokan lewat nama/token rapuh (nama bisa berubah).

### 8.2 Deprecasi `coaching_lapangan`

`coaching_lapangan` dan `coaching_lapangan_ayo` adalah skema lama. Jika form
sudah memakai `/fields` dan tidak ada sesi/paket lama yang menyimpan
`lapangan_id`, keduanya tidak diperlukan lagi.

Urutan penghapusan yang aman:

1. Hapus semua kode yang membaca/menulis kedua tabel; deploy dan verifikasi.
2. Pastikan `grep -rn "coaching_lapangan" backend/ dashboard/` tidak menemukan
   query aktif.
3. Backup database (khususnya kedua tabel) sebelum DDL.
4. Drop `coaching_lapangan_ayo` lebih dulu (ada FK ke `coaching_lapangan`),
   lalu `coaching_lapangan`.
5. Hapus DDL kedua tabel dari `setup.sql`/migrasi agar tidak dibuat lagi.
6. Jangan drop selama kode masih memakainya; halaman akan error.

Rancangan:
- `coaching_lapangan_ayo (lapangan_id FK, env TEXT, ayo_field_id INTEGER)`,
  unik `(lapangan_id, env)` dan `(env, ayo_field_id)`.
- FK komposit `(env, ayo_field_id)` → `ayo_fields(env, field_id)` **wajib**.
  Ini yang mencegah mapping menunjuk lapangan environment lain; jangan diganti
  FK tunggal ke `field_id`.
- `env` sebaiknya diberi `CHECK (env IN ('sandbox','production'))`.
- Isi mapping dari `GET /fields` (admin memilih), **bukan** hardcode/tebak nama.
- Dropdown dan cek ketersediaan memakai `field_id` dari `/fields` (env aktif).
- Buat pesanan coaching → `POST /bookings` dengan
  `field_id` dari `/fields` (atau `ayo_field_id` hasil mapping untuk paket
  lama), `source_ref = coaching:<order_id>:<sesi_id>:<slot>`, `confirm: true`,
  data pemesan. Simpan `order_detail_id`/`booking_id` per slot.
- Bila mapping env aktif belum ada untuk paket lama: **jangan menebak**;
  blokir dengan pesan jelas sampai pemetaan diisi.
- Cancel/replace memakai `order_detail_id` tersimpan; `source_ref` menjamin
  idempotensi saat retry.
- Pindah sandbox↔production: pilih mapping berdasarkan `AYO_ENV`; tidak perlu
  ubah kode.

Kontrak layanan yang mendukung: `GET /fields` (id/nama lingkungan aktif),
`POST /bookings` (tolak `404 not_found` bila id bukan milik env aktif,
`409 slot_taken` bila bentrok, `duplicate: true` bila `source_ref` diulang).

## 8.1 Aturan harga & pengiriman coaching ke AYO

- **Coaching memakai lapangan** → kirim reservasi ke AYO dengan
  `total_price` = **harga lapangan untuk sesi itu** (bukan harga paket
  coaching/jasa coach).
- **Coaching tanpa lapangan** → **jangan** kirim apa pun ke AYO.
- Kirim **per sesi lapangan**, bukan per paket:
  - satu sesi = satu reservasi = satu slot; bila sesi melebihi satu slot
    (`session_duration`), pecah menjadi beberapa baris sesi (satu per slot) atau
    tambahkan tabel anak per slot — **jangan** menyimpan satu
    `ayo_order_detail_id` untuk beberapa reservasi.
  - `source_ref` unik **per reservasi slot**, bukan per sesi:
    `coaching:<order_id>:<sesi_id>:<slot_index>` (atau `:<start_time>`).
    Memakai `source_ref` sesi yang sama untuk dua slot akan dianggap
    `duplicate: true` oleh layanan.
  - simpan `order_detail_id`/`booking_id` per slot; cancel/reschedule per slot.
- Tujuan AYO: mencatat pemakaian lapangan/okupansi agar slot tidak bisa
  dipesan lagi. Harga lapangan berasal dari DB internal dashboard; AYO hanya
  menerima porsi lapangan.
- Struktur tabel: lihat §8.2.

## 8.2 Representasi slot dan siklus `source_ref`

Satu sesi coaching bisa memakai lebih dari satu slot AYO. Jangan menyimpan satu
`order_detail_id` untuk beberapa reservasi. Gunakan tabel anak per slot:

```text
coaching_order(id, env, ...)
  UNIQUE (id, env)
coaching_sesi(id, env, order_id, session_date, start_time, end_time,
              lapangan_id, field_price, ...)
  UNIQUE (id, env)
  FOREIGN KEY (order_id, env) REFERENCES coaching_order(id, env)
coaching_sesi_slot(id, env, sesi_id, slot_index, start_time, end_time,
                   field_price, ayo_field_id, source_ref,
                   ayo_order_detail_id, ayo_booking_id, ayo_status,
                   last_error, attempt_count, ...)
  UNIQUE (sesi_id, slot_index)
  UNIQUE (env, source_ref)
  FOREIGN KEY (sesi_id, env) REFERENCES coaching_sesi(id, env)
```

- `slot_index` 0-based dan **stabil**; jangan dinomori ulang saat retry.
- `source_ref = coaching:<order_id>:<sesi_id>:<slot_index>`.
- `total_price` yang dikirim ke AYO = `field_price` slot itu, bukan harga
  seluruh sesi. Bila harga sesi mencakup beberapa slot, bagi per slot dan
  pastikan jumlahnya sama dengan harga sesi.
- Sesi harus kelipatan `session_duration` lapangan. Bila tidak, jangan menebak:
  tolak atau minta operator menyesuaikan.
- Respons `duplicate: true` memuat `order_detail_id`/`booking_id` tersimpan,
  jadi dashboard bisa memulihkan id tanpa membuat booking baru.

Status per slot:

| Status | Arti | Aksi |
|---|---|---|
| `pending` | request sedang/akan dikirim | kirim `POST /bookings` |
| `created` | AYO sukses atau `duplicate:true` | simpan id; jangan kirim ulang |
| `failed` | request gagal, belum ada booking | retry dengan `source_ref` sama |
| `cancelled` | cancel sukses | slot selesai; jangan pakai `source_ref` lagi |
| `replace_failed` | cancel sukses, create pengganti gagal | buat `source_ref` baru (`:r2`) |

Aturan cancel/replace:
- **Cancel**: `POST /bookings/{order_detail_id}/cancel`; jangan kirim
  `source_ref` milik create, biarkan layanan memakai `cancel:<order_detail_id>`
  agar baris audit create tetap utuh.
- **Replace**: `POST /bookings/{order_detail_id}/replace` dengan `source_ref`
  yang sama; layanan memperbarui baris audit ke id baru.
- Replace **tidak atomik**: bila create pengganti gagal, slot lama sudah batal.
  Tandai `replace_failed` dan jangan mengirim ulang dengan `source_ref` lama
  (akan dianggap `duplicate` dari booking yang sudah batal). Gunakan akhiran
  percobaan baru, mis. `...:<slot_index>:r2`.

## 9. Daftar tugas dashboard (prioritas)

### 9.1 Sebelum dipakai operator
1. **Deploy perbaikan yang sudah dibuat**: hapus peta hardcode, selalu baca
   `GET /fields`, cache diberi sidik lingkungan, banner "muat ulang daftar".
   Jalankan `ops/deploy-dashboard.sh` lalu `ops/verify_dashboard.sh`; kirim
   keluaran bagian 6.
2. **Tampilkan penanda lingkungan aktif** (SANDBOX/PRODUCTION) di header atau
   dekat pemilih lapangan, supaya operator tidak salah mengira sedang di
   production.
3. **Pastikan tidak ada `10479`** di request dashboard saat `AYO_ENV=sandbox`
   (cek DevTools → Network).
4. **Jangan pernah menaruh `X-API-Key` di browser**; semua panggilan layanan
   lewat server dashboard.

### 9.2 Samakan daftar lapangan dengan AYO
Pilih salah satu bentuk, lalu selesaikan migrasinya:

- **Opsi A (rekomendasi): cermin penuh.** Tabel lapangan dashboard diisi dari
  `GET /fields`; kunci = `field_id` AYO. FK coaching tetap ke baris cermin.
- **Opsi B: master lokal + pemetaan eksplisit** per environment
  (`lapangan_id, env, ayo_field_id`).

Langkah wajib:
1. Tambahkan `ayo_field_id` (atau tabel pemetaan) dan isi **sekali secara
   eksplisit** dari `GET /fields`; admin memverifikasi. Jangan menebak lewat
   nama/token.
2. Jangan hapus lapangan yang hilang dari `/fields`; tandai nonaktif agar
   riwayat coaching utuh.
3. Dropdown hanya menampilkan lapangan yang aktif di environment aktif.
4. Bila pemetaan kosong: **jangan** mengirim booking; tampilkan pesan dan
   biarkan operator memilih/menghubungi admin.

### 9.3 Coaching → AYO (per sesi)
1. Tambahkan tabel anak `coaching_sesi_slot` (lihat §8.2) dengan `ayo_field_id`,
   `field_price` per slot, `order_detail_id`, `booking_id`, dan `ayo_status`.
2. Saat sesi memakai lapangan: `POST /bookings` dengan `field_id` hasil
   pemetaan, `total_price = field_price`, `source_ref =
   coaching:<order_id>:<sesi_id>:<slot_index>`, `confirm: true`.
   Bila satu sesi memakai beberapa slot, **pecah menjadi beberapa baris sesi
   (satu per slot)** atau gunakan tabel anak; `source_ref` harus unik per slot.
3. Saat sesi tanpa lapangan: **tidak ada** panggilan ke AYO.
4. Simpan `order_detail_id`/`booking_id` **per slot**; status `ayo_pending` →
   `ayo_created`/`ayo_failed`. Jangan tandai terbooking sebelum AYO sukses.
5. Cancel/reschedule memakai `POST /bookings/{order_detail_id}/cancel` atau
   `/replace`, bukan membuat booking baru; lakukan per slot.
   - Cancel: tanpa `source_ref` create (layanan memakai `cancel:<id>`).
   - Replace: dengan `source_ref` yang sama; bila create pengganti gagal,
     tandai `replace_failed` dan pakai akhiran percobaan baru (`:r2`).
6. Retry create yang gagal dengan `source_ref` yang sama; `duplicate: true`
   berarti slot itu sudah pernah dibuat — ambil `order_detail_id` dari respons,
   jangan kirim ulang.

### 9.4 Penanganan error yang harus dibedakan
| Respons layanan | Tindakan dashboard |
|---|---|
| `403 write_disabled` | Tampilkan "tulis booking dimatikan"; jangan retry |
| `400 confirm_required` / `403 confirm_production_required` | Perbaiki request server; jangan retry |
| `404 not_found` | Pemetaan lapangan salah/kosong; minta admin perbaiki |
| `409 slot_taken` | Tampilkan slot terisi; minta operator pilih jam lain |
| `429 rate_limited` | Tunggu `Retry-After`; jangan spam |
| `502 ayo_auth_failed` / `503 ayo_not_configured` | Tandai `ayo_failed`; beri tahu admin |
| `duplicate: true` | Anggap sukses; pakai hasil tersimpan |

### 9.5 Optimasi
- `GET /fields` **sekali per halaman**, bukan per ketikan/komponen.
- Gunakan `/schedule/availability/day` (1 request per hari), bukan per slot.
- Debounce 300–500 ms; polling minimal 30–60 detik atau tombol refresh.
- Jangan menyimpan daftar lapangan lintas mode; `Cache-Control: no-store`
  sudah dikirim layanan.
- Pantau `X-Response-Time-Ms`; hindari request ganda dalam satu render.

### 9.6 Verifikasi akhir
1. Sandbox: semua `field_id` berasal dari `GET /fields` (1664+), tidak ada
   `10479`.
2. Ubah nama lewat `PATCH /fields/{id}` → `/fields` dan `/schedule` langsung
   berubah.
3. Buat pesanan coaching memakai lapangan → cek `order_detail_id` tersimpan,
   slot menjadi `booked`, dan booking tampil di `/schedule`.
4. Batalkan → slot kembali `available`.
5. Pesanan coaching tanpa lapangan → tidak ada request booking ke layanan.
6. Pindah `AYO_ENV` → daftar lapangan dan pemetaan ikut environment baru,
   tanpa deploy ulang dashboard.
7. Tidak ada `AYO_ENV` (atau saklar mode lain) di konfigurasi dashboard;
   `grep -rn "AYO_ENV" backend/ dashboard/` tidak menemukan variabel mode.


## 10. Isolasi data dashboard per environment (wajib)

Prinsip: **satu mode = satu kumpulan data**, termasuk data internal dashboard.
Saat layanan `AYO_ENV=sandbox`, pesanan coaching, pemetaan lapangan, dan semua
data terkait AYO harus disimpan/dibaca dari kumpulan data **sandbox**. Saat
`production`, gunakan kumpulan data **production**. Jangan mencampur.

### 10.1 Sumber mode
- Panggil `GET /meta` (butuh `X-API-Key`) di server dashboard.
- Gunakan `env` dari respons sebagai penentu kumpulan data.
- Jangan menebak dari ID lapangan (`1664`/`10479`), nama host, atau env browser.
- Bila `/meta` gagal: tampilkan "mode tidak diketahui" dan **blokir penulisan**
  booking/coaching sampai mode berhasil dibaca. Jangan memakai mode terakhir
  secara diam-diam.

### 10.2 Model data

**Keputusan: Opsi B** — kolom `env` pada tabel coaching/AYO, dengan pengaman
wajib berikut:

1. Satu repository data terpusat; **tidak ada** query mentah di luar repository.
2. `env NOT NULL` + `CHECK (env IN ('sandbox','production'))`; semua unique
   constraint menyertakan `env`.
3. Composite FK `(order_id, env)` dan `(sesi_id, env)` agar baris tidak bisa
   menyeberang environment. Tambahkan `UNIQUE (id, env)` pada tabel induk.
4. Retry worker wajib menerima `env` eksplisit; tidak boleh ada nilai default.
5. Backfill data lama ke `env='production'`.
6. Uji: baca/tulis lintas env harus gagal; reset sandbox hanya
   `WHERE env='sandbox'`.

Data login/admin/pengaturan umum tetap boleh di tabel bersama. Bila syarat 1–3
tidak bisa dijamin, gunakan **Opsi A** (database/schema terpisah per
environment) — jangan memakai `env` kolom tanpa pengaman di atas.

Rincian pilihan:

- **Opsi A (paling aman): database/schema terpisah per environment**
  (`dashboard_sandbox`, `dashboard_production`). Koneksi dipilih dari `env`.
  Sandbox dapat di-reset tanpa menyentuh production.
- **Opsi B: kolom `env` pada tabel terkait AYO/coaching**, dengan repository
  terpusat yang selalu menambahkan `WHERE env = :active_env`; unique constraint
  juga menyertakan `env`. Jangan menulis query filter secara ad hoc.

Tabel yang wajib ter-scope:
- `coaching_order`, `coaching_sesi`, `coaching_sesi_slot`
- `coaching_lapangan_ayo` (pemetaan lapangan)
- `ayo_fields` (cermin `GET /fields`)
- `coaching_lapangan` **bila masih dipakai menu internal**; tabel ini global
  (tanpa `env`) dan berisi 6 baris A–F, sehingga tidak boleh tampil di sandbox.
  Pilih salah satu: beri `env`, atau ganti sumbernya dengan `/fields`/`ayo_fields`.
- `coaching_paket` dan relasi paket→lapangan bila ada
- referensi `ayo_order_detail_id`/`ayo_booking_id`
- audit/retry log yang menyebut booking AYO

Data login/admin/pengaturan umum boleh dibagi, tetapi **data coaching tidak
boleh tampil lintas environment**.

### 10.3 Alur pesanan coaching
1. Server dashboard membaca `GET /meta` → `env`.
2. Ambil daftar lapangan dari `GET /fields` (env aktif). Dropdown jadwal memakai
   daftar ini, bukan `coaching_lapangan`.
3. Pilih kumpulan data `env` tersebut.
4. Jika paket lama merujuk `coaching_lapangan`, terjemahkan lewat
   `coaching_lapangan_ayo`. Mapping tidak ada → blokir, jangan menebak.
5. Simpan `coaching_order`/`coaching_sesi`/`coaching_sesi_slot` dengan `env`
   yang sama.
6. Panggil `POST /bookings` hanya untuk sesi yang memakai lapangan.
7. Simpan `order_detail_id`/`booking_id` pada baris `env` tersebut.
8. Jika mode berubah di tengah proses: batalkan penulisan, jangan menyimpan
   hasil ke environment lain.

### 10.4 Saat mode berubah
- Kosongkan cache daftar lapangan dan hasil ketersediaan.
- Muat ulang `GET /fields` dan pemetaan environment baru.
- Hentikan/ubah retry worker: **hanya** proses baris dengan `env` yang sedang
  aktif. Jangan pernah mengirim ulang booking production saat layanan sandbox.
- Jangan memindahkan data antar environment secara otomatis.

### 10.5 Uji wajib
1. Buat pesanan coaching di sandbox → baris hanya ada di dataset sandbox,
   `order_detail_id` tersimpan, dan `/schedule` sandbox menampilkan booking.
2. Pindah ke production → pesanan sandbox **tidak terlihat** dan retry sandbox
   tidak berjalan.
3. Buat pesanan production → hanya di dataset production.
4. Matikan `/meta` (mock 503) → dashboard menolak menulis, bukan memakai mode
   lama.
5. Dua sesi bersamaan di environment sama → tidak ada booking ganda
   (`source_ref` unik per slot).

### 10.6 Semua menu layanan internal, bukan hanya jadwal

Berlaku untuk **seluruh menu layanan internal**: Schedule, Coaching, CRM, dan
Penjualan — termasuk submenu, dropdown, filter, export, dan laporan di dalamnya.
Setiap query wajib `WHERE env = :active_env`; tidak ada tabel global yang boleh
tampil di sandbox.

| Menu | Sumber data |
|---|---|
| Schedule | `/schedule`, `/schedule/availability`, `/fields` |
| Coaching — lapangan | `/fields` atau `ayo_fields WHERE env` |
| Coaching — paket/sesi/pesanan | `coaching_paket`/`coaching_sesi`/`coaching_order` `WHERE env` |
| CRM | tabel CRM `WHERE env`; jangan campur pelanggan sandbox dan production |
| Penjualan | tabel penjualan `WHERE env`; termasuk paket, invoice, dan laporan |
| Dropdown lapangan | `/fields` env aktif |
| Export/laporan | query yang sama, `WHERE env` |

`coaching_lapangan` global (6 baris A–F, tanpa `env`) **tidak boleh** menjadi
sumber menu apa pun saat mode sandbox. Ganti dengan `/fields`, atau beri `env`
dan isi 9 baris sandbox secara terpisah.

**Dikecualikan:** menu **Dashboard** dan **Analisis** (crawler data publik AYO).
Jangan menambahkan filter env atau mengubah sumber datanya. Pastikan menu itu
tidak dipakai untuk menulis data operasional.

Verifikasi: pindah env → Schedule, Coaching, CRM, dan Penjualan berubah;
sandbox tidak menampilkan baris production, dan sebaliknya. Dashboard/Analisis
tetap seperti semula.

---

## 11. Order multi-sesi dan payment link

Berlaku untuk order dengan beberapa sesi (mis. 5 jam). Dashboard **tidak boleh**
memanggil AYO langsung dan tidak boleh menyimpan `mobile_token`.

### 11.1 Buat booking (satu request per sesi)

`POST /bookings` menerima **satu slot**. Untuk 5 sesi, kirim 5 request:

```json
{
  "field_id": 1686,
  "date": "2026-12-10",
  "start_time": "15:00",
  "end_time": "16:00",
  "total_price": 250000,
  "user": { "name": "Nama Pemesan" },
  "order_ref": "ORDER-123",
  "source_ref": "ORDER-123-S1",
  "confirm": true
}
```

- `order_ref` **sama** untuk semua sesi (lokal, tidak dikirim ke AYO).
- `source_ref` **unik per slot** (`-S1` … `-S5`). Jangan pakai satu `source_ref`
  untuk kelima request (slot 2–5 akan `duplicate: true`).
- Durasi harus sama dengan `session_duration` lapangan. Rentang 15:00–20:00
  ditolak `422`; kirim lima request satu jam.
- Simpan `order_detail_id` tiap slot; itu = `reservation_time_id` untuk payment.

### 11.2 Buat pembayaran sekali untuk semua sesi

Setelah kelima slot ada:

```json
POST /payment-links/multiple
{
  "reservation_time_ids": [1295935, 1295936, 1295937, 1295938, 1295939],
  "amounts": [150000, 150000, 200000, 200000, 150000],
  "expired_in": 24,
  "is_dp": 0,
  "payment_link_name": "ORDER-123",
  "source_ref": "ORDER-123-LINK",
  "confirm": true
}
```

- Satu link mencakup semua sesi; pelanggan bayar sekali.
- **`amounts` wajib**: nominal per slot, urut sama dengan `reservation_time_ids`;
  jumlah elemen harus sama; tiap nilai >= 1. Total = jumlah `amounts`.
- Single link: `amount` wajib.
- Tidak ada `total_amount` dan tidak ada fallback ke harga rekomendasi AYO.
- `amount_source` pada respons selalu `explicit`.
- `409 payment_link_pending` berarti salah satu slot masih punya link PENDING.
- Simpan `payment_link_id` di order dashboard.

### 11.3 Baca status

- `GET /payment-links?start_date=&end_date=` memfilter berdasarkan **tanggal
  link dibuat**, bukan tanggal main.
- Timestamp `transaction_date`/`expired_date`/`created_at` sudah **WITA**;
  `updated_at` UTC. Jangan menambah 1 jam lagi.
- `url`/`random_token` hanya untuk dikirim ke pelanggan; jangan di-log.

### 11.4 Cancel

**Belum bayar, cancel sebagian:**
1. `POST /bookings/{order_detail_id}/cancel` untuk slot yang dibatalkan.
2. Link lama otomatis menjadi `CANCELLED` (seluruh paket, bukan sebagian).
3. Buat link baru untuk sesi tersisa dengan `POST /payment-links/multiple`
   (atau `POST /payment-links` bila tersisa satu slot).

**Sudah bayar, cancel sebagian:**
1. Cancel slot seperti biasa.
2. Respons memuat `refund_amount` (nominal slot dari peta payment link).
3. Refund dilakukan **manual** oleh admin. Jangan otomatis membatalkan/mengubah
   link.

**Cancel semua slot satu order:**

```json
POST /bookings/cancel-order
{ "order_ref": "ORDER-123", "confirm": true }
```

Respons memuat `cancelled[]`, `failed[]`, dan `refund_total`.

### 11.5 Checklist uji dashboard

1. Buat order 5 sesi → 5 baris booking, `order_ref` sama, `source_ref` unik.
2. Buat satu multiple link → `is_multiple: 1`, `total_slots: 5`.
3. Cancel 1 slot (belum bayar) → link lama `CANCELLED`, link baru untuk 4 slot.
4. Cancel 1 slot (sudah bayar) → tampilkan `refund_amount`; jangan auto-refund.
5. Pastikan dashboard tidak memanggil AYO dan tidak menyimpan `mobile_token`.
