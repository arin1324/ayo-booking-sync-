# Rancangan CRM Fit City — Usulan

| | |
|---|---|
| Versi | `crm-plan-1` |
| Tanggal | 10 Desember 2026 |
| Status | **Diputuskan 11 Desember 2026: CRM dihitung di DB dashboard (opsi a).** §1–§16 menjadi alternatif yang tidak diimplementasikan. Kontrak kerja ada di `docs/DASHBOARD_CRM.md` |
| Acuan | `AGENTS.md` v1.7, `PRD.md`, `SPECS.md`, `docs/crm.md`, `docs/API_CRM.md`, `docs/API_SERVICE.md` |
| Sifat | Catatan keputusan dan alternatif. Bukan janji bahwa semua bagian sudah ada |

> **Pembaruan 10 Desember 2026 — arah baru.** Pemilik mengarahkan CRM dihitung dan ditampilkan **langsung di dashboard**, bukan menjadi bagian API `ayo-sync`. `ayo-sync` tetap menjadi gateway data AYO. Rancangan cermin direktori (§4–§16) menjadi **alternatif**, bukan arah utama. Lihat **§17**.

> **Pembaruan 11 Desember 2026 — keputusan final.** CRM memakai DB dashboard dengan **label cakupan jujur**. `/crm/*` di `ayo-sync` dibekukan sebagai legacy. Kontrak kerja untuk agen dashboard: `docs/DASHBOARD_CRM.md`. Ringkasan keputusan: **§18**.

---

## 1. Ringkasan usulan

CRM ini berpusat pada **pelanggan**, bukan pada booking. Booking hanya bukti aktivitas; identitas pelanggan tetap milik dashboard.

Pembagian peran yang diusulkan:

| Pihak | Peran |
|---|---|
| **Database dashboard** | **Pemilik data pelanggan**: nama, nomor HP, email, catatan, paket coaching, sisa sesi |
| **AYO** | Sumber **aktivitas booking** dan tempat slot lapangan ditulis |
| **`ayo-sync`** | Penghitung dan penyaji CRM: menggabungkan salinan direktori pelanggan dashboard dengan booking AYO, lalu menyajikan `/crm/*` |
| **Dashboard UI** | Satu-satunya tempat pelanggan ditambah/diubah; memanggil REST API `ayo-sync`, tidak pernah menghubungi AYO langsung |

Kalimat kunci:

> **Dashboard memberi identitas. AYO memberi aktivitas. `ayo-sync` menghitung, tidak memiliki pelanggan.**

Yang diusulkan baru:

1. **Direktori pelanggan dashboard** — salinan baca-saja di `ayo-sync`, agar daftar CRM memuat pelanggan dashboard (termasuk yang belum pernah bermain) dan tidak hanya nama dari booking.
2. **Pencocokan identitas** — nomor HP dinormalkan, lalu `ayo_customer_id`, lalu nama unik. Booking AYO yang tidak cocok tetap tampil sebagai **"belum tertaut"**, bukan pelanggan baru.
3. **Alur pemilih pelanggan** — gabungan `GET /customer` (turunan booking AYO) + database dashboard; tambah pelanggan hanya dari form coaching.
4. **Alur booking coaching** — dashboard → `ayo-sync` → AYO `create-reservation`; detail paket/sisa sesi tetap di dashboard.
5. **Pembacaan produksi lewat Open API resmi** — `GET /list-bookings/{venue_code}` menggantikan kalender internal, agar kontak pemesan dan status `CANCELLED` tersedia.
6. **Migrasi data lama sekali jalan** — tautkan booking AYO lama ke pelanggan dashboard; tidak ada penghapusan atau pembuatan pelanggan otomatis (§16).

Yang **tidak** diusulkan:

- dashboard menghubungi AYO langsung, atau menyimpan `mobile_token`/API token/private key;
- menulis data pelanggan ke AYO (AYO bukan master pelanggan);
- menandai booking coaching sebagai kategori khusus di CRM (diputuskan 30 November 2026: dihitung sebagai kunjungan biasa);
- membuat pelanggan otomatis dari booking AYO;
- membatalkan reservasi otomatis saat payment link kedaluwarsa;
- mengubah/menghapus baris booking saat pelanggan dashboard dihapus.

---

## 2. Kondisi saat ini (10 Desember 2026)

### 2.1 Yang sudah ada

| Bagian | Status | Keterangan |
|---|---|---|
| CRM P1 | **Ada di kode** | `GET /crm/meta`, `summary`, `customers`, profil, bookings, activity, transactions, habits, retention |
| CRM P2 | **Ada di kode** | Segmen, follow-up, interaksi, kampanye, saran gabung, `merge`/`unmerge` tamu |
| Identitas CRM | **Ada** | Akun `c:<customer_id>`, tamu `g:<nama-ternormalisasi>`; tamu berlabel "belum terverifikasi" |
| `GET /customer` | **Ada** | Turunan dari `bookings` + `customers`; akun + tamu, filter tipe, pencarian, paginasi |
| Tulis booking | **Ada** | `POST /bookings`, cancel, cancel-order, replace; gate `AYO_WRITE_ENABLED`, `confirm`, `confirm_production` |
| Payment link | **Ada** | Single dan multiple, teruji mock + sandbox terbatas; production menunggu OD-13 |
| Baca Open API | **Belum** | `AYO_CALENDAR_SOURCE=openapi` masih ditolak config; produksi masih membaca kalender internal |
| Direktori pelanggan dashboard | **Belum** | Tidak ada tabel/salinan pelanggan dashboard di `ayo-sync` |
| Pencocokan HP | **Belum** | `bookings` belum menyimpan `booker_phone`/`booker_email`; pencocokan tamu masih nama |
| Penanda coaching | **Tidak ada** | Sesuai keputusan: booking coaching = booking biasa |

### 2.2 Celah yang harus ditutup

1. **Pelanggan dashboard tidak muncul di CRM.** `/crm/customers` hanya membaca `bookings` + `customers` AYO. Pelanggan yang baru ditambahkan di dashboard, atau yang belum pernah booking, tidak terlihat.
2. **Data pelanggan bisa dobel.** Orang yang sama bisa muncul sebagai akun AYO (`c:`), nama reservasi manual (`g:`), dan pelanggan dashboard.
3. **Kontak pemesan order tidak tersimpan.** Pembacaan internal tidak memberi HP/email. Open API memberi kontak; menurut pemilik (10 Desember 2026), **order lewat aplikasi AYO selalu punya HP/email**. Reservasi manual bisa hanya nama. Pembacaan Open API belum diimplementasikan.
4. **Belum ada jalur resmi dari dashboard ke CRM.** Dashboard punya database sendiri, tetapi belum ada cara aman mengirim salinan direktori ke `ayo-sync`.
5. **Pemilih pelanggan belum punya aturan final.** Keputusan masih terbuka (§13).

---

## 3. Arsitektur yang diusulkan

```
┌──────────────────────────────┐
│  Database dashboard          │
│  (MASTER pelanggan)          │
│  nama, HP, email, coaching   │
└──────────────┬───────────────┘
               │ snapshot direktori (REST, X-API-Key)
               ▼
┌──────────────────────────────┐        GET /list-bookings        ┌─────────────┐
│  ayo-sync                    │ ◄─────────────────────────────── │  AYO Open   │
│  - salinan direktori (baca)  │                                  │  API resmi  │
│  - bookings lokal            │ ── create/cancel-reservation ──► │             │
│  - /crm/* (hitung + saji)    │                                  └─────────────┘
└──────────────┬───────────────┘
               │ REST /crm/*, /customer, /bookings
               ▼
┌──────────────────────────────┐
│  Dashboard UI                │
│  Ringkasan, Data Pelanggan,  │
│  Profil, Coaching, Retensi   │
└──────────────────────────────┘
```

Aturan arsitektur:

1. **Satu pemilik identitas.** Hanya dashboard yang boleh membuat/mengubah/menghapus pelanggan.
2. **Satu salinan baca-saja.** `ayo-sync` menyimpan salinan direktori untuk keperluan hitung; salinan tidak pernah menjadi sumber kebenaran.
3. **Tidak ada pembuatan otomatis.** Booking AYO tidak pernah membuat baris direktori.
4. **Tidak ada akses DB silang.** Dashboard hanya memakai REST.
5. **Penulisan ke AYO tetap bergerbang.** Hanya lewat Open API resmi, hanya `reservation`, dengan `confirm` dan `AYO_WRITE_ENABLED`.

---

## 4. Sumber data dan kepemilikan

| Data | Master | Salinan di `ayo-sync` | Dipakai untuk |
|---|---|---|---|
| Nama pelanggan | dashboard | `crm_customer_dir.name` | tampilan, pencocokan nama |
| Nomor HP | dashboard | `crm_customer_dir.phone`, `phone_norm` | pencocokan utama, `wa_link` |
| Email | dashboard | `crm_customer_dir.email` | tampilan bila diizinkan |
| `ayo_customer_id` | dashboard (bila ada) | `crm_customer_dir.ayo_customer_id` | pencocokan akun |
| Kategori coaching/booking | dashboard | `crm_customer_dir.kinds` | badge/filter; **bukan** penanda booking |
| Status pelanggan dashboard | dashboard | `deleted_at` (soft delete) | menyembunyikan dari CRM |
| Booking | AYO | `bookings` | kunjungan, durasi, nilai, status |
| Kontak pemesan booking | AYO Open API | `bookings.booker_phone/email` | pencocokan + tampilan; order lengkap, reservasi manual bisa kosong |
| Paket/sisa sesi coaching | dashboard | **tidak disalin** | hanya dashboard |
| Catatan/interaksi CRM | `ayo-sync` | `crm_interactions` | tindak lanjut |

Prinsip privasi:

- Salinan direktori memuat PII. DB `ayo-sync` wajib berizin ketat (file `600`, user layanan), backup terbatas, dan tidak pernah di-log.
- Body `POST /crm/directory/sync` tidak boleh dicatat di log (nama/HP/email).
- Respons CRM hanya menampilkan kontak bila `AYO_EXPOSE_CUSTOMER_CONTACT=true` (aturan lama tetap).
- Dashboard tidak boleh menerima `mobile_token`, API token, atau private key AYO.

### 4.1 Satu tabel pelanggan di dashboard

Dashboard mencatat **dua kategori pelanggan dalam satu tabel pelanggan**:

1. **Pelanggan coaching** — berlangganan paket coaching;
2. **Pelanggan booking** — pernah/tidak pernah booking biasa.

Konsekuensi untuk rancangan:

- Yang disalin ke `ayo-sync` adalah **tabel pelanggan itu**, bukan dua tabel terpisah. Satu baris = satu orang; jangan menduplikasi orang yang ada di dua kategori.
- Kategori coaching/booking boleh ikut sebagai `kinds` (baca-saja) untuk badge/filter di CRM. Yang **tidak** ditandai tetap **baris booking** coaching di AYO; kategori pelanggan tidak mengubah hitungan kunjungan.
- Detail paket, sisa sesi, dan riwayat coaching tetap di dashboard dan **tidak** disalin.
- Bila satu orang termasuk coaching dan booking, kirim `kinds: ["coaching","booking"]`; CRM tetap menampilkan **satu baris**.

---

## 5. Identitas dan pencocokan

### 5.1 Kunci kanonis

| Kunci | Arti | Keterangan |
|---|---|---|
| `d:<dashboard_id>` | pelanggan dashboard | **kanonis** untuk pelanggan dashboard |
| `c:<customer_id>` | akun AYO | dipakai bila tidak ada padanan dashboard |
| `g:<nama-ternormalisasi>` | tamu/reservasi manual | "belum terverifikasi" |

Pelanggan dashboard yang cocok dengan booking memakai kunci `d:`. Kunci lama `c:`/`g:` tetap dapat dibuka di endpoint profil dan diarahkan ke profil kanonis (`canonical_key`), agar tautan lama tidak rusak.

### 5.2 Urutan pencocokan

Dari paling kuat:

1. **`ayo_customer_id`** — bila dashboard menyimpan ID akun AYO.
2. **Nomor HP ternormalisasi** — buang non-digit, `0…` → `62…`, `8…` → `628…`; cocokkan dengan `customers.phone` atau `bookings.booker_phone`.
3. **Nama ternormalisasi, hanya bila unik** — bila ada lebih dari satu kandidat, **jangan** mencocokkan; tampilkan "belum tertaut".

Aturan tambahan:

- **Keterangan pemilik (10 Desember 2026):** booking `order` dari aplikasi AYO **selalu** membawa HP/email; contoh `"-"` di dokumentasi AYO bukan representasi data order venue ini. Pencocokan HP untuk order dapat diandalkan. Reservasi manual bisa tanpa HP; pencocokan jatuh ke nama.
- Satu nomor HP hanya untuk **satu** pelanggan dashboard aktif. Bila duplikat, seluruh snapshot ditolak (`409`), dashboard harus merapikan.
- Satu booking hanya boleh diklaim **satu** pelanggan dashboard.
- Nama sama tetapi HP berbeda → dua pelanggan berbeda; booking tanpa HP menjadi ambigu → "belum tertaut".
- Nama `-`, kosong, atau tidak valid → dikelompokkan sebagai **"Tanpa nama"** (`g:tanpa-nama`) supaya kunjungan tidak hilang, dengan label belum terverifikasi.
- Alias tamu (`crm_customer_alias`) diterapkan sebelum pencocokan direktori; bila kunci alias sudah digabung, pencocokan memakai kunci kanonis hasil alias.

### 5.3 Hasil penggabungan

Setiap baris `/crm/customers` memiliki:

```json
{
  "customer_key": "d:cust-123",
  "dashboard_id": "cust-123",
  "origin": "dashboard+ayo",
  "identity_verified": true,
  "link_status": "linked",
  "kinds": ["coaching"],
  "matched_by": "phone",
  "matched_keys": ["c:555", "g:pelanggan-a"],
  "name": "Pelanggan A",
  "phone": "0812…",
  "registered_at": "2026-12-01",
  "first_seen_date": "2026-08-16",
  "last_visit_date": "2026-12-05",
  "visits": 5,
  "status": "active"
}
```

Nilai `origin`:

| `origin` | Arti |
|---|---|
| `dashboard` | pelanggan dashboard, belum/tidak punya booking |
| `ayo` | kontak dari booking AYO, belum tertaut ke dashboard |
| `dashboard+ayo` | cocok dan sudah digabung |

`kinds` berasal dari dashboard: `coaching`, `booking`, atau keduanya. Untuk kontak AYO yang belum tertaut, `kinds` kosong. Kategori ini **tidak** menandai baris booking di AYO; ia hanya badge/filter pelanggan.

Nilai `link_status`:

| `link_status` | Arti |
|---|---|
| `linked` | punya padanan dashboard |
| `unlinked` | hanya dari AYO; **bukan** pelanggan baru |

`identity_verified` bernilai `true` bila:

- akun AYO (`customer_id > 0`), atau
- pelanggan dashboard yang punya nomor HP valid, atau
- pelanggan dashboard yang cocok dengan booking lewat HP/`ayo_customer_id`.

Selain itu `false` (nama saja), termasuk pelanggan dashboard lama tanpa HP dan tamu reservasi manual. Dashboard wajib memberi label yang sesuai; jangan menyembunyikan status ini.

Baris direktori yang `deleted_at` tidak tampil di CRM; kunci `d:`-nya menjadi `404 not_found`. Booking yang tadinya cocok kembali tampil sebagai `c:`/`g:` **belum tertaut**, bukan dihapus.

### 5.4 Status pelanggan baru

Pelanggan dashboard yang belum pernah bermain memerlukan status sendiri:

| Status | Label | Dasar |
|---|---|---|
| `registered` | **Terdaftar, belum bermain** | ada di direktori, belum ada kunjungan |

`segments` kosong, `follow_up` dapat memberi alasan `registered_never_visited` (prioritas rendah) bila nanti diinginkan. Status lama (`new`, `active`, `declining`, `inactive`, `dormant`) tidak berubah untuk pelanggan yang punya aktivitas.

### 5.5 Mengapa CRM tetap perlu data booking

CRM bukan buku kontak. Ada dua lapis data:

| Lapis | Isi | Sumber |
|---|---|---|
| **Identitas** | nama, HP, email, kategori, paket coaching | dashboard |
| **Aktivitas** | kunjungan, jam bermain, transaksi, status, retensi | booking AYO |

`GET /list-bookings` **bukan sumber data pelanggan**. Ia sumber **aktivitas** dan, untuk order AYO App, membawa `booker_name/phone/email` yang dipakai untuk mencocokkan booking ke pelanggan dashboard.

Tanpa riwayat booking:

- pelanggan dashboard hanya tampil sebagai baris tanpa kunjungan;
- tidak ada dasar untuk “pelanggan aktif”, “terakhir bermain”, retensi, segmen, atau transaksi;
- pelanggan lama yang hanya dikenal dari AYO tidak bisa ditemukan atau dicocokkan.

Karena itu migrasi pelanggan lama **selalu** membutuhkan riwayat booking. Data pelanggan tetap di dashboard; yang diambil dari AYO adalah jejak aktivitasnya.

Alternatif `customer-lists` internal tidak dijadikan jalur utama karena:

- fiturnya masih **dimatikan** (`AYO_CUSTOMER_ENABLED=false`);
- hanya mencakup akun AYO App, **tidak** memuat reservasi manual;
- bukan Open API resmi; dan
- CRM tetap butuh booking untuk menghitung kunjungan/transaksi.

---

## 6. Direktori pelanggan dashboard (usulan endpoint)

### 6.1 `POST /crm/directory/sync`

Menyalin snapshot direktori dashboard ke `ayo-sync`. **Bukan** penulisan ke AYO.

Body:

```json
{
  "full": true,
  "synced_at": "2026-12-10T08:00:00Z",
  "seen_ids": ["cust-123"],
  "customers": [
    {
      "dashboard_id": "cust-123",
      "name": "Pelanggan A",
      "phone": "0812-0000-0000",
      "email": "pelanggan-a@contoh.id",
      "ayo_customer_id": null,
      "kinds": ["coaching"],
      "created_at": "2026-12-01T10:00:00Z",
      "updated_at": "2026-12-09T15:00:00Z",
      "deleted_at": null
    }
  ]
}
```

Respons `200`:

```json
{
  "saved": true,
  "full": true,
  "upserted": 1250,
  "deleted": 3,
  "skipped": 0,
  "conflicts": [],
  "synced_at": "2026-12-10T08:00:01Z"
}
```

Aturan:

- `full=true`: setelah upsert, baris aktif yang **tidak ada** di snapshot ditandai `deleted_at` (soft delete), bukan dihapus fisik. Bila snapshot dikirim bertahap, `seen_ids` memuat **seluruh** `dashboard_id` yang pernah dikirim pada snapshot ini; bila tidak diisi, dipakai daftar `customers` pada panggilan itu.
- `full=false`: upsert sebagian, tanpa menandai yang hilang.
- Baris dengan `updated_at` lebih lama daripada salinan yang sudah ada **diabaikan** (`skipped`), agar retry lama tidak menimpa data baru.
- Duplikat `phone_norm` antar pelanggan aktif → **seluruh snapshot ditolak** `409 directory_duplicate_phone`; respons hanya memuat `dashboard_id` yang bentrok, bukan nomor HP.
- `dashboard_id` wajib unik per tenant.
- `kinds` hanya boleh berisi `coaching` dan/atau `booking`; nilai lain diabaikan. Satu orang boleh punya keduanya.
- Gate: `CRM_WRITE_ENABLED=true` + `X-API-Key`; selain itu `403 feature_disabled`.
- Body tidak di-log; respons tidak mengembalikan HP/email.
- Batas praktis snapshot: 5.000 pelanggan per panggilan. Bila lebih, dashboard mengirim bertahap dengan `full=false` pada batch lanjutan dan satu batch terakhir `full=true` + `seen_ids` lengkap.

### 6.2 Metadata sinkronisasi

`GET /crm/meta` menambah:

```json
{
  "capabilities": {
    "customer_directory": true
  },
  "directory": {
    "synced_at": "2026-12-10T08:00:01Z",
    "count": 1250,
    "deleted": 3,
    "stale": false,
    "stale_after_hours": 24
  }
}
```

Bila direktori belum pernah disinkronkan:

- CRM tetap berjalan dengan daftar turunan booking (perilaku sekarang);
- `capabilities.customer_directory=false`;
- `warnings` memuat `"Direktori pelanggan dashboard belum disinkronkan."`

### 6.3 Skema usulan

```sql
CREATE TABLE IF NOT EXISTS crm_customer_dir (
  tenant_id        INTEGER NOT NULL DEFAULT 1,
  dashboard_id     TEXT    NOT NULL,
  name             TEXT    NOT NULL DEFAULT '',
  phone            TEXT    NOT NULL DEFAULT '',
  phone_norm       TEXT    NOT NULL DEFAULT '',
  email            TEXT    NOT NULL DEFAULT '',
  ayo_customer_id  INTEGER,
  kinds            TEXT    NOT NULL DEFAULT '[]',
  registered_at    TEXT,
  updated_at       TEXT,
  deleted_at       TEXT,
  synced_at        TEXT    NOT NULL,
  PRIMARY KEY (tenant_id, dashboard_id)
);
CREATE INDEX IF NOT EXISTS idx_crm_dir_tenant_phone
  ON crm_customer_dir (tenant_id, phone_norm);
CREATE INDEX IF NOT EXISTS idx_crm_dir_tenant_name
  ON crm_customer_dir (tenant_id, name COLLATE NOCASE);
```

Tidak ada `crm_customer_profile` (tetap dibatalkan, §17 `API_CRM.md`). `crm_customer_dir` adalah salinan, bukan tempat dashboard mengedit.

### 6.4 Alternatif bila pemilik menolak salinan PII

**B (hitung di dashboard):** `ayo-sync` tidak menyimpan pelanggan dashboard sama sekali. Dashboard menggabungkan `/crm/customers` dengan DB-nya sendiri.

Konsekuensi:

- tidak ada PII tambahan di `ayo-sync`;
- tetapi ringkasan, segmen, retensi, dan daftar harus dihitung di dua tempat;
- angka bisa tidak konsisten dengan `/crm/summary`;
- logika pencocokan diduplikasi di dashboard.

**Rekomendasi tetap A (cermin)**, karena CRM harus punya satu angka yang konsisten. Alternatif B dicatat agar keputusan pemilik transparan.

---

## 7. Pemilih pelanggan (form coaching)

### 7.1 Sumber daftar

Pemilih menampilkan **gabungan**:

1. `GET /customer?q=…&type=all` — kontak yang pernah booking di venue (akun + nama reservasi manual);
2. database pelanggan dashboard — termasuk yang belum pernah booking.

Dashboard yang melakukan penggabungan di sisi UI. `ayo-sync` tidak diwajibkan menyajikan daftar gabungan khusus picker; bila direktori sudah aktif, `/customer` boleh menandai kontak yang sudah tertaut ke pelanggan dashboard, tetapi pelanggan dashboard yang belum pernah booking tetap berasal dari DB dashboard.

### 7.2 Tampilan baris

| Jenis | Label | Aksi |
|---|---|---|
| Pelanggan dashboard — coaching | **Pelanggan coaching** (terverifikasi) | pilih langsung |
| Pelanggan dashboard — booking | **Pelanggan** (terverifikasi) | pilih langsung |
| Akun AYO | **Akun AYO** (terverifikasi) | pilih; bila belum ada di DB dashboard, modal pelanggan baru terbuka dengan nama/HP terisi |
| Nama reservasi manual | **Belum terverifikasi** | pilih; dashboard membuka modal pelanggan baru dengan nama terisi |
| Tidak ditemukan | — | tombol **Tambah pelanggan baru** |

Karena pelanggan coaching dan booking memakai **satu tabel** di dashboard, satu orang hanya muncul **satu kali** di picker. Bila ia punya paket coaching dan riwayat booking, tampilkan satu baris dengan badge coaching.

Aturan:

- Pencarian minimal **3 huruf atau 4 angka** (mengikuti wireframe), walau `/customer` menerima 2 karakter.
- Bila HP tersedia, tampilkan; bila tidak, tampilkan "HP belum ada".
- Jangan pernah menampilkan nama/HP pelanggan dari tenant/environment lain.
- Jangan menampilkan `credit_balance`, `avatar`, atau data internal AYO.

### 7.3 Alur pilih

```
Ketik nama/HP
   │
   ├── ada di database dashboard ──► pilih, lanjut isi slot
   │
   ├── ada di /customer (AYO) ─────► pilih
   │        │
   │        ├── sudah tertaut ke pelanggan dashboard ──► pakai pelanggan itu
   │        └── belum tertaut ──► modal "Pelanggan Baru" (nama terisi, HP wajib)
   │                              └── simpan ke DB dashboard ──► lanjut booking
   │
   └── tidak ada ──► modal "Pelanggan Baru" ──► simpan ──► lanjut booking
```

- **Tambah pelanggan hanya di form coaching.** Halaman CRM "Data Pelanggan" tidak punya tombol tambah.
- Modal pelanggan baru: **nama wajib**, **nomor HP wajib** (mengikuti wireframe `TambahReservasi - Pelanggan Baru.html`), email opsional.
- Penyimpanan pelanggan dilakukan **setelah slot pertama berhasil dibuat**; bila semua slot gagal, pelanggan **tidak** disimpan. Data ditahan di form sampai itu, agar tidak ada pelanggan yatim.
- Bila HP sudah dipakai pelanggan lain, tampilkan pelanggan tersebut; jangan buat duplikat.
- Memilih kontak AYO yang belum tertaut **tidak** membuat pelanggan otomatis tanpa konfirmasi; staf harus menekan simpan.

### 7.4 Perubahan kecil pada `GET /customer`

Tambahkan field agar picker bisa memberi label dan mencocokkan:

```json
{
  "customer_id": 0,
  "type": "guest",
  "identity_verified": false,
  "name": "Pelanggan A",
  "phone": "0812…",
  "slot_count": 3,
  "active_slot_count": 2,
  "first_booking_date": "2026-11-10",
  "last_booking_date": "2026-12-05",
  "sources": ["reservation"]
}
```

- `identity_verified=true` bila akun AYO (`customer_id>0`), pelanggan dashboard ber-HP valid, atau kontak yang cocok lewat HP/`ayo_customer_id`; selain itu `false` dengan label "belum terverifikasi".
- `phone` hanya diisi bila `AYO_EXPOSE_CUSTOMER_CONTACT=true` dan sumbernya punya nomor.
- `type` tetap `account`/`guest`; jangan menambah tipe baru yang membingungkan.
- Picker membutuhkan `AYO_EXPOSE_CUSTOMER=true` (bawaan). Bila kontak dimatikan, picker tetap berjalan dengan nama saja dan label "belum terverifikasi"; jangan memaksa menampilkan HP.

---

## 8. Booking coaching

### 8.1 Prinsip

