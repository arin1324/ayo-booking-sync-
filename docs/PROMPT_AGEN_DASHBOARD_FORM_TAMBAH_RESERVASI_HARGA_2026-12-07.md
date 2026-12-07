# Prompt Agen Dashboard — Form Tambah Reservasi: Harga Otomatis

Dokumen ini **berdiri sendiri**. Fokus: memperbaiki form **Tambah Reservasi**
di halaman Schedule.

## 0. Masalah saat ini

- Ada input manual **“Harga per sesi (Rp)”**.
- Harga tiap sesi bisa berbeda (peak/off-peak, hari libur), sehingga satu input
  manual tidak tepat.
- Ada catatan teknis (“…menjadi amount/amounts link pembayaran…”) yang tidak
  dimengerti pengguna.
- Ringkasan kanan (“Harga per sesi”, “Total”) belum terisi otomatis.

## 1. Yang diinginkan

Harga **mengikuti tarif lapangan** dan dihitung otomatis per sesi.

- Operator tidak mengisi harga manual.
- Harga tiap jam mengikuti aturan lapangan (dasar, khusus per jam/hari, libur).
- Tampilkan rincian harga per sesi + total.
- Harga itulah yang dikirim sebagai `amounts` ke layanan.

## 2. Perubahan UI

### Hapus input manual

- Hapus (atau jadikan **read-only**) input “Harga per sesi (Rp)”.
- Hapus catatan teknis di bawahnya.

Ganti dengan catatan sederhana:

> Harga mengikuti tarif lapangan. Satu link pembayaran untuk semua sesi.

### Tampilkan rincian per sesi

Setelah jam dipilih:

```
Harga
08:00–09:00   Rp150.000
09:00–10:00   Rp150.000
10:00–11:00   Rp150.000
11:00–12:00   Rp200.000
12:00–13:00   Rp200.000
─────────────────────
Total         Rp850.000
```

- Urutan sama dengan jam yang dipilih.
- Total otomatis.
- Ringkasan kanan: “Harga per sesi” menampilkan kisaran/rincian, “Total”
  terisi.

### Opsi ubah harga (opsional, tingkat lanjut)

Sediakan toggle **“Ubah harga”** (bawaan mati) untuk kasus khusus:

- diskon/promo,
- tambahan seperti raket/layanan.

Saat aktif, operator bisa mengubah angka per sesi; total ikut berubah. Bila
mati, harga murni dari tarif lapangan.

## 3. Sumber harga

Gunakan salah satu:

1. **Data harga lapangan di dashboard** (jika sudah ada), atau
2. `GET /fields?detail=true` dari layanan, yang memuat:
   - `base_price`,
   - `specific_prices` (harga khusus per jam/hari),
   - `holiday_prices`.

Aturan:

- Harga dasar dipakai bila tidak ada harga khusus.
- Harga khusus menang untuk jam/hari yang cocok.
- Hari libur memakai `holiday_prices` bila ada.
- Jika aturan terlalu rumit, minta layanan menambah endpoint estimasi harga
  per tanggal+jam+lapangan; jangan menebak.

> Catatan: **jangan** memakai `get-recommended-price` untuk menampilkan harga
> sebelum booking, karena endpoint itu butuh `reservation_time_id`.

## 4. Kirim ke layanan

Setelah operator menekan Simpan:

1. Buat booking satu per sesi (`POST /bookings`, `order_ref` sama,
   `source_ref` unik).
2. Kumpulkan `order_detail_id`.
3. Buat link:
   - 1 sesi: `POST /payment-links` dengan **`amount`**.
   - >1 sesi: `POST /payment-links/multiple` dengan **`amounts`**.
4. `amounts` = harga tiap sesi (urut sama dengan `reservation_time_ids`).
5. Tampilkan link/QR; tidak ada tombol kirim terpisah di form.

Aturan nominal (kontrak layanan):

- `amount`/`amounts` **wajib**; tidak ada `total_amount`.
- Tidak ada fallback ke harga rekomendasi AYO.

## 5. Perbaikan teks

- “5 tugas jam dipilih · 5 sesi total” → gunakan kata yang jelas, mis.
  **“5 jam dipilih · 5 sesi”**.
- Hapus istilah teknis: `amount`, `amounts`, `link pembayaran (wajib, minimal
  Rp1)`, dsb. Cukup bahasa pengguna.

## 6. Checklist verifikasi

1. Pilih 5 jam dengan harga berbeda → rincian harga per sesi tampil benar.
2. Total = jumlah harga sesi.
3. Tidak ada input harga manual (kecuali mode “Ubah harga” aktif).
4. Catatan teknis di bawah harga hilang.
5. Ringkasan kanan terisi (harga per sesi/total).
6. Tanpa mode ubah harga → `amounts` = harga lapangan.
7. Dengan mode ubah harga → `amounts` = angka yang diubah, total ikut.
8. Satu sesi → `amount`; banyak sesi → `amounts`.
9. Tanpa `amount`/`amounts` → `422` (memang).
10. Tidak ada token AYO / `url` / `random_token` di log.

## 7. Laporan

Kirim: file/fungsi yang diubah, screenshot sebelum/sesudah, dan output uji
(termasuk contoh `amounts` yang dikirim).