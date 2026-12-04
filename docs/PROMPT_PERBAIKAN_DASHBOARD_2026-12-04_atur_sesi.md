# Prompt Perbaikan Dashboard — Atur Sesi masih memakai lapangan lama (4 Des 2026)

Dokumen ini **terpisah** dari `PROMPT_PERBAIKAN_DASHBOARD.md` dan
`INSTRUKSI_AGEN_DASHBOARD.md` yang dibekukan. Kirim dokumen ini ke agen kode
Dashboard (VPS-DASH).

## Masalah

Penjadwalan sesi baru (**Jadwalkan Sesi**) sudah memakai `GET /fields` dari
layanan dan berhasil membuat reservasi di AYO sandbox. Tetapi halaman
**Atur Sesi** (ubah/reschedule) **masih memuat daftar lapangan lama** (master
lokal / `coaching_lapangan` A–F), bukan data lapangan sandbox dari `GET /fields`.

Akibatnya reschedule tidak bisa dipakai: `field_id` yang dipilih bukan milik env
aktif, sehingga layanan akan menolak `404 not_found` (atau Dashboard memblokir
sendiri).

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

## Bukti yang diminta

1. Output `pytest` + `npm test` dengan nama test baru terlihat.
2. Tangkapan layar **Atur Sesi** yang menampilkan 9 lapangan sandbox
   (bukan A–F), plus satu sesi dengan status `mapping_missing` bila ada.
3. Body request dan respons `POST /bookings/{order_detail_id}/replace`
   (token dan data pelanggan disensor).
4. `SHOW CREATE TABLE ayo.coaching_sesi_slot` dan isinya, untuk memastikan
   `order_detail_id`/`booking_id` tersimpan **per slot**.

## Catatan

Perbaikan ini tidak mengubah layanan di VPS-API. Endpoint `replace` sudah ada
dan teruji dengan mock. Jangan menulis production; semua uji tetap di
`AYO_ENV=sandbox`.