- Booking coaching dikirim ke AYO sebagai **reservasi manual** (`create-reservation`), bukan `order`.
- Yang dikirim: lapangan, tanggal, jam, harga, dan **nama** pemesan. Detail paket, sisa sesi, catatan coaching **tidak** dikirim.
- Satu booking = satu sesi. Untuk 5 sesi, dashboard mengirim **5 request**.
- Booking coaching terbaca di CRM sebagai kunjungan biasa; tidak ditandai.

### 8.2 Alur

```
Dashboard                          ayo-sync                         AYO
   │ pilih/buat pelanggan (DB)          │                              │
   │ isi slot, harga, paket             │                              │
   │ buat source_ref per slot           │                              │
   ├──POST /bookings───────────────────►│                              │
   │                                   │ cek gate + bentrok slot      │
   │                                   ├──create-reservation─────────►│
   │                                   │◄──── order_detail_id ────────┤
   │                                   │ simpan booking_writes        │
   │◄──── order_detail_id ─────────────┤                              │
   │ simpan ke sesi coaching lokal      │                              │
```

### 8.3 Body yang dipakai

Mengikuti kontrak yang **sudah berjalan** (`docs/API_SERVICE.md` §5.2), bukan usulan lama §20.4:

```json
{
  "field_id": 10479,
  "date": "2026-12-12",
  "start_time": "19:00",
  "end_time": "20:00",
  "total_price": 250000,
  "user": {
    "name": "Pelanggan A",
    "phone": "081200000000",
    "email": "pelanggan-a@contoh.id"
  },
  "source_ref": "COACH-2026-0007-S1",
  "order_ref": "COACH-2026-0007",
  "confirm": true
}
```

Di production, tambahkan `"confirm_production": true`.

**Rekonsiliasi kontrak:** `docs/API_CRM.md` §20.4 masih menulis `customer` dan satu `source_ref` untuk satu order. Yang **berjalan** adalah `user` (`API_SERVICE.md` §5.2) dan `source_ref` per slot. §20.4 perlu diperbarui saat kontrak `crm-9` disetujui; jangan memakai bentuk lama.

Aturan penting:

- **`source_ref` unik per slot** (`…-S1`, `…-S2`). Jangan memakai satu `source_ref` untuk beberapa slot: request kedua akan dianggap duplikat.
- **`order_ref` sama** untuk semua slot satu order; dipakai `POST /bookings/cancel-order`.
- `user.name` wajib; `user.phone`/`user.email` opsional di API, tetapi form coaching mewajibkan HP.
- `total_price` wajib. Untuk paket prabayar, isi `0` bila sesi tidak menagih lagi; CRM akan menghitung kunjungan tetapi **tidak** menghitung nilai transaksi (`price_known=false`).
- Gate: `AYO_WRITE_ENABLED=true`, `confirm=true`; di production juga `confirm_production=true`.
- `409 slot_taken` → tampilkan slot terisi; jangan paksa.
- `duplicate=true` → aman, jangan kirim ulang; gunakan hasil tersimpan.
- Semua penulisan tercatat di `booking_writes` tanpa token/signature.

### 8.4 Kegagalan sebagian

Bila 5 sesi dikirim dan sesi ke-3 gagal:

- sesi 1–2 tetap aktif di AYO;
- dashboard menampilkan **Sukses sebagian** dan daftar slot yang gagal;
- pilihan: coba ulang slot gagal (dengan `source_ref` yang sama) atau batalkan sesi yang sudah dibuat lewat `POST /bookings/cancel-order` (`order_ref`);
- jangan menandai order coaching "selesai" bila masih ada slot gagal.

### 8.5 Batal dan ubah

- **Batal:** `POST /bookings/{order_detail_id}/cancel` dengan `confirm=true` dan `source_ref` terpisah (mis. `…-CANCEL`). Bila AYO menolak, sesi coaching lokal **jangan** diubah.
- **Ubah:** `POST /bookings/{order_detail_id}/replace` (batal + buat ulang). Simpan `order_detail_id` baru; sesi lama tidak boleh dipakai lagi.
- **Batal satu order:** `POST /bookings/cancel-order` dengan `order_ref` atau daftar `order_detail_ids`; respons memuat `refund_amount` per slot sebagai acuan refund manual.
- Payment link yang sudah dibuat: bila satu slot dibatalkan, link multiple menjadi `CANCELLED`; buat link baru untuk sesi tersisa (temuan sandbox 7 Desember 2026). CRM tidak mengotomatiskan ini.

### 8.6 Data coaching di dashboard (bukan di `ayo-sync`)

Minimal:

| Tabel dashboard | Isi |
|---|---|
| `coaching_paket` | nama paket, jumlah sesi, harga, masa berlaku |
| `coaching_sesi` | pelanggan, paket, sisa sesi, status |
| `coaching_order` | order, pelanggan, total, status |
| `coaching_order_slot` | `order_detail_id`, tanggal, jam, lapangan, `source_ref`, status |

`ayo-sync` hanya menyimpan `source_ref`, `order_ref`, dan `order_detail_id` di `booking_writes`; tidak menyimpan paket/sisa sesi.

### 8.7 Dashboard internal menggantikan AYO AVM, bukan AYO App

Klarifikasi pemilik 10 Desember 2026:

- **AYO App tetap dipakai pelanggan** untuk order.
- Yang digantikan adalah **AYO AVM**, yaitu dashboard venue-owner yang selama ini dipakai staf/owner untuk melihat kalender, membuat reservasi manual, mengelola lapangan, jadwal, dan payment link.
- Dashboard internal menjadi tempat kerja staf. Layanan `ayo-sync` menjadi jembatan ke API AYO.

Istilah:

| Istilah | Arti | Status |
|---|---|---|
| **AYO App** | aplikasi pelanggan untuk order | tetap |
| **AYO AVM** | dashboard/antarmuka venue owner untuk staf | digantikan dashboard internal |
| **AYO Open API** | API resmi booking (`list-bookings`, `create-reservation`, `cancel-reservation`) | tetap dipakai layanan |
| **AYO AVM API** | endpoint internal untuk lapangan/jadwal/payment link | tetap dipakai layanan di belakang dashboard |

Fungsi yang pindah:

| Fungsi staf | Sebelum | Sesudah |
|---|---|---|
| Lihat kalender | AYO AVM | dashboard internal (`/schedule`) |
| Reservasi manual/coaching | AYO AVM | dashboard internal → `POST /bookings` → Open API |
| Kelola lapangan | AYO AVM | dashboard internal → layanan → `venue-owner/venue-field` |
| Jadwal operasional | AYO AVM | dashboard internal → layanan → `operation-times` |
| Payment link | AYO AVM | dashboard internal → layanan → payment API |
| Data pelanggan | AYO AVM / tabel dashboard | **hanya** tabel pelanggan dashboard |
| Order pelanggan | AYO App | **tetap** AYO App |
| CRM | — | dashboard internal via `/crm/*` |

Yang **tidak** berubah:

- AYO App tetap menerima order pelanggan.
- Setiap reservasi manual/coaching dari dashboard tetap **ditulis ke AYO** lewat Open API `create-reservation`, supaya slot terlihat terisi di AYO App.
- Layanan tetap memakai endpoint AVM di belakang layar untuk lapangan/jadwal/payment link; staf tidak membuka AYO AVM lagi.
- Data pelanggan tidak dikirim ke AYO sebagai master; hanya nama/HP/email sebagai kontak reservasi.

Kalau suatu saat AYO App dihentikan untuk venue ini, penulisan slot ke AYO baru bisa dihentikan. Sampai saat itu, "dashboard internal" berarti **UI-nya** yang pindah, bukan koneksi AYO-nya.

---

## 9. Tampilan CRM yang berubah

### 9.1 Ringkasan Pelanggan

- **Total pelanggan** = pelanggan dashboard aktif + kontak AYO yang belum tertaut.
- Tambah kartu/angka **"Terdaftar, belum bermain"**.
- **Pelanggan aktif** tetap dihitung dari kunjungan, bukan dari jumlah terdaftar.
- **Belum tertaut** ditampilkan sebagai peringatan data, bukan sebagai pelanggan baru.
- Bila direktori stale > 24 jam, tampilkan banner "Data pelanggan dashboard belum disegarkan".

### 9.2 Data Pelanggan

- Satu daftar gabungan; kolom: nama, HP (bila diizinkan), asal (`Dashboard`/`AYO`/`Keduanya`), kategori (`Coaching`/`Booking`/keduanya), status tautan, kunjungan, jam bermain, transaksi, terakhir bermain, status.
- Filter baru: `origin` (`dashboard`, `ayo`, `dashboard+ayo`), `kind` (`coaching`, `booking`), dan `link_status` (`linked`, `unlinked`).
- **Tidak ada tombol tambah pelanggan.**
- Klik baris → profil. Baris "belum tertaut" membuka profil aktivitas AYO; tidak menawarkan pembuatan pelanggan.
- Export mengikuti filter yang sama; jangan mengekspor HP bila kontak dimatikan.

### 9.3 Profil Pelanggan

- Untuk `d:`: tampilkan data dashboard (nama, HP, email, terdaftar sejak) + aktivitas AYO yang sudah dicocokkan.
- Untuk `c:`/`g:` yang tertaut: arahkan ke profil `d:` kanonis.
- Untuk `c:`/`g:` belum tertaut: tampilkan aktivitas + label "Belum tertaut ke pelanggan dashboard".
- Blok **Coaching** tetap tidak tersedia di `ayo-sync`; dashboard menautkan ke halaman coaching lokal memakai `dashboard_id`.
- Interaksi/kampanye tetap disimpan di `ayo-sync` dan diikat ke `customer_key` kanonis.

