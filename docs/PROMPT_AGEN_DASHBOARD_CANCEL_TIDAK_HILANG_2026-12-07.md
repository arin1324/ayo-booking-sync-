# Prompt Agen Dashboard — Cancel dari Dashboard Tidak Menghilangkan Booking

Dokumen ini **berdiri sendiri** dan fokus pada satu bug:
**cancel yang dilakukan dari dashboard tidak membuat booking hilang dari tab
Booking**, sedangkan cancel dari AVM hilang dengan benar.

## Aturan wajib (baca sebelum mengubah kode)

1. Cek dulu: `git status --short` dan `git log --oneline -5`. Jika ada
   perubahan belum di-commit yang bukan milik Anda, **berhenti dan laporkan**.
   Jangan `git reset`, `git checkout --`, atau menimpa perubahan orang lain.
2. Tulis daftar file yang akan diubah sebelum mulai. Jangan menyentuh file di
   luar daftar.
3. Satu agen, satu working tree. Jangan mengerjakan dua tugas yang menyentuh
   file sama secara paralel.
4. Kerjakan berurutan; satu commit kecil per tujuan. Jangan mencampur tugas.
5. Jangan mengubah kontrak API, payload, rahasia, `.env`, atau token.
6. Selesai: laporkan file yang berubah, commit hash, perintah test + hasil,
   dan bukti (screenshot/log). Jangan klaim selesai tanpa bukti.
7. Ragu atau menemukan perilaku tak terduga: berhenti dan bertanya; jangan
   menebak.
8. Sebelum commit, jalankan `git diff --cached --name-status`. Commit hanya
   bila isinya persis file tugas. Jika ada file lain ter-stage, **hentikan
   dan laporkan**; jangan commit.

## 1. Perilaku saat ini

| Aksi | Hasil |
|---|---|
| Cancel dari **dashboard** | Booking **tetap muncul** di tab Booking (salah) |
| Cancel dari **AVM/AYO** | Booking **hilang** dari tab Booking (benar) |

Contoh: booking `1295919` tanggal 2026-12-07 sudah `removed_at` di layanan,
tetapi masih tampil di daftar Booking dashboard.

## 2. Perilaku yang diharapkan

- Cancel dari dashboard → booking **langsung hilang** dari daftar aktif dan
  grid Per Jam/Per Lapangan (atau berstatus **Dibatalkan** dan disembunyikan
  dari daftar aktif).
- Cancel dari AVM → tetap hilang seperti sekarang.
- Kedua jalur harus konsisten untuk semua tanggal.
- Riwayat tetap bisa dilihat lewat toggle “Tampilkan dibatalkan”.

## 3. Akar masalah yang perlu dicek

1. **Sumber data tab Booking**: apakah memakai tabel order lokal saja, atau
   digabung dengan `/schedule` aktif?
2. **Status lokal setelah cancel**: apakah `schedule_order`/
   `schedule_reservation` diperbarui menjadi `cancelled`/`removed`?
3. **Filter status**: apakah daftar aktif masih menyertakan status
   `cancelled`/`removed`?
4. **Refresh setelah cancel**: apakah `/schedule` untuk tanggal itu diambil
   ulang setelah cancel?
5. **Cache**: apakah daftar memakai cache lama sehingga cancel tidak terlihat?
6. **Cancel gagal**: apakah dashboard menganggap sukses padahal AYO menolak?

## 4. Perbaikan yang diminta

### Setelah cancel dari dashboard

1. Panggil endpoint cancel:
   - per sesi: `POST /bookings/{order_detail_id}/cancel`
   - per order: `POST /bookings/cancel-order`
2. Periksa respons:
   - sukses → lanjut,
   - gagal → **jangan** sembunyikan; tampilkan error.
3. Perbarui status lokal:
   - sesi/order menjadi `cancelled`/`removed`,
   - isi `removed_at` bila ada.
4. Ambil ulang data aktif:
   `GET /schedule?from=<tanggal>&to=<tanggal>`
   (tanpa `include_removed`) untuk memastikan slot sudah hilang.
5. Hilangkan sesi/order dari daftar aktif dan grid.
6. Jika semua sesi order hilang → status order **Dibatalkan**.

### Untuk cancel dari AVM

- Tidak perlu aksi khusus; pastikan rekonsiliasi tetap berjalan.
- Saat halaman dibuka/refresh, cocokkan order lokal dengan `/schedule` aktif;
  order tanpa sesi aktif → Dibatalkan dan hilang dari daftar aktif.

## 4a. Rekonsiliasi (wajib)

Cancel dari dashboard harus langsung menghilangkan booking. Tetapi cancel dari
AVM/AYO terjadi di luar dashboard, jadi **rekonsiliasi** wajib agar keduanya
konsisten.

### Kapan rekonsiliasi dijalankan

- Saat tab Booking dibuka / halaman di-refresh.
- Setelah aksi cancel dari dashboard.
- Opsional: berkala (mis. setiap 60 detik saat halaman terbuka).

### Langkah rekonsiliasi

1. Ambil daftar order/sesi lokal untuk tanggal yang ditampilkan.
2. Ambil jadwal aktif:
   `GET /schedule?from=<tanggal>&to=<tanggal>`
3. Ambil juga yang removed untuk riwayat:
   `GET /schedule?from=<tanggal>&to=<tanggal>&include_removed=true`
4. Bandingkan tiap sesi:
   - ada di jadwal aktif → tetap aktif,
   - `removed=true` / tidak ada di aktif → tandai `removed`/`cancelled`.
5. Jika **semua sesi** sebuah order removed → status order **Dibatalkan**.
6. Sembunyikan order Dibatalkan dari daftar aktif; tampilkan lewat toggle
   riwayat.
7. Simpan waktu rekonsiliasi terakhir (`last_reconciled_at`).
8. **Jangan hapus** baris lokal; cukup perbarui status.

### Aturan

- AYO adalah sumber kebenaran status booking.
- Status lokal hanya cache; jangan menganggapnya final.
- Rekonsiliasi harus berlaku untuk semua tanggal, bukan hanya 7 Desember.
- Berlaku juga untuk order lama tanpa `order_ref`.
- Hindari panggilan berlebihan: satu kali per tanggal yang ditampilkan.

## 5. Aturan tampilan

- Daftar aktif: hanya order yang masih punya sesi aktif.
- Riwayat: toggle “Tampilkan dibatalkan”.
- Jangan menampilkan order sebagai aktif hanya karena baris lokalnya ada.
- AYO adalah sumber kebenaran status booking.

## 6. Kontrak API yang dipakai

| Endpoint | Fungsi |
|---|---|
| `POST /bookings/{order_detail_id}/cancel` | Batalkan satu sesi |
| `POST /bookings/cancel-order` | Batalkan beberapa sesi/order |
| `GET /schedule?from=&to=` | Jadwal aktif (tanpa removed) |
| `GET /schedule?from=&to=&include_removed=true` | Termasuk yang removed (untuk riwayat) |

Body cancel:

```json
{ "confirm": true }
```

Order cancel:

```json
{ "order_ref": "ORDER-123", "confirm": true }
```

## 7. Checklist verifikasi

1. Cancel 1 sesi dari dashboard → sesi hilang dari daftar aktif dan grid.
2. Cancel seluruh order dari dashboard → semua sesi hilang.
3. Cancel dari AVM → tetap hilang dari daftar aktif.
4. Tanggal 2026-12-07 (semua removed) → daftar aktif kosong.
5. Tanggal lain yang dibatalkan → juga kosong (konsisten).
6. Riwayat menampilkan yang dibatalkan saat toggle dibuka.
7. Cancel gagal (AYO menolak) → booking tetap tampil + pesan error.
8. Grid Per Jam/Per Lapangan dan daftar Booking konsisten.
9. Tidak ada data yang terhapus permanen; hanya status/hidden.
10. Setelah cancel di AVM, buka/refresh tab Booking → order hilang
    (rekonsiliasi saat halaman dibuka).
11. `last_reconciled_at` terisi; rekonsiliasi hanya untuk tanggal yang
    ditampilkan.

## 8. Laporan

Kirim: file/fungsi yang diubah, screenshot sebelum/sesudah, dan bukti uji:

- cancel dari dashboard,
- cancel dari AVM,
- tanggal yang semua removed.