# Prompt untuk Agen Kode Dashboard — Perbaikan Atur Sesi

Tempelkan seluruh isi dokumen ini ke agen kode Dashboard (VPS-DASH). Dokumen ini
berdiri sendiri; tidak perlu membaca repo layanan.

## Konteks

- Ada dua VPS:
  - **VPS-DASH**: aplikasi Dashboard (Next.js + backend + MariaDB `ayo`). Kamu
    bekerja di sini.
  - **VPS-API**: layanan `ayo-sync` (FastAPI). Dashboard memanggilnya lewat
    `https://api.fitcitypadel.com` dengan header `X-API-Key`.
- Mode aktif hanya ditentukan layanan: `AYO_ENV=sandbox`. Dashboard **tidak**
  punya saklar env sendiri; env hanya dari `GET /meta`.
- Jalur yang **sudah berhasil**: penjadwalan sesi baru (**Jadwalkan Sesi**)
  memakai `GET /fields`, mengirim `POST /bookings`, reservasi muncul di AVM
  sandbox (`https://avm-sandbox.ayodev.xyz/`) dengan `booking_id` yang sama.
  Nama pemesan yang dipakai = **nama peserta** (keputusan pemilik).
- Jalur yang **belum bisa dipakai**: seluruh halaman **Atur Sesi**
  (ubah/reschedule).

## Masalah yang dilaporkan pemilik (4 Des 2026)

1. Saat memindahkan jadwal, pilihan lapangan masih **A–F (master lokal**
   `coaching_lapangan`), bukan 9 lapangan sandbox dari `GET /fields`.
2. Beberapa halaman menampilkan **nama lapangan kosong**.
3. Secara keseluruhan halaman Atur Sesi belum bisa digunakan.

Penyebab yang paling mungkin: dropdown dan view/query masih memakai
`coaching_lapangan`/`coaching_lapangan_ayo` lewat `lapangan_id`. Sesi baru
menyimpan `ayo_field_id` dan `lapangan_id` = 0/NULL, sehingga join menghasilkan
NULL (nama kosong), sedangkan `coaching_lapangan` hanya berisi A–F dan
`coaching_lapangan_ayo` kosong.

## Aturan yang tidak boleh dilanggar

- **Satu sumber lapangan**: `GET /fields` dari layanan, untuk semua halaman
  coaching (daftar, filter, form, cek bentrok, detail, export). Tidak ada
  fallback ke `coaching_lapangan`, `T.courts`, A–F, atau nama hardcoded.
- Nilai yang disimpan/dikirim adalah `field_id` **angka**. Jangan mengirim nama
  lapangan atau `ayo_field_id` sebagai pengganti `field_id`.
- Cocokkan `env` dari `GET /meta` dengan `X-AYO-Env`/body `GET /fields`. Bila
  berbeda: tampilkan error, jangan simpan.
- Bila `/fields` gagal (503/timeout): tampilkan error, tutup tombol simpan dan
  reschedule, jangan menebak `field_id`.
- Jangan menambah saklar `AYO_ENV` di Dashboard.
- Jangan menaruh token, `X-API-Key`, `signature`, atau nama/telepon/email
  pelanggan di log, test, atau pesan error.
- Menu **Dashboard** dan **Analisis** adalah crawler data publik AYO. Jangan
  diubah, jangan ditambah filter env.

## Yang harus diperbaiki

### 1. Satu fungsi pengambil lapangan

- Buat/pertahankan satu fungsi, mis. `ambilFields()`, yang memanggil
  `GET /fields` lewat backend Dashboard.
- Pakai fungsi itu di **Jadwalkan Sesi** dan **Atur Sesi**, plus filter dan
  halaman lain yang menyebut lapangan.
- Simpan mirror per env (mis. `ayo_fields`) bila perlu, tetapi sumber
  kebenarannya tetap `GET /fields`.

### 2. Nama lapangan tidak boleh kosong

- Resolusi nama memakai mirror lapangan env aktif (`ayo_fields` atau
  `coaching_lapangan_ayo`), **bukan** `coaching_lapangan`.
- Tampilkan:
  `COALESCE(NULLIF(nama, ''), CONCAT('Lapangan #', ayo_field_id))`.
- `mapping_missing` hanya untuk sesi yang **tidak punya** `ayo_field_id`.
  Nama yang belum tersinkron bukan `mapping_missing`.
- Perbarui definisi `v_coaching_live` dan `v_coaching_sheet`: sertakan `env`,
  pakai mirror env aktif, dan jangan bergantung pada `coaching_lapangan`.

### 3. Sesi lama tanpa `ayo_field_id`

- Tandai `mapping_missing`, tampilkan di UI, blokir reschedule untuk sesi itu.
- Sesi tetap tersimpan; jangan dihapus dan jangan memakai `lapangan_id` lokal
  sebagai pengganti diam-diam.

### 4. Reschedule memakai endpoint `replace`

Jangan melakukan cancel lalu create terpisah dari Dashboard. Gunakan:

```
POST /bookings/{order_detail_id}/replace
```

Ketentuan:

- `order_detail_id` diambil dari baris **slot** (`coaching_sesi_slot`), bukan
  dari sesi. Satu sesi bisa punya beberapa slot.
- Body sama dengan `POST /bookings`:

```json
{
  "field_id": 1686,
  "date": "2026-12-05",
  "start_time": "10:00",
  "end_time": "11:00",
  "total_price": 150000,
  "user": { "name": "Nama Peserta" },
  "source_ref": "coaching:8:16:1:2026120510001686:r2",
  "confirm": true
}
```

- `start_time`/`end_time` wajib `HH:MM` 24 jam. Jangan memakai format locale
  (`11.00`) atau `toLocaleTimeString()`.
- `total_price` bilangan bulat; bulatkan nilai `DECIMAL` MariaDB.
- `source_ref` untuk hasil replace harus **baru dan unik** (mis. akhiran `:r2`)
  agar baris audit create lama tidak tertimpa.
- Layanan memvalidasi dan mengecek bentrok **sebelum** membatalkan booking
  lama. Bila pembatalan ditolak AYO, booking baru tidak dibuat dan slot lama
  tetap ada. Jangan menandai sesi pindah sebelum `cancelled` dan `created` ada.
- Respons sukses:

```json
{ "saved": true, "action": "replaced",
  "cancelled": { "order_detail_id": 123, "booking_id": "..." },
  "created": { "order_detail_id": 124, "booking_id": "..." },
  "duplicate": false, "refreshed": true }
```

- `409 slot_taken`: slot lama **tidak** dibatalkan. Tampilkan pesan, sesi tetap.
- `422`: tampilkan `error.code` dan `error.message` dari layanan.

### 5. Penyimpanan per slot

`coaching_sesi_slot` harus menyimpan per slot:

- `ayo_field_id` (angka, milik env aktif);
- `order_detail_id` dan `booking_id` hasil AYO;
- `source_ref` unik;
- `UNIQUE (sesi_id, slot_index)` dan `UNIQUE (env, source_ref)`;
- `env` pada semua query, filter, dan view.

`coaching_sesi` hanya ringkasan; jangan dijadikan satu-satunya tempat
`order_detail_id`.

### 6. Pemetaan kode error

Simpan `error.code` dari layanan ke kolom `kode` (mis. `invalid_parameter`,
`ayo_rejected`, `slot_taken`, `write_disabled`), bukan kode generik
`ayo_error`. Simpan `error.message` ke kolom `pesan`.

## Test yang wajib ditambahkan

1. **Atur Sesi memakai `/fields`.** Mock berisi 9 lapangan sandbox → dropdown
   menampilkan 9 lapangan itu, bukan A–F.
2. **Tidak ada fallback.** `/fields` 503/timeout → simpan dan reschedule
   tertutup, error tampil, tidak ada request tulis.
3. **Sesi lama tanpa `ayo_field_id`** → `mapping_missing`, reschedule diblokir,
   tidak ada request ke AYO.
4. **Reschedule per slot.** Dua slot dalam satu sesi; reschedule slot 2 hanya
   memanggil `replace` untuk `order_detail_id` slot 2 dan hanya baris slot 2
   yang berubah.
5. **Gagal replace tidak menghapus slot lama.** Mock `409 slot_taken` → sesi
   dan slot lama tidak berubah.
6. **Nama tidak kosong.** Baris dengan `ayo_field_id` valid tanpa nama di mirror
   menampilkan `Lapangan #<id>`.
7. **Semua halaman coaching** (daftar, filter, detail/sheet, export) memakai
   mirror env aktif.
8. **Tidak ada query aktif** ke `coaching_lapangan`
   (`grep -rn "coaching_lapangan" backend/ dashboard/`).

## Bukti yang harus dikirim balik

1. Output mentah `pytest` dan `npm test` (nama test baru terlihat).
2. Screenshot **Atur Sesi**: 9 lapangan sandbox, bukan A–F.
3. Screenshot daftar/agenda coaching: nama lapangan terisi untuk sesi dengan
   `ayo_field_id`.
4. Body request dan respons `POST /bookings/{order_detail_id}/replace`
   (token dan data pelanggan disensor).
5. `SHOW CREATE TABLE ayo.coaching_sesi_slot` + 3 baris terakhir.
6. `SHOW CREATE VIEW ayo.v_coaching_live;` dan `v_coaching_sheet`.

## Batasan pengujian

- Semua uji di `AYO_ENV=sandbox`. Jangan menulis ke production.
- Jangan mengubah kontrak layanan. Perbaikan ini hanya di Dashboard.
- Jangan mengubah menu Dashboard/Analisis.