### 9.4 Segmen, Retensi, Follow-up

- Segmen berbasis aktivitas tidak berubah.
- Pelanggan `registered` (belum bermain) tidak masuk segmen aktivitas; dapat difilter terpisah.
- `follow_up` untuk `registered` opsional, prioritas rendah, alasan `registered_never_visited`.
- Pelanggan "belum tertaut" tetap dihitung dalam aktivitas dan segmen, dengan label belum terverifikasi.

---

## 10. Perubahan teknis di `ayo-sync`

### 10.1 Skema

| Perubahan | Alasan |
|---|---|
| Tabel `crm_customer_dir` | salinan direktori dashboard |
| Kolom `bookings.booker_phone`, `bookings.booker_email` (nullable) | kontak dari Open API untuk pencocokan/`wa_link` |
| Kolom `booking_writes.dashboard_id` (nullable) | tautan **pasti** booking yang dibuat dashboard → pelanggan dashboard, tanpa mengandalkan nama/HP |
| Index `phone_norm`, `name` | pencocokan cepat |
| Tidak ada perubahan pada `bookings` lama | migrasi idempoten, data lama tetap |

### 10.2 Modul

| Modul | Perubahan |
|---|---|
| `app/crm_metrics.py` | muat direktori, cocokkan, kanonik `d:`, `origin`, `link_status`, `kinds`, status `registered` |
| `app/crm.py` | endpoint `POST /crm/directory/sync`, filter `origin`/`link_status`, resolusi kunci lama |
| `app/crm_store.py` | upsert/soft-delete direktori, validasi duplikat HP |
| `app/sync.py` | sumber `openapi` untuk `list-bookings`, mapping kontak/status |
| `app/ayo_openapi.py` | sudah punya `list_bookings`; tambah pemakaian di sync |
| `app/config.py` | izinkan `AYO_CALENDAR_SOURCE=openapi` setelah implementasi; gate direktori |
| `app/db.py` | migrasi kolom + tabel baru |

### 10.3 Konfigurasi usulan

| Variabel | Bawaan | Arti |
|---|---|---|
| `CRM_WRITE_ENABLED` | `false` | **satu-satunya gate** untuk tulis lokal CRM, termasuk direktori |
| `CRM_DIRECTORY_STALE_HOURS` | `24` | ambang peringatan stale |
| `AYO_CALENDAR_SOURCE` | `internal` | `openapi` setelah teruji |
| `AYO_EXPOSE_CUSTOMER_CONTACT` | `false` | tetap gerbang tampilan kontak |

Rekomendasi: **jangan** membuat gate baru `CRM_DIRECTORY_ENABLED`. Direktori adalah tulis lokal CRM; cukup `CRM_WRITE_ENABLED` + `X-API-Key`. Gate baru hanya jika pemilik ingin memisahkan izin.

### 10.4 Perubahan kontrak `API_CRM.md` (setelah disetujui)

- Versi definisi naik ke `crm-9`.
- §2 status: tambah direktori.
- §3.7: tambah `d:` dan aturan pencocokan.
- §5.2: tambah status `registered`.
- §7.3/§7.4: tambah `origin`, `kinds`, `link_status`, `dashboard_id`, `matched_by`, `matched_keys`.
- §7.1: tambah `directory`.
- §19/§20/§21: perbarui dengan keputusan final.
- Endpoint baru `POST /crm/directory/sync`.

---

## 11. Rencana bertahap

| Fase | Isi | Prasyarat | Uji | Status |
|---|---|---|---|---|
| **0** | Setujui rancangan; jawab §13; perbarui `API_CRM.md` | pemilik | — | **Belum** |
| **1** | Tabel direktori + `POST /crm/directory/sync` + merge `d:` + status `registered` | fase 0 | mock: sync, soft delete, duplikat HP, PII tidak bocor | **Belum** |
| **2** | Simpan `booker_phone`/`booker_email`; implementasi `AYO_CALENDAR_SOURCE=openapi` | fase 0 | mock `list-bookings`, status batal, respons rusak tidak menghapus | **Belum** |
| **2B** | Backfill riwayat AYO sejak 16 Agu 2006 (bertahap, resumable) + antrean pencocokan + review dashboard | fase 1–2 | mock: backfill per bulan, kandidat, konflik, PII tidak bocor | **Belum** |
| **3** | Picker + modal pelanggan baru + booking coaching per slot | fase 1–2B | mock: pilih, tambah, `source_ref` per slot, gagal sebagian | **Belum** |
| **4** | Filter `origin`/`link_status`, kartu "terdaftar belum bermain", banner stale | fase 1 | kontrak + UI | **Belum** |
| **5** | Uji sandbox AYO: baca `list-bookings`, satu create/cancel dummy | fase 2 | sandbox terbatas, laporkan | **Belum** |
| **6** | Production: baca Open API + direktori + coaching | fase 5 + persetujuan | monitoring, backup | **Belum** |

Urutan aman: **fase 1 dan 2 boleh paralel** (direktori tidak bergantung Open API), tetapi fase 3 menunggu keduanya.

### 11.1 Uji wajib

1. **Direktori**
   - snapshot penuh meng-upsert dan menandai yang hilang `deleted_at`;
   - snapshot kedua tidak menghapus data yang masih ada;
   - duplikat `phone_norm` ditolak seluruhnya;
   - `full=false` tidak menandai hapus;
   - body dengan nama/HP tidak muncul di log.

2. **Identitas**
   - cocok via `ayo_customer_id`;
   - cocok via HP (`0812…` = `62812…`);
   - nama unik cocok; nama ganda **tidak** cocok;
   - booking tanpa HP + nama ganda → `unlinked`;
   - tidak ada pelanggan baru otomatis dari booking;
   - `d:` dan kunci lama menunjuk profil yang sama;
   - satu orang dengan `kinds: ["coaching","booking"]` tetap satu baris;
   - alias tamu tidak merusak pencocokan direktori.

3. **Open API baca**
   - mapping `order_detail_id`, `booking_source`, `status`, `booker_*`;
   - `CANCELLED` tidak dihitung sebagai kunjungan;
   - `PENDING`/`SUCCESS`/`FINISHED` sesuai aturan yang disetujui;
   - respons tidak valid **tidak** menandai booking hilang;
   - token/signature tidak bocor ke log.

4. **Booking coaching**
   - `source_ref` per slot; request ulang `duplicate=true`;
   - `order_ref` mengelompokkan;
   - `409 slot_taken` tidak memanggil AYO;
   - gate `AYO_WRITE_ENABLED`/`confirm`/`confirm_production`;
   - cancel/replace hanya untuk `reservation`;
   - gagal sebagian dilaporkan, bukan disembunyikan.

5. **Kontrak & UI**
   - semua JSON di `API_CRM.md` tetap valid;
   - `crm-9` konsisten dengan implementasi;
   - dashboard menampilkan label "belum terverifikasi"/"belum tertaut" dengan benar.

### 11.2 Yang harus tetap lulus

- Semua test lama (`pytest`) tidak rusak.
- Test kebocoran token/signature tetap lulus.
- Perhitungan ketersediaan dan diff booking tidak berubah.

---

## 12. Risiko dan pagar

| Risiko | Dampak | Pagar |
|---|---|---|
| Salinan PII di `ayo-sync` | privasi | izin DB ketat, backup terbatas, tanpa log body, kontak disembunyikan by default |
| Direktori stale | daftar CRM tidak akurat | `synced_at`, banner stale, fallback ke daftar booking |
| HP duplikat | salah gabung | tolak snapshot, dashboard merapikan |
| Nama kembar | salah gabung | hanya cocok bila unik; label belum terverifikasi; alias manual |
| Open API berubah | sync rusak | validasi respons, jangan hapus data bila respons tidak valid, mock + sandbox |
| Paginasi `list-bookings` belum terdokumentasi | data terpotong | uji sandbox dulu; bila terpotong, pecah per rentang tanggal, jangan menandai data hilang |
| Backfill 20 tahun | respons besar, RAM/disk penuh, AYO lambat | per bulan/minggu, berurutan, checkpoint, di luar jam sibuk, probe dulu |
| `booking_source` bisa `orders`/`order` | salah klasifikasi | normalisasi `orders` → `order` saat mapping |
| Reservasi manual tanpa HP | pencocokan lemah | fallback nama unik; label "belum terverifikasi"; order aplikasi diharapkan lengkap |
| Booking coaching gagal sebagian | slot menggantung | laporkan, retry/cancel-order, jangan tandai selesai |
| Payment link kedaluwarsa | reservasi tetap aktif | jangan auto-cancel; keputusan OD-13 |
| Batas RAM 1 GB | sync besar | snapshot 5.000 baris, proses satu per satu, tanpa paralelisme AYO |
| Tulis tak sengaja | data AYO rusak | gate ganda, `confirm`, `confirm_production`, audit `booking_writes` |

---

## 13. Keputusan yang dibutuhkan

1. **Nomor HP pelanggan baru: wajib atau opsional?**
   - **Dijawab pemilik 10 Desember 2026: wajib.**
   - Pelanggan lama tanpa HP tetap boleh ada; pencocokan jatuh ke nama dan diberi label belum terverifikasi.

2. **Kategori pelanggan coaching vs booking.**
   - Pemilik menjelaskan dashboard memakai **satu tabel** untuk pelanggan coaching dan pelanggan booking.
   - Rancangan: picker dan daftar CRM menampilkan **satu baris per orang**, dengan badge `Coaching`/`Booking`/keduanya. Tidak ada duplikasi.
   - Pertanyaan tersisa: apakah **nama reservasi manual dari AYO** (bukan pelanggan dashboard) juga ditampilkan di picker? Rekomendasi: **ya**, dengan label "Belum terverifikasi", karena mayoritas pelanggan coaching berasal dari reservasi manual.

3. **Setuju salinan direktori pelanggan dashboard di `ayo-sync` (opsi A)?**
   - Dengan satu tabel pelanggan, opsi A menjadi paling sederhana: salin tabel itu sekali, sertakan `kinds`.
   - Rekomendasi: **ya**, dengan pagar privasi §4 dan §6. Persetujuan eksplisit tetap diperlukan karena nama/HP/email tersimpan di dua tempat.
   - Bila tidak: pakai opsi B (dashboard menghitung sendiri), dengan konsekuensi angka CRM terpecah.

4. **Cutover dari AYO AVM.**
   - Diusulkan: staf berhenti membuat reservasi manual di AYO AVM; dashboard menjadi satu-satunya pintu.
   - Layanan **tetap** menulis slot ke AYO lewat Open API selama aplikasi AYO masih menerima order (§8.7).
   - **Dijawab pemilik 10 Desember 2026:** AYO App tetap dipakai pelanggan; yang digantikan adalah dashboard/UI AYO AVM.

5. **Periode backfill data lama.**
   - Sejak kapan riwayat booking ditarik? Mis. 1 Januari 2025, atau sejak venue mulai.
   - Semakin lama, semakin besar jumlah request; tarik per bulan dan laporkan hasilnya.

6. **Riwayat dashboard lama.**
   - Apakah dashboard punya catatan booking lama yang **tidak pernah** masuk AYO?
   - Bila ya, perlu tabel `crm_legacy_visits` dan aturan anti-dobel; jangan langsung dijumlahkan.

---

## 14. Lampiran: pemetaan menu dashboard → endpoint

| Menu | Endpoint | Perubahan |
|---|---|---|
| Ringkasan | `GET /crm/summary` | tambah `registered`, `unlinked`, `directory` |
| Data Pelanggan | `GET /crm/customers` | `origin`, `kind`, `link_status`, `dashboard_id`, filter baru |
| Profil | `GET /crm/customers/{key}` | `d:` kanonis, data direktori, tautan coaching |
| Riwayat booking | `GET /crm/customers/{key}/bookings` | tetap; kunci `d:` diresolusi |
| Kebiasaan | `GET /crm/habits` | tetap |
| Retensi | `GET /crm/retention` | tetap; pelanggan `registered` dikecualikan |
| Segmen | `GET /crm/segments` | tetap; tambah filter `registered` bila perlu |
| Follow-up | `GET /crm/follow-ups` | tambah alasan `registered_never_visited` (opsional) |
| Interaksi | `GET/POST /crm/customers/{key}/interactions` | kunci `d:` |
| Kampanye | `GET/POST /crm/campaigns` | target memakai kunci `d:` |
| Picker coaching | `GET /customer` | `identity_verified`, `phone` |
| Booking coaching | `POST /bookings` | `source_ref` per slot, `order_ref` |
| Batal/ubah | `POST /bookings/{id}/cancel`, `/replace`, `/cancel-order` | tetap |
| Direktori | `POST /crm/directory/sync` | **baru** |

---

## 15. Catatan kejujuran status

- **Sudah ada dan teruji mock (tercatat di riwayat proyek):** CRM P1/P2, `POST /bookings`, cancel/replace, payment link. Pada sesi ini test **belum dijalankan ulang**.
- **Sudah ada di kode, belum diuji ulang pada sesi ini:** seluruh endpoint `/crm/*` dan `/customer`; status diambil dari kontrak dan kode, bukan dari eksekusi test baru.
- **Belum ada:** direktori pelanggan, pencocokan HP, pembacaan Open API (`AYO_CALENDAR_SOURCE=openapi`), UI picker/coaching di dashboard, backfill riwayat AYO, antrean pencocokan, migrasi data lama (§16).
- **Keterangan pemilik (10 Des 2026):** order aplikasi AYO selalu membawa HP/email; data itu **tersedia**, tetapi **belum ditarik** oleh layanan ini.
- **Belum teruji terhadap AYO asli:** pembacaan `list-bookings` produksi lewat layanan ini; hanya klien dan uji sandbox terbatas yang tercatat.
- **Production:** belum; menunggu implementasi, uji sandbox, dan persetujuan pemilik.

---

## 16. Migrasi data lama dan cutover dari AYO AVM

### 16.1 Masalahnya

Ada beberapa kumpulan data yang tumpang tindih:

| Kumpulan | Isi | Kondisi |
|---|---|---|
| Tabel pelanggan dashboard | pelanggan coaching + booking | master, sudah ada |
| `bookings` di `ayo-sync` | booking AYO yang tersinkron | hanya jendela rolling 30 hari ke depan; riwayat lama mungkin tidak lengkap |
| `customers` di `ayo-sync` | profil akun AYO | hanya terisi bila `AYO_CUSTOMER_ENABLED=true`; sekarang mati |
| `crm_customer_alias` | hasil merge/pisah tamu P2 | lokal, belum mengenal `d:` |

Data lama **tidak perlu disalin ulang ke AYO**. Yang perlu dilakukan: tarik riwayat booking AYO, cocokkan dengan tabel pelanggan dashboard, lalu simpan **tautan identitas**. Setelah itu satu orang hanya muncul sekali.

### 16.2 Prinsip migrasi

1. **Tautkan, jangan timpa.** Data AYO tetap apa adanya; dashboard tetap master.
2. **Jangan buat pelanggan otomatis.** Kandidat boleh dibuat otomatis; baris pelanggan baru di dashboard hanya setelah staf menyetujui.
3. **Jangan hapus.** Tidak ada `DELETE` massal; gunakan status/alias.
4. **Bisa diulang.** Migrasi idempoten; menjalankan ulang tidak menggandakan data.
5. **PII tidak di log.** Laporan migrasi hanya berisi angka dan kunci, bukan nama/HP/email.
6. **Yang ambigu dibiarkan belum tertaut.** Jangan menebak.

### 16.3 Urutan migrasi

| Langkah | Aksi | Hasil |
|---|---|---|
| 0 | Backup DB dashboard + `ayo-sync`, catat tanggal cutover | titik pulih |
| 1 | Dashboard mengirim snapshot tabel pelanggan lewat `POST /crm/directory/sync` | salinan baca-saja di `crm_customer_dir` |
| 2 | `ayo-sync` menarik riwayat booking AYO per bulan lewat `GET /list-bookings` | riwayat kunjungan lengkap di `bookings` |
| 3 | Cocokkan otomatis hanya dengan kunci kuat: HP ternormalisasi, `ayo_customer_id` | tautan otomatis; konflik dicatat |
| 4 | Buat antrean review untuk nama sama/ambigu/tanpa HP | dashboard menampilkan kandidat + alasan |
| 5 | Staf memilih: tautkan, buat pelanggan baru, atau biarkan belum tertaut | tabel pelanggan dashboard diperbarui |
| 6 | Dashboard mengirim snapshot ulang; `ayo-sync` menulis alias `c:`/`g:` → `d:` | kunci lama membuka profil kanonis |
| 7 | Verifikasi angka + sampel + tidak ada HP ganda | laporan migrasi |
| 8 | Cutover: staf berhenti menulis reservasi manual di AYO AVM | dashboard satu-satunya pintu |

### 16.4 Aturan pencocokan data lama

| Kondisi data lama | Tindakan | Otomatis? |
|---|---|---|
| HP sama dengan satu pelanggan dashboard | tautkan | ya |
| HP sama dengan lebih dari satu pelanggan dashboard | **konflik**; staf merapikan | tidak |
| `ayo_customer_id` sama | tautkan | ya |
| Nama sama dengan **satu** pelanggan dashboard, tanpa HP | kandidat; staf konfirmasi | tidak |
| Nama sama dengan beberapa pelanggan dashboard | review; jangan pilih otomatis | tidak |
| Booking order ber-HP tetapi tidak ada di dashboard | kandidat pelanggan baru | tidak |
| Reservasi manual hanya nama, tidak ada di dashboard | kandidat pelanggan baru / belum tertaut | tidak |
| Satu booking cocok ke lebih dari satu pelanggan | konflik | tidak |

Catatan:

- **HP adalah kunci utama.** Order aplikasi AYO selalu membawa HP (keterangan pemilik 10 Desember 2026).
- **Nama hanya kandidat.** Dua orang bisa bernama sama; satu orang bisa menulis nama berbeda.
- **Jangan memakai nama untuk auto-merge.** Auto-merge hanya untuk HP/`ayo_customer_id`.
- **Booking yang dibuat lewat dashboard tidak perlu dicocokkan dengan nama/HP.** `order_detail_id` + `dashboard_id` di `booking_writes` adalah tautan pasti. Pencocokan HP/nama hanya untuk booking lama atau booking yang dibuat langsung di AYO.
- **Booking yang sudah dibatalkan** tetap diimpor sebagai riwayat, tetapi tidak dihitung sebagai kunjungan.

### 16.5 Contoh

1. Order lama "Budi" dengan HP `0812…`; dashboard punya Budi dengan HP `62812…` → **tautkan otomatis**.
2. Reservasi manual "Budi" tanpa HP; dashboard hanya punya satu Budi → **kandidat**, staf konfirmasi.
3. Reservasi manual "Budi" tanpa HP; dashboard punya dua Budi → **review**, jangan menebak.
4. Order lama "Budi" dengan HP, tetapi HP itu milik pelanggan dashboard lain → **konflik**, staf periksa.
5. Nama manual "Budi" ternyata orang berbeda → **buat pelanggan baru** dengan HP, atau biarkan belum tertaut.
6. Booking lebih tua dari data yang tersedia di AYO → **tidak bisa diimpor**; catat sebagai keterbatasan, jangan dikarang.

### 16.6 Backfill booking AYO

- **Periode:** 16 Agustus 2006 (venue dibuka) sampai hari ini. Pemilik memastikan **tidak ada data booking lama di luar AYO** (10 Desember 2026).
- **Bertahap:** probe bulan paling awal lebih dulu. Bila kosong, cari bulan terawal yang tersedia. Setelah itu backfill **24 bulan terakhir** (paling relevan untuk CRM), lalu tahun-tahun sebelumnya di latar belakang.
- `GET /list-bookings/{venue_code}` menerima `start_date`/`end_date`; tarik **per bulan** (atau per minggu pada bulan ramai) agar respons tidak terlalu besar.
- Tidak ada paginasi yang terdokumentasi. Bila respons terpotong, pecah rentang tanggal; **jangan** menandai booking hilang.
- Simpan `order_detail_id` sebagai `booking_id`, `booking_source` (`orders` → `order`), `booker_name/phone/email`, `status`, `total_price`, `created_at`.
- Status `CANCELLED` disimpan untuk riwayat, tidak dihitung sebagai kunjungan.
- Jalankan **berurutan**, bukan paralel, untuk mematuhi batas laju AYO.
- Simpan checkpoint per bulan di `crm_import_runs`; backfill harus bisa dilanjutkan tanpa mengulang bulan yang sudah selesai.
- Backfill **tidak** memicu `booking_events` dan **tidak** mengubah `date_sync`; riwayat lama bukan sync kalender berjalan.
- Sebelum backfill produksi, lakukan **satu request uji read-only** untuk bulan paling awal dan satu bulan terakhir; laporkan hanya jumlah baris, bukan isi.
- 20 tahun data bisa menjadi ratusan ribu baris. SQLite sanggup, tetapi jalankan di luar jam sibuk dan pantau RAM/disk.
- Jangan mencetak body/respons; laporan hanya jumlah per bulan dan jumlah yang cocok.

### 16.7 Batas yang harus jujur

- Reservasi manual lama **tanpa HP** dan **nama ganda** tidak bisa dipastikan; sebagian akan tetap "belum tertaut".
- Perubahan nama/HP pelanggan di masa lalu tidak punya histori; yang tersedia hanya nilai terbaru.
- Riwayat lebih tua dari yang disediakan `list-bookings` tidak bisa dipulihkan. Karena itu probe bulan paling awal perlu dilakukan sebelum menjanjikan data sejak 2006.
- Pemilik memastikan **tidak ada booking lama di dashboard di luar AYO** (10 Desember 2026), jadi `crm_legacy_visits` **tidak diperlukan**. Bila nanti ditemukan data lain, baru dibahas terpisah.
- Tidak ada jaminan 100% cocok. Target yang realistis: **≥ 90% booking 90 hari terakhir** tertaut otomatis/konfirmasi; sisanya dilaporkan.

### 16.8 Skema pendukung

| Tabel | Isi | Catatan |
|---|---|---|
| `crm_customer_dir` | salinan direktori dashboard | sudah diusulkan §6.3 |
| `crm_import_runs` | satu baris per upaya backfill: periode, jumlah, status, error | tanpa PII |
| `crm_import_candidates` | kandidat tautan: identity key, `dashboard_id` saran, alasan, status | `pending`/`linked`/`created`/`ignored` |
| `crm_customer_alias` | `c:`/`g:` → `d:` | tabel P2 yang sudah ada |
| `crm_legacy_visits` | **tidak dipakai** | pemilik memastikan semua booking ada di AYO |

Alias `c:`/`g:` → `d:` ditulis **setelah** keputusan staf atau pencocokan kuat, bukan sebelum.

### 16.9 Kriteria cutover

Cutover hanya setelah:

1. seluruh pelanggan dashboard aktif ada di salinan (`count` cocok);
2. tidak ada HP ganda di direktori aktif;
3. ≥ 90% booking 90 hari terakhir tertaut atau selesai direview;
4. sampel 20 pelanggan cocok (nama, kunjungan, transaksi);
5. laporan migrasi disetujui pemilik;
6. staf sudah tahu: **tidak ada lagi entri manual di AYO AVM**.

Rollback: hentikan alur baru, dashboard tetap master, data AYO tidak dihapus. Tidak ada operasi destruktif yang perlu dibatalkan.

### 16.10 Yang harus diputuskan pemilik

1. ~~Apakah aplikasi AYO masih dipakai pelanggan untuk order?~~ **Dijawab 10 Desember 2026: ya, AYO App tetap dipakai.** Karena itu slot manual/coaching tetap ditulis ke AYO lewat Open API; yang digantikan hanya UI AYO AVM.
2. ~~Sejak kapan riwayat ditarik?~~ **Dijawab 10 Desember 2026: sejak venue dibuka, 16 Agustus 2006.** Backfill tetap bertahap dan mengikuti data paling awal yang benar-benar tersedia di AYO.
3. ~~Apakah dashboard punya riwayat booking lama yang tidak ada di AYO?~~ **Dijawab 10 Desember 2026: tidak.** Semua booking ada di AYO; `crm_legacy_visits` tidak diperlukan.

Yang masih perlu **persetujuan**:

4. **Izin uji baca produksi** — satu request `list-bookings` untuk bulan paling awal dan satu bulan terakhir, hanya menghitung jumlah baris. Ini untuk memastikan AYO benar-benar menyimpan data sejak 2006.
5. **Jadwal backfill** — dijalankan di luar jam sibuk, bertahap, dan bisa dilanjutkan.

---

## 17. Arah baru: CRM di dashboard, `ayo-sync` sebagai gateway AYO

> **Status: arah disetujui 10 Desember 2026; keputusan final 11 Desember 2026 ada di §18.** §4–§16 menjadi alternatif yang tidak diimplementasikan.

### 17.1 Keputusan yang diarahkan pemilik

Pemilik (10 Desember 2026): **CRM tidak perlu menjadi bagian API `ayo-sync`; CRM dihitung dan ditampilkan langsung di dashboard.** `ayo-sync` tetap menjadi satu-satunya penghubung ke AYO.

### 17.2 Pembagian peran

| Sistem | Peran |
|---|---|
| **Dashboard** | Master pelanggan, pencocokan booking, perhitungan CRM, coaching, interaksi, kampanye, seluruh UI CRM |
| **`ayo-sync`** | Sync booking AYO, ketersediaan, tulis reservasi, payment link, lapangan, jadwal, dan **riwayat booking mentah** |
| **AYO** | Sumber aktivitas booking dan tempat slot ditulis |

Kalimat kunci:

> **Dashboard menghitung CRM. `ayo-sync` mengambil dan menyajikan data AYO. AYO tetap tempat booking pelanggan.**

### 17.3 Yang berubah

- `/crm/*` **dibekukan**: tidak ada fitur CRM baru di `ayo-sync`.
- **Tidak ada** tabel cermin `crm_customer_dir` di `ayo-sync`.
- **Tidak ada** kunci `d:` atau pencocokan identitas di `ayo-sync`.
- Dashboard memakai **tabel pelanggan sendiri** + riwayat booking dari `ayo-sync`.
- Interaksi, kampanye, dan alias pelanggan pindah ke dashboard, atau dimulai baru di sana.

### 17.4 Yang tetap di `ayo-sync`

- `POST /bookings`, cancel, cancel-order, replace.
- Payment link single/multiple.
- Kelola lapangan dan jadwal operasional.
- `GET /list-bookings` untuk sync dan backfill.
- `GET /schedule`, `/schedule/availability`, `/fields`.
- API key + TLS; dashboard **tidak** menyimpan kredensial AYO.

### 17.5 Mirror booking di dashboard

Dashboard sudah memiliki **mirror data booking**. CRM dihitung dari dua bahan:

1. **tabel pelanggan dashboard** — identitas, coaching, catatan;
2. **mirror booking dashboard** — aktivitas, kunjungan, transaksi.

Jadi tidak perlu `/crm/*` dan tidak perlu mirror pelanggan di `ayo-sync`.

Yang wajib ada di mirror booking:

| Field | Dipakai untuk |
|---|---|
| `order_detail_id` / `booking_id` | kunci unik, tautan ke pesanan coaching |
| `source` (`order`/`reservation`) | membedakan order AYO App dan reservasi manual |
| `date`, `start_time`, `end_time`, `field_id`, `field_name` | kunjungan, jam bermain, kebiasaan |
| `customer_name` | pencocokan nama untuk reservasi manual |
| `booker_phone`, `booker_email` | pencocokan utama untuk order AYO App |
| `status` | `CANCELLED` tidak dihitung; `PENDING`/`SUCCESS`/`FINISHED` sesuai aturan |
| `price` | transaksi, `price_known = price > 1` |
| `created_at` | waktu booking dibuat |
| `removed_at` | booking yang hilang dari kalender, bukan dihapus |

**Kondisi 10 Desember 2026 (keterangan pemilik):** mirror dashboard baru menyimpan booking yang **dibuat lewat dashboard**. Booking dari AYO App dan reservasi manual lama belum ada di mirror. Karena itu mirror ini **belum cukup** untuk menghitung CRM secara lengkap.

Sumber pengisian:

- **Operasional:** `/schedule?from=&to=` (maksimal 62 hari) dengan `include_removed=true`, atau mekanisme sync yang sudah dipakai dashboard.
- **Backfill awal 2006–sekarang:** usulan endpoint `GET /bookings/history` yang dipaginasi, atau `/schedule` per 62 hari bila endpoint baru tidak disetujui.
- **Update:** per tanggal, idempoten; status/`removed_at` diperbarui, baris tidak dihapus.

Aturan:

- Mirror hanya **baca**; dashboard tidak boleh mengubah data AYO lewat mirror.
- Jangan pernah mengirim token/signature.
- Dashboard tidak boleh memanggil AYO langsung.
- Bila mirror belum menyimpan HP/email, field itu harus ditambahkan sebelum CRM lama bisa dicocokkan.

### 17.6 Migrasi data lama

Tidak berubah dari §16, tetapi tujuan akhirnya dashboard:

1. Backfill riwayat AYO ke `ayo-sync` (2006–sekarang, bertahap).
2. Dashboard menarik riwayat ke **mirror booking** lewat `/bookings/history` atau `/schedule` per 62 hari.
3. Dashboard mencocokkan ke tabel pelanggan sendiri lewat HP, lalu nama unik.
4. Dashboard menyimpan agregat/tautan; yang ambigu tetap “belum tertaut”.
5. Data pelanggan tetap di dashboard; AYO tidak ditulis ulang.

### 17.7 Konsekuensi

| Hal | Dampak |
|---|---|
| CRM P1/P2 di `ayo-sync` | Bila CRM pindah ke dashboard, menjadi **legacy**; dipertahankan sementara agar dashboard lama tidak rusak |
| Perhitungan CRM | Pindah ke dashboard hanya setelah mirror booking lengkap; perlu implementasi ulang/port logika |
| Data interaksi/kampanye/alias | Perlu ekspor-impor atau mulai baru |
| Beban VPS 1 GB | Berkurang bila CRM tidak dihitung di `ayo-sync` |
| Kontrak API | `API_CRM.md` menjadi referensi lama bila CRM pindah |

### 17.8 Pilihan dan rekomendasi

| Opsi | CRM dihitung | Data booking | Pelanggan | Kesiapan |
|---|---|---|---|---|
| **A. CRM di `ayo-sync`** | `ayo-sync` | lengkap + backfill | mirror direktori dashboard | CRM P1/P2 sudah ada; paling cepat |
| **B. CRM di dashboard** | dashboard | **harus seluruh AYO** | dashboard | butuh mirror penuh + port logika |
| **C. Hybrid** | `ayo-sync` | lengkap + backfill | dashboard + mirror | UI CRM di dashboard, angka dari API |

**Rekomendasi awal (tidak dipakai): A atau C dulu, bukan B.** Alasannya:

- `ayo-sync` sudah memegang seluruh booking AYO dan bisa di-backfill sejak 2006.
- CRM P1/P2 sudah ada dan teruji mock.
- Mirror dashboard sekarang **hanya** berisi booking yang dibuat dashboard; CRM di atas mirror itu akan **undercount** kunjungan dari AYO App dan reservasi manual lama.
- Opsi B baru layak setelah dashboard menyedot **seluruh** booking AYO, bukan hanya booking dashboard.

Kalau pemilik tetap memilih B, prasyaratnya:

1. dashboard menyedot seluruh booking AYO (2006–sekarang) dan update harian;
2. mirror menyimpan status/`removed_at`/harga/kontak;
3. logika CRM dipindah atau di-port;
4. data interaksi/kampanye dipindah;
5. angka CRM dibandingkan dengan `/crm/*` sampai cocok.

> **Keputusan final 11 Desember 2026:** pemilik memilih **opsi (a)** — CRM dihitung di DB dashboard dengan label cakupan jujur. Rekomendasi A/C di atas tidak dipakai. Lihat **§18**.

### 17.9 Keputusan yang dibutuhkan

**Dijawab pemilik 11 Desember 2026:** CRM dihitung di **DB dashboard** (opsi a), dengan label cakupan jujur. A ditolak; B dan C ditunda karena belum menambah angka yang benar hari ini. Rincian: **§18** dan `docs/DASHBOARD_CRM.md`.

---

## 18. Keputusan final 11 Desember 2026: CRM dari DB dashboard (opsi a)

### 18.1 Keputusan

Pemilik memilih **opsi (a): CRM dihitung dari DB dashboard, dengan label cakupan jujur.**

| Opsi | Keputusan | Alasan |
|---|---|---|
| A — CRM di `ayo-sync` | **Ditolak** | Memindahkan menu keluar dashboard; datanya belum lengkap |
| B — mirror penuh di dashboard | **Ditunda** | Terhalang HP dan riwayat AYO yang belum ada |
| C — hybrid | **Ditunda** | Tidak menambah satu angka pun yang benar hari ini |
| **(a) — CRM dari DB dashboard + label cakupan** | **Dipilih** | Bisa dirilis sekarang tanpa mengklaim data yang belum ada |

### 18.2 Prinsip

1. **Sumber tunggal:** tabel pelanggan dan mirror booking dashboard. Tidak memanggil `/crm/*`.
2. **Jujur soal cakupan:** setiap halaman dan angka menyebut sumbernya.
3. **Batas bawah:** kunjungan/pendapatan dari booking dashboard bukan total venue.
4. **Tidak menebak:** identitas yang tidak yakin berlabel “belum tertaut”.
5. **Tidak menghapus:** booking batal/hilang disimpan sebagai riwayat.
6. **`ayo-sync` tetap gateway AYO:** tidak ada fitur CRM baru di sana.

### 18.3 Cakupan hari ini

| Data | Dihitung? |
|---|---|
| Pelanggan dashboard | Ya |
| Coaching | Ya |
| Booking yang dibuat dashboard | Ya |
| Order AYO App | Belum |
| Reservasi manual lama | Belum |
| Kunjungan sebelum dashboard | Belum |

Level cakupan saat ini: **`dashboard_only`**. Jangan menyebut angka sebagai total, retensi venue, atau “seluruh pelanggan”.

### 18.4 Label wajib

- Banner: **“Cakupan: hanya booking yang dibuat lewat dashboard. Order AYO App, reservasi manual lama, dan kunjungan sebelumnya belum dihitung.”**
- Angka: **“Batas bawah dari data dashboard, bukan total venue.”**
- Profil tanpa kunjungan: **“Belum ada kunjungan di data dashboard; bukan berarti belum pernah bermain.”**
- Retensi/cohort: **“Belum dapat dihitung.”**
- Pendapatan: **“Pendapatan booking dashboard; order AYO App belum termasuk.”**

### 18.5 Yang harus dilengkapi di mirror

Minimal: `order_detail_id`/`booking_id`, `dashboard_customer_id`, `origin`, `ayo_source`, tanggal/jam, lapangan, status, harga, `created_at`, `updated_at`, `removed_at`, `customer_name`. `booker_phone`/`booker_email` dipakai hanya bila benar-benar ada; jangan diisi dari tebakan.

**Paling penting:** simpan `dashboard_customer_id` saat dashboard membuat booking. Tautan exact lebih baik daripada mencocokkan nama/HP.

### 18.6 Batas `ayo-sync`

- `/crm/*` **dibekukan**; tidak ada endpoint CRM baru.
- Tidak ada tabel cermin pelanggan, kunci `d:`, atau pencocokan identitas di `ayo-sync`.
- Booking/payment/lapangan/jadwal tetap.
- Backfill AYO ditunda sampai pemilik meminta.

### 18.7 Kontrak kerja

Rincian field, definisi angka, label UI, larangan, tahapan, dan uji terima ada di **`docs/DASHBOARD_CRM.md`**. Dokumen itu yang dipakai agen dashboard; §18 hanya catatan keputusan.
