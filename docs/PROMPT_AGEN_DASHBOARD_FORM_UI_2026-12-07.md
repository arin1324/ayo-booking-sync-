# Prompt Agen Dashboard — Perbaikan Form Tambah Reservasi

File utama: `components/internal/schedule/BuatReservasiForm.tsx`.

Kerjakan **hanya** 5 hal berikut. Jangan mengubah alur booking/payment.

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

## 1. Hapus teks bantuan di bawah grid "Jam main"

Hapus **kedua** baris ini (termasuk teks dinamisnya):

- `Tiap jam = satu sesi (60 menit). Boleh memilih beberapa jam, tidak harus berurutan. Jam yang dicoret berarti sudah dipilih: Lewat, Terisi, Tutup, Tidak diketahui.`
- `5 jam dipilih · 5 sesi total.`

Jangan menggantinya dengan teks lain.

## 2. Hapus kartu "Harga"

Hapus **seluruh kartu** (judul `Harga` + paragraf di dalamnya). Jangan
menyisakan kartu kosong, divider, atau jarak ekstra.

## 3. Hapus label "Catatan" di dalam kartu catatan

Judul kartu tetap: `Catatan (opsional)`.
Hapus label kecil `Catatan` yang berada tepat di atas textarea.

## 4. Ringkasan kanan: daftar sesi (tanpa total)

### 4a. Daftar sesi, bukan rentang jam

Saat ini baris `Jam` menampilkan rentang (mis. `08:00–20:00`) padahal sesi
tidak berurutan. Ganti dengan **daftar tiap sesi**, satu per baris, urut naik:

```
Jam
08.00 – 09.00
10.00 – 11.00
15.00 – 16.00
18.00 – 19.00
19.00 – 20.00
```

- Format wajib: `HH.MM – HH.MM` (titik sebagai pemisah jam/menit, spasi di
  sekitar tanda pisah).
- Jangan menggabungkan sesi yang berurutan menjadi satu rentang.
- Tetap tampilkan `Sesi: 5 sesi`.
- Jangan menampilkan `08:00–20:00` lagi.

### 4b. Jangan tampilkan total di form

- **Tidak ada baris Total** di Ringkasan form.
- Hapus juga paragraf `Harga mengikuti tarif lapangan (termasuk harga khusus/hari libur). Total tampil setelah order tersimpan.`
- Ringkasan cukup: Pelanggan, Tipe, Lapangan, Tanggal, daftar Jam, Sesi.
- Total harga baru ditampilkan **setelah** Simpan berhasil, di panel hasil
  bersama payment link.

## 5. Alur setelah Simpan

Ikuti alur yang berlaku sekarang:

1. `Simpan` → buat booking (satu request per sesi).
2. Ambil harga rekomendasi AYO tiap sesi.
3. **Langsung buat payment link** (single bila 1 sesi, multiple bila >1).
4. Tampilkan di panel hasil:
   - Jumlah sesi
   - **Total yang harus dibayar**
   - Link pembayaran (Salin/WA/QR)

Tidak ada perubahan pada endpoint maupun payload. Form tidak menampilkan
total dan tidak meminta operator mengetik harga.

## Yang tidak boleh diubah

- Jangan mengubah endpoint, payload, `amount`/`amounts`, `order_ref`,
  `source_ref`, atau alur payment link.
- Jangan mengubah pengecekan TNC pada tugas ini. TNC dihapus lewat prompt
  terpisah (`PROMPT_AGEN_DASHBOARD_HAPUS_TNC_2026-12-07.md`) **setelah** tugas
  ini selesai, oleh agen yang sama.
- Jangan menambah input harga.
- Jangan menampilkan `Rp0`, `NaN`, atau baris kosong.

## Bukti yang diminta

Screenshot form dengan 5 sesi tidak berurutan, sebelum dan sesudah perubahan.
Tunjukkan: tidak ada teks bantuan, tidak ada kartu Harga, label Catatan
hilang, daftar jam tampil per sesi, dan **tidak ada baris Total** di form.
Sertakan juga screenshot panel hasil setelah Simpan (total + link).
