# Prompt Agen Dashboard — Harga Booking Otomatis (Tanpa Ubah Harga)

Dokumen ini **berdiri sendiri**. Fokus: form **Tambah Reservasi** di halaman
Schedule (Booking).

## 0. Yang salah sekarang

- Ada input manual “Harga per sesi (Rp)”.
- Harga tiap jam bisa berbeda, jadi satu input manual tidak benar.
- Ada catatan teknis (“…amount/amounts link pembayaran…”) yang membingungkan.
- Ringkasan kanan belum terisi.

## 1. Prinsip (wajib)

- **Operator tidak mengisi harga.**
- **Harga lapangan tidak boleh diubah** di halaman Booking.
- Harga memakai **harga rekomendasi AYO** per slot, yang sudah memuat:
  - harga dasar,
  - harga khusus per jam/hari (`specific_prices`),
  - harga hari libur (`holiday_prices`),
  - pajak bila ada.
- Tidak ada diskon, tambahan, atau override di form Booking.
- Tambahan seperti raket/bola **bukan** bagian Booking; catat di modul lain
  (mis. Penjualan), bukan di form ini.

## 2. Alur yang benar

```
1. Operator pilih lapangan + tanggal + jam
2. (opsional) tampilkan estimasi read-only
3. Simpan → dashboard buat booking satu per sesi
4. Dashboard ambil harga rekomendasi tiap slot
5. Tampilkan rincian harga per sesi + total (read-only)
6. Dashboard buat link dengan amount/amounts = harga rekomendasi
7. Tampilkan link/QR
```

### Langkah 2 — estimasi (opsional)

Bila dashboard punya data harga lapangan (`base_price`, `specific_prices`,
`holiday_prices` dari `GET /fields?detail=true`), tampilkan estimasi read-only:

```
Harga (estimasi)
08:00–09:00   Rp150.000
11:00–12:00   Rp200.000
Total         Rp850.000
```

Bila belum bisa, tampilkan teks:

> Harga mengikuti tarif lapangan. Total muncul setelah reservasi disimpan.

### Langkah 4 — harga final

Untuk tiap slot panggil:

```
GET /payment-links/recommended-price?reservation_time_id=<order_detail_id>
```

Ambil `field_price.price` sebagai harga sesi itu.

- `order_detail_id` dari respons `POST /bookings`.
- Jangan menebak; kalau harga tidak tersedia, tampilkan error dan jangan buat
  link.

### Langkah 5 — tampilkan (read-only)

```
Harga
08:00–09:00   Rp150.000
09:00–10:00   Rp150.000
11:00–12:00   Rp200.000
...
Total         Rp850.000
```

Tidak ada input/ubah harga.

### Langkah 6 — buat link

- 1 sesi: `POST /payment-links` dengan **`amount`** = harga sesi.
- >1 sesi: `POST /payment-links/multiple` dengan **`amounts`** = harga tiap
  sesi, urut sama dengan `reservation_time_ids`.

Aturan kontrak:

- `amount`/`amounts` **wajib**; tidak ada `total_amount`.
- Tidak ada fallback harga di sisi layanan; dashboard mengisi dari langkah 4.
- Tidak ada penyesuaian angka.

## 3. Perbaikan teks

- Hapus input “Harga per sesi (Rp)” dan catatan teknis di bawahnya.
- Ganti dengan kalimat sederhana:
  > Harga mengikuti tarif lapangan (termasuk harga khusus/hari libur).
- Perbaiki teks “5 tugas jam dipilih” → “5 jam dipilih”.
- Isi ringkasan kanan: “Harga per sesi” dan “Total” otomatis.

## 4. Yang dilarang

- Jangan minta operator mengetik harga.
- Jangan menyediakan tombol/mode ubah harga di Booking.
- Jangan menambahkan diskon/tambahan di Booking.
- Jangan menampilkan istilah `amount`, `amounts`, `payment_link_id`,
  `recommended-price`.
- Jangan memakai harga default/hardcode.
- Jangan memakai `get-recommended-price` sebelum booking (butuh
  `reservation_time_id`).

## 5. Checklist verifikasi

1. Pilih 5 jam dengan harga berbeda → harga final per sesi tampil berbeda.
2. Harga khusus jam ramai diterapkan.
3. Harga holiday diterapkan (uji tanggal libur).
4. Tidak ada input/ubah harga di form Booking.
5. Catatan teknis di bawah harga hilang.
6. Ringkasan kanan terisi.
7. `amounts` yang dikirim = harga rekomendasi tiap sesi.
8. Total link = jumlah `amounts`.
9. 1 sesi → `amount`; banyak sesi → `amounts`.
10. Tidak ada token AYO / `url` / `random_token` di log.

## 6. Pertanyaan terbuka

- Bila estimasi sebelum simpan sulit, boleh harga hanya muncul setelah
  simpan? (disarankan: ya, karena harga final dari AYO.)
- Perlu endpoint layanan untuk menghitung harga `field_id + tanggal + jam`
  sekaligus sebelum booking? Jika perlu, minta ditambahkan; jangan menebak
  aturan peak/holiday sendiri.

## 7. Laporan

Kirim: file/fungsi yang diubah, screenshot sebelum/sesudah, dan contoh
`amount`/`amounts` yang dikirim (tanpa data pribadi).