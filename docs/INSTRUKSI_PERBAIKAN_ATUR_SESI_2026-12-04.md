# Instruksi Perbaikan Dashboard — Atur Sesi (4 Des 2026)

Dokumen ini adalah **instruksi lengkap** untuk pemilik dan bahan verifikasi.
Prompt siap tempel untuk agen kode Dashboard ada di
`docs/PROMPT_AGEN_DASHBOARD_2026-12-04_ATUR_SESI.md`.

Dokumen ini **terpisah** dari `PROMPT_PERBAIKAN_DASHBOARD.md` dan
`INSTRUKSI_AGEN_DASHBOARD.md` yang dibekukan. Jangan menggabungkan isinya ke
dokumen lama.

## Masalah

Penjadwalan sesi baru (**Jadwalkan Sesi**) sudah memakai `GET /fields` dari
layanan dan berhasil membuat reservasi di AYO sandbox. Tetapi **seluruh halaman
Atur Sesi** (ubah/reschedule, daftar sesi, filter, dan tampilan terkait) masih
memakai **lapangan lama A–F dari master lokal** (`coaching_lapangan`), bukan
data lapangan sandbox dari `GET /fields`.

Gejala yang dilaporkan pemilik (4 Des 2026):

- Saat memindahkan jadwal, pilihan lapangan masih A–F (master lokal).
- Beberapa halaman menampilkan **nama lapangan kosong**.
- Secara keseluruhan halaman Atur Sesi belum bisa dipakai.

Akibatnya reschedule tidak bisa dipakai: `field_id` yang dipilih bukan milik env
aktif, sehingga layanan akan menolak `404 not_found` (atau Dashboard memblokir
sendiri).

## Cakupan halaman yang wajib diperiksa

Jangan hanya memperbaiki modal reschedule. Semua tempat berikut harus memakai
sumber lapangan yang sama (`GET /fields` env aktif):

- daftar/agenda sesi coaching (termasuk kolom nama lapangan);
- filter lapangan dan dropdown di semua modal;
- form ubah/reschedule;
- pengecekan bentrok sebelum menyimpan;
- halaman detail/sheet sesi;
- export dan laporan coaching yang memuat nama lapangan.

### Nama lapangan kosong

- Sumber nama lapangan adalah mirror lapangan env aktif (mis. `ayo_fields` atau
  `coaching_lapangan_ayo`) yang diisi dari `GET /fields`. Jangan hanya
  `LEFT JOIN coaching_lapangan`.
- Tampilkan `COALESCE(NULLIF(nama, ''), CONCAT('Lapangan #', ayo_field_id))`,
  supaya baris dengan `ayo_field_id` valid tidak pernah tampil kosong.
- `mapping_missing` hanya untuk sesi yang **tidak punya** `ayo_field_id`, bukan
  untuk nama yang belum tersinkron.
- View `v_coaching_live`/`v_coaching_sheet` harus menyertakan `env` dan memakai
  mirror env aktif; perbarui definisi view bila masih mengandalkan
  `coaching_lapangan`.

## Yang harus diperbaiki

### 1. Satu sumber daftar lapangan untuk semua halaman coaching

- **Jadwalkan Sesi** dan **Atur Sesi** wajib memakai fungsi yang **sama**
  (mis. `ambilFields()`), yaitu `GET /fields` lewat backend Dashboard dengan
  `X-API-Key`.
- Jangan ada fallback ke `coaching_lapangan`, `T.courts`, daftar A–F, atau nama
  lapangan yang di-hardcode.
- Cocokkan `env` dari `GET /meta` dengan header `X-AYO-Env`/body `GET /fields`.
  Bila berbeda, tampilkan error dan jangan izinkan simpan.
- Nilai yang disimpan dan dikirim ke layanan adalah `field_id` angka
  (`ayo_field_id`), bukan nama lapangan.

### 2. Perilaku saat `/fields` gagal

- Tampilkan error yang jelas.
- Tutup tombol simpan/reschedule.
- Jangan menebak `field_id` dan jangan memakai daftar lokal.

### 3. Sesi lama tanpa `ayo_field_id`

- Jika `ayo_field_id` kosong **atau** tidak ada di `/fields` env aktif, tandai
  `mapping_missing`.
- Tampilkan status itu di UI dan blokir reschedule untuk sesi tersebut.
- Jangan memakai `lapangan_id` lokal sebagai pengganti diam-diam.
- Sesi tetap tersimpan; jangan dihapus.

### 4. Alur reschedule yang benar

Reschedule **bukan** cancel lalu create terpisah dari Dashboard. Gunakan satu
endpoint layanan:

```
POST /bookings/{order_detail_id}/replace
```

- `order_detail_id` diambil dari baris **slot** (`coaching_sesi_slot`), bukan
  dari sesi, karena satu sesi bisa punya beberapa slot.
- Body sama dengan `POST /bookings`: `field_id`, `date`, `start_time`,
  `end_time`, `total_price`, `user.name`, `source_ref`, `confirm: true`.
- Layanan memvalidasi dan mengecek bentrok **sebelum** membatalkan booking lama.
  Bila pembatalan ditolak AYO, booking baru **tidak** dibuat dan slot lama tetap
  ada. Dashboard harus menampilkan kegagalan itu, bukan menganggap sesi pindah.
- Respons memuat `cancelled` dan `created`. Perbarui `coaching_sesi_slot`
  (dan `coaching_sesi` untuk ringkasan) hanya setelah keduanya ada.
- Gunakan `source_ref` baru yang unik untuk hasil replace (mis.
  `coaching:<order>:<sesi>:<slot>:<id>:r2`) agar baris audit create lama tidak
  tertimpa. Jangan mengulang `source_ref` yang sama.
- Bila respons `409 slot_taken`, slot lama **tidak** dibatalkan; tampilkan pesan
  dan biarkan sesi seperti semula.

### 5. Yang tidak boleh diubah

- Kontrak layanan (nama field, kode error, `field_id` angka).
- `source_ref` dasar: `coaching:<order_id>:<sesi_id>:<slot_index>:<id>`.
- Jangan menambah saklar `AYO_ENV` di Dashboard; env hanya dari `GET /meta`.
- Jangan menaruh token/`X-API-Key`/nama pelanggan di log atau test.
- Menu **Dashboard** dan **Analisis** (crawler data publik AYO) tidak disentuh.

## Test yang wajib ditambahkan

1. **Atur Sesi memakai `/fields`.** Mock `GET /fields` berisi 9 lapangan sandbox
   → dropdown Atur Sesi menampilkan 9 lapangan itu, bukan A–F.
2. **Tidak ada fallback.** Mock `/fields` → `503`/timeout: tombol simpan dan
   reschedule tertutup, error tampil, tidak ada request tulis ke layanan.
3. **Sesi lama tanpa `ayo_field_id`.** Status `mapping_missing`, reschedule
   diblokir, tidak ada request ke AYO.
4. **Reschedule per slot.** Dua slot dalam satu sesi; reschedule slot 2 memanggil
   `POST /bookings/{order_detail_id_slot_2}/replace` dan hanya baris slot 2 yang
   berubah.
5. **Gagal replace tidak menghapus slot lama.** Mock `409 slot_taken` → sesi dan
   slot lama tidak berubah, pesan error tampil.
6. **Tidak ada `coaching_lapangan`** di jalur baca halaman coaching
   (`grep -rn "coaching_lapangan" backend/ dashboard/` → tidak ada query aktif).
7. **Nama lapangan tidak kosong.** Baris dengan `ayo_field_id` valid tetapi nama
   belum ada di mirror menampilkan `Lapangan #<id>`, bukan string kosong.
8. **Semua halaman coaching** (daftar, filter, detail/sheet, export) memakai
   mirror env aktif; tidak ada yang membaca A–F.

## Bukti yang diminta

1. Output `pytest` + `npm test` dengan nama test baru terlihat.
2. Tangkapan layar **Atur Sesi** yang menampilkan 9 lapangan sandbox
   (bukan A–F), plus satu sesi dengan status `mapping_missing` bila ada.
3. Tangkapan layar daftar/agenda coaching yang menunjukkan nama lapangan terisi
   (bukan kosong) untuk sesi dengan `ayo_field_id`.
4. Body request dan respons `POST /bookings/{order_detail_id}/replace`
   (token dan data pelanggan disensor).
5. `SHOW CREATE TABLE ayo.coaching_sesi_slot` dan isinya, untuk memastikan
   `order_detail_id`/`booking_id` tersimpan **per slot**.
6. `SHOW CREATE VIEW ayo.v_coaching_live;` dan `v_coaching_sheet` setelah
   diperbaiki.

## Catatan

Perbaikan ini tidak mengubah layanan di VPS-API. Endpoint `replace` sudah ada
dan teruji dengan mock. Jangan menulis production; semua uji tetap di
`AYO_ENV=sandbox`.

## Status review laporan agen (4 Des 2026)

Diterima sebagai **klaim** (belum diverifikasi dari repo Dashboard):

- `gerbangLapanganAyo()` diekstrak ke `dashboard/lib/internal/atur-sesi.ts` dan
  dipakai DialogPindah + DialogJam.
- Jam tambahan mewarisi `ayo_field_id` sesi induk.
- Simpan diblokir bila `/meta`/`GET /fields` tidak tersedia atau `field_id`
  tidak ada di env aktif.
- Teks tombol Hapus di `LapanganAyoPanel` diperjelas.
- 365 pytest, 652 npm test, `tsc` bersih, `next build` lulus.

**Belum menjawab blocker utama.** Yang belum ada:

1. Bukti **Atur Sesi memakai `GET /fields`** (screenshot 9 lapangan sandbox,
   atau test halaman) — bukan hanya gerbang simpan.
2. Bukti **nama lapangan tidak kosong** di daftar/agenda, plus
   `SHOW CREATE VIEW ayo.v_coaching_live` dan `v_coaching_sheet`.
3. Bukti reschedule memakai **`POST /bookings/{order_detail_id}/replace`**
   (body + respons `cancelled`/`created`), bukan cancel+create terpisah.
4. `SHOW CREATE TABLE ayo.coaching_sesi_slot` + isinya; `order_detail_id`
   harus tersimpan **per slot**. Klaim “tanpa perubahan skema” belum
   membuktikan tabel itu sudah benar.
5. Hasil `grep -rn "coaching_lapangan" backend/ dashboard/`.
6. Test yang diminta tetapi belum disebut: `/fields` 503 menutup tombol,
   reschedule per slot, `409 slot_taken` tidak mengubah slot lama, fallback
   nama `Lapangan #<id>`.

Jangan menganggap keluhan pemilik (A–F dan nama kosong) selesai sebelum item
1–4 ada. Deploy boleh dilakukan untuk perubahan gerbang, tetapi itu tidak
menyelesaikan masalah yang dilaporkan.
