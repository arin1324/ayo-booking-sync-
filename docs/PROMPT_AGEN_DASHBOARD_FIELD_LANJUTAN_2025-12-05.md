# Lanjutan Menu Lapangan `/internal/field` — Jawaban atas Laporan Agen (5 Des 2026)

Ini **lanjutan** dari tugas menu Lapangan `/internal/field`, bukan tugas dari
awal. Jangan membangun ulang yang sudah selesai; kerjakan hanya poin di bawah.

## Status yang Anda laporkan

Pada putaran sebelumnya Anda melaporkan status **“Sebagian”**. Yang sudah
selesai: alur satu pintu Browser → VPS-DASH → VPS-API → AVM, backend
`backend/api/internal/…` + `setup.sql`, `AyoClient`, endpoint
`/v1/internal/fields/*`, guard env, mirror `ayo_fields.deleted_at`, audit,
validasi payload, multi-gambar, dialog Tambah/Ubah/Hapus, menu dan route
`/internal/field`, uji unit, `tsc`, dan `next build`.

Blocker yang Anda laporkan sebagian sudah teratasi:

- Pemilik sudah menjalankan deploy Dashboard dan menu `/internal/field` bisa
  dibuka.
- VPS-API sudah terverifikasi: `sync=0,55 dtk`, `sync_detail=4,0 dtk`,
  `list=0,008 dtk`.
- Dashboard **tidak perlu** akses langsung ke AVM; cukup VPS-API. Screenshot
  AVM disediakan pemilik.
- Kunci tetap di environment VPS-DASH; jangan dikirim ke chat.

## Keputusan atas pertanyaan laporan

1. **Base64 → multipart: disetujui**, dengan syarat:
   - maksimal 5 MB per gambar dan 20 MB total per request;
   - hanya MIME PNG/JPEG valid;
   - base64 rusak/terlalu besar ditolak sebelum memanggil VPS-API.
2. **Tab lama “Lapangan AYO” di Coaching: hapus setelah menu baru lolos
   verifikasi live.** Jangan hapus sekarang.
3. **Rekonsiliasi mirror di Data API: disetujui**, karena hanya Data API yang
   punya akses MariaDB.
4. **Akses live:** `AYO_SYNC_API_KEY` tetap di env VPS-DASH; jangan ke chat.
   VPS-DASH tidak perlu token AVM.
5. **Kinerja:** page load wajib `POST /fields/sync` **tanpa** `detail`;
   `?detail=true` hanya untuk tombol Sinkron manual.
6. **Validasi:** `specific_prices`/`holiday_prices` harus bentuk lengkap AVM,
   bukan hanya “array objek”.
7. **Mirror guard:** respons `/fields` kosong/partial tidak boleh menandai
   semua baris mirror deleted.
8. **Timeout 30 detik:** cukup untuk plain sync; manual Sinkron detail ±4 detik.

## Prioritas pekerjaan sekarang

### 1. Perbaiki buka halaman yang lambat (paling penting)

Penyebabnya: page load memakai `POST /fields/sync?detail=true`. Itu satu
request AVM per lapangan (±4 detik untuk 8 lapangan).

Yang harus diubah:

- Page load: `POST /fields/sync` **tanpa** `detail`, lalu
  `GET /fields?detail=true` (baca cache lokal).
- `GET /v1/internal/fields` hanya baca cache/mirror; jangan memicu sync.
- Pastikan tidak ada **double sync** (halaman dan BFF memanggil sync
  bersamaan).
- Tampilkan daftar cache dulu; sync di latar belakang.
- Tombol **Sinkron** manual boleh `?detail=true` dengan loading/progress.
- Target: buka halaman < 2 detik pada kondisi normal.

### 2. Batas gambar base64

Terapkan 5 MB/gambar, 20 MB total, MIME PNG/JPEG. Sertakan test dan pesan
kesalahan yang jelas.

### 3. Validasi bentuk lengkap harga

`specific_prices`/`holiday_prices` harus memuat `title`, `price`,
`strike_price`, `type`, `days[]` (nama hari Indonesia), `special_price_slots[]`,
`is_deleted_all`. Objek asal-asalan ditolak.

### 4. Guard mirror

Respons `/fields` kosong atau partial tidak boleh menandai semua baris mirror
deleted. Tandai deleted hanya berdasarkan diff daftar lengkap yang valid.

### 5. Bukti live yang belum

Lengkapi bukti live yang belum, terutama:

- hapus lapangan tanpa jadwal aktif;
- hapus lapangan dengan jadwal aktif → `409 field_has_active_schedule`;
- hapus langsung di AVM sandbox → Sinkron → hilang dari daftar;
- multi-gambar dan `specific_prices` dibaca balik;
- screenshot `/internal/field`.

### 6. Setelah verifikasi

Baru hapus atau sembunyikan tab lama “Lapangan AYO” di Coaching.

## Bukti tambahan yang diminta

- Timing page load + log endpoint yang dipanggil (bukti tidak memakai
  `?detail=true` dan tidak double sync).
- Test batas ukuran/MIME gambar.
- Test validasi bentuk harga.
- Test guard mirror.
- Bukti live: form tambah/edit, harga khusus dibaca balik, multi-gambar,
  hapus tanpa jadwal, hapus dengan jadwal (`409`), hapus langsung di AVM lalu
  Sinkron, dan screenshot `/internal/field`.

## Cara menjawab

Pilih salah satu:

- **“Selesai”** → sertakan bukti tambahan di atas.
- **“Sebagian”** → sebutkan nomor yang belum dan alasannya.
- **“Terblokir”** → sebutkan blocker (mis. akses kunci/DB) dan pekerjaan lain
  yang tetap selesai.

Jangan mengubah layanan di VPS-API dan jangan mengirim `AYO_SYNC_API_KEY` atau
token AVM ke chat.
