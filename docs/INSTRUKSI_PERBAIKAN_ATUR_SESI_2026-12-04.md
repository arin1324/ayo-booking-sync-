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

## Status review laporan agen (4 Des 2026, pembaruan kedua)

Agen menjawab **“Belum”** dan mengirim 5 dari 6 bukti. Jawaban itu benar;
Atur Sesi belum selesai sampai bukti nyata (bukan mock) dan deploy.

Diterima sebagai klaim dengan rujukan kode:

- Atur Sesi memanggil `GET /fields`: `atur/page.tsx:84` →
  `ambilFields({ envHarap })` → `ayo-sync.server.ts:723` → `/fields`;
  `metaWajib()` di `:420`/`page.tsx:81`.
- Dropdown DialogPindah memakai `opsiLapangan`,
  `value = String(f.field_id)` (`AturSesiBoard.tsx:1257-1266, 1435-1444`).
- View `v_coaching_live`/`v_coaching_sheet` memakai
  `coalesce(nullif(af.name,''), concat('Lapangan #', ayo_field_id), ...)` dengan
  `left join ayo_fields af on af.env=s.env and af.field_id=s.ayo_field_id`.
- `coaching_sesi_slot` memuat `ayo_field_id`, `source_ref`,
  `ayo_order_detail_id`, `ayo_booking_id`, `ayo_status`; unik
  `(sesi_id,slot_index)` dan `(env,source_ref)`.
- Pindah memakai `POST /bookings/{order_detail_id}/replace` dengan `field_id`
  angka, jam `HH:MM`, `source_ref …:r2`, `confirm:true`.
- `/fields` 503 → tombol simpan nonaktif, tanpa tebakan `field_id` (screenshot).
- 3 test baru (pindah satu slot, gagal tidak mengubah sesi, fallback nama) +
  368 pytest.
- Bug jam satu digit (`str(timedelta)` → `"9:00:"`) ditemukan dan diperbaiki
  dengan `hhmm()` + 3 test regresi. Ini kemungkinan penyebab tambahan
  “Atur Sesi belum bisa dipakai” untuk sesi 06:00/09:00.

Belum selesai / perlu keputusan:

1. Bukti 1 dan 3 masih memakai AYO tiruan, belum layanan sandbox asli dan belum
   deploy. Wajib diulang setelah deploy.
2. Item 5 belum nol: `coaching_lapangan` masih dipakai panel Pemetaan legacy dan
   saran `tarif_lapangan`. Bukan jalur booking baru, tetapi keputusan pemilik
   diperlukan: pertahankan sementara (direkomendasikan) atau hapus sekarang.
3. Perlu klarifikasi urutan replace multi-slot (`cancels: []` vs `cancelled`)
   dan konfirmasi `field_id` dikirim sebagai number, bukan string dari
   `String(f.field_id)`. Sisi layanan sudah diperiksa di kode: `field_id`
   wajib `int` (`app/api.py:322`), dan `replace` membalas
   `{action:"replaced", cancelled:{...}, created:{...}}` setelah membatalkan
   dulu (`app/api.py:1626-1684`). Jadi `String(...)` hanya boleh untuk nilai
   `<option>`; body JSON harus memakai angka.
4. `setup.sql` wajib dijalankan ulang agar view baru berlaku; DB uji masih
   memakai view lama. Harus backup + uji di salinan dulu.
5. Risiko `replace`: pembatalan berhasil lalu `create-reservation` gagal
   (mis. AYO menolak) membuat slot lama sudah hilang dan booking baru tidak
   ada. Layanan belum memberi kode error khusus untuk keadaan ini. Perlu
   keputusan pemilik: tambahkan `502 replace_create_failed` yang memuat
   `cancelled`, atau cukup dokumentasikan dan Dashboard menampilkan peringatan
   “booking lama sudah dibatalkan”. Jangan diubah tanpa persetujuan.

Kontrak sisi layanan yang sudah diverifikasi di kode (bukan klaim Dashboard):

- `GET /fields` membalas `{"env": ..., "fields": [{"field_id": <int>, ...}]}`
  (`app/api.py:1313-1356`).
- Header `X-AYO-Env` dipasang pada semua respons (`app/api.py:1097-1104`).
- `POST /bookings/{id}/replace` mengecek bentrok lebih dulu dengan
  mengecualikan booking yang diganti, lalu batal → buat
  (`app/api.py:1646-1684`).
- `POST /bookings`/`replace` menolak `field_id` non-int dan jam non-`HH:MM`
  (`app/api.py:320-330`).

Urutan deploy yang benar: backup MariaDB → uji `setup.sql` di salinan →
`sudo mariadb < backend/setup.sql` → `sudo ops/deploy.sh` (backend berubah) →
`sudo ops/deploy-dashboard.sh` → verify.
