# Lanjutan 2 — Menu Lapangan `/internal/field`

Ini lanjutan, bukan tugas dari awal. Jangan membangun ulang.

## Status Anda diterima

Poin 1–4 (kinerja buka halaman, batas gambar base64, validasi bentuk harga,
guard mirror) **diterima dan lulus uji**. Poin 5 (bukti live) dan 6 (hapus tab
lama) masih tersisa.

## Keputusan

- **Jangan minta kunci dibuat terbaca.** Jangan longgarkan izin file `.env`
  atau `.secrets`. `AYO_SYNC_API_KEY` tetap di environment VPS-DASH dan tidak
  dikirim ke chat.
- **Pemilik yang akan menjalankan deploy dan uji UI.** Agen tidak perlu akses
  AVM, kunci, atau browser.
- **Jangan mengubah VPS-API.** Semua perubahan di VPS-DASH.
- **`GET /fields/{field_id}` sekarang cache-first.** Form edit membaca cache;
  `?refresh=true` hanya bila cache belum punya `specific_prices` atau pengguna
  meminta data segar. Jangan panggil AVM tiap kali dialog edit dibuka.
- **Hapus tab lama** hanya setelah bukti live lolos.

## Satu hal yang perlu Anda pastikan

Respons `POST /fields/sync` **tanpa** `detail` tidak memuat `details`. Pastikan
guard mirror memperlakukan `details` yang tidak ada sebagai `failed=0`, dan
tetap memakai `total == len(list)` serta `len(list) > 0` sebagai syarat
lengkap. Kalau tidak, rekonsiliasi hapus tidak akan pernah jalan pada sync
polos. Sertakan test yang membuktikannya.

## Yang perlu Anda lakukan sekarang

1. Tambahkan **log ringkas** saat buka halaman: endpoint yang dipanggil
   berurutan (`meta`, `list`, `sync` polos, `list`) dan durasi total. Tujuannya
   agar pemilik bisa membuktikan page load tidak memakai `?detail=true` dan
   tidak double sync.
2. Siapkan **checklist singkat untuk pemilik** mengisi bukti live:
   - tambah lapangan dengan semua field + dua gambar;
   - edit nama saja (harga & gambar tetap);
   - urutkan ulang gambar;
   - isi harga khusus lalu baca balik;
   - hapus lapangan tanpa jadwal aktif → sukses;
   - hapus lapangan dengan jadwal aktif → `409 field_has_active_schedule`;
   - hapus satu lapangan langsung di AVM sandbox → Sinkron → hilang dari
     daftar dan respons sync memuat `deleted >= 1`;
   - screenshot halaman `/internal/field`.
3. Setelah pemilik mengirim hasil deploy dan bukti live, perbaiki temuan (bila
   ada) dan **hapus/sembunyikan tab lama “Lapangan AYO”**.
4. Kirim bukti akhir: nama test, jumlah lulus, log urutan endpoint, dan
   tangkapan hasil verify.

## Jangan lakukan

- Jangan menunggu kunci bisa dibaca sesi Anda.
- Jangan meminta pemilik menempelkan kunci/token.
- Jangan hapus tab lama sebelum bukti live lolos.
- Jangan menyentuh `/opt/ayo-sync` di VPS-API.

## Cara menjawab

- **“Siap deploy”** → sertakan log urutan endpoint + checklist pemilik.
- **“Selesai”** → setelah bukti live lolos dan tab lama dihapus.
- **“Sebagian”** → sebutkan nomor yang belum dan alasannya.
