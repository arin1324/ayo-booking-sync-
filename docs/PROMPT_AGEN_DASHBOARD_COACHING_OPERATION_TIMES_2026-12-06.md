# Prompt Agen Dashboard — Coaching ikut jam operasional venue (6 Des 2026)

Untuk agen dashboard. Prompt ini **mengganti keputusan lama B4** pada
`docs/INTEGRASI-AYO-BOOKING-SYNC.md` untuk bagian jam coaching.

## 0. Aturan baru (dari pemilik)

- Jadwal **coaching** mengikuti **jam operasional venue per tanggal**
  (`operation-times`), **bukan** jam kerja pelatih dan **bukan** rentang tetap
  06:00–24:00.
- **Hari kerja pelatih tidak dipakai** untuk menentukan jam yang boleh dipilih.
  (Penugasan/absensi pelatih, bila ada, adalah hal terpisah — bukan penentu jam venue.)
- Status `closed` dan `past` **memblokir** pilihan coaching. Sebelumnya tidak.

## 1. Sumber data

- Jam efektif tanggal: `GET /schedule/availability/day?date=YYYY-MM-DD`
  → `hours: [{open, close}]` (bisa lebih dari satu rentang), `slots[]`,
  `schedule_source` (`"operation_times"` = acuan; `"fields"` = fallback).
- Cek satu slot coaching dengan durasi tertentu:
  `GET /schedule/availability?date=YYYY-MM-DD&time=HH:MM&duration=<menit>&field_id=<id>`
  → `fields[].status` = `available` | `booked` | `closed` | `past` | `unknown`.

## 2. Perubahan yang harus dikerjakan

1. Hapus window tetap **06:00–24:00** dan gating **hari kerja pelatih** untuk
   pilihan jam coaching.
2. Saat tanggal coaching dipilih, ambil `hours` tanggal itu. Tampilkan hanya jam
   mulai yang **muat** durasi coaching di dalam **satu** rentang `hours`
   (tidak boleh melewati celah antar rentang).
3. "Cek ketersediaan lapangan" memakai `/schedule/availability` untuk slot
   kandidat + `duration` coaching yang sebenarnya; tampilkan status nyata.
4. Blokir/disable: `closed`, `past`, `booked`, atau `start + duration > close`.
5. Saat menyimpan, kirim `start_time`/`end_time` (HH:MM) di dalam satu rentang
   `hours` yang sama. Jangan mengirim slot di luar jam.
6. Hari Minggu vs hari kerja otomatis mengikuti `hours` (tidak perlu logika khusus).
7. Hari tutup: `hours: []` dan `slots: []` → tidak ada sesi coaching; tampilkan "Tutup".

## 2b. JANGAN ubah alur coaching yang sudah berjalan

Alur yang sudah ada dan **tidak boleh diubah tata caranya**:

- Pelanggan **membeli/membayar paket coaching lebih dulu**; jadwal sesi **belum**
  ditentukan saat pembelian.
- Sesi dipakai **menyusul**, bisa dicicil di tanggal berbeda (mis. paket 5 sesi:
  1 sesi besok, 2 sesi minggu depan, dst.).
- Sesi dijadwalkan **satu per satu** pada tanggal/jam masing-masing.

Yang **hanya** diubah: ketika **satu sesi** dijadwalkan pada suatu tanggal, jam
yang boleh dipilih mengikuti `hours` tanggal itu (operation-times), bukan
06:00–24:00. Muat ulang `hours` setiap kali tanggal yang dipilih berubah.

- Jangan menggabungkan beberapa sesi menjadi satu blok booking baru.
- Jangan mengubah cara pembelian/pembayaran paket atau penyimpanan sisa sesi.
- Satu sesi = 60 menit; cek ketersediaan lapangan untuk slot itu memakai
  `GET /schedule/availability?date=...&time=HH:MM&duration=60&field_id=...`
  (atau `slots[]` dari `/schedule/availability/day`).
- Bila dalam satu hari pelanggan menjadwalkan lebih dari satu sesi, masing-masing
  dicek/dijadwalkan terpisah seperti alur sekarang.

## 3. Yang tidak berubah

- Semua penulisan tetap lewat API layanan ini (bukan AYO langsung).
- Aturan data pelanggan dan rahasia tetap: `mobile_token` tidak boleh ada di
  dashboard/browser; nama/telepon tidak masuk log/laporan.

## 4. Verifikasi (bukti sebelum lapor)

- **Minggu** (`hours 08:00–21:00`): coaching 60 menit hanya bisa mulai paling
  lambat `20:00` (selesai `21:00`). Tidak ada `21:00`, `22:00`, `23:00`.
- **Senin–Sabtu** (`hours 08:00–22:00`): paling lambat mulai `21:00` (selesai `22:00`).
- Tidak ada pilihan `06:00` atau `23:00`/`24:00`.
- Slot `booked`/`closed`/`past` tidak bisa dipilih; `available` bisa.
- Cek Network/log: tidak ada loop cek per jam; satu `/schedule/availability/day`
  per tanggal + `/schedule/availability` per slot kandidat yang dicek.

## 5. Catatan penting

- Layanan **belum** menolak booking di luar `hours` di sisi server (hanya cek
  bentrok slot). Karena itu dashboard **wajib** membatasi pilihan. Bila pemilik
  ingin penjagaan server-side, itu perubahan terpisah di layanan.
- Jika bentuk respons tak dikenal, jangan menebak jam; tampilkan error/penanda
  (jangan fallback ke 06:00–24:00).