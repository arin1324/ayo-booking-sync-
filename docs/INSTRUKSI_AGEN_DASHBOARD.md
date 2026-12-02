# Instruksi untuk Agen Dashboard — Satu Alur untuk Sandbox dan Production

Dokumen ini untuk agen yang memelihara **aplikasi dashboard** (server terpisah),
bukan layanan `ayo-sync`. Prinsipnya: **satu mode = satu kumpulan data**, dan
perpindahan mode (`AYO_ENV`) **tidak** memerlukan perubahan kode dashboard.

## 1. Perilaku layanan (berlaku sama di sandbox dan production)

- Layanan selalu menyajikan **satu lingkungan aktif**:
  - `AYO_ENV=sandbox` → lapangan (`1664`+), jadwal, booking = data sandbox.
  - `AYO_ENV=production` → lapangan (`10479`+), jadwal, booking = data produksi.
- Endpoint baca yang dipakai dashboard:
  - `GET /fields` → daftar lapangan lingkungan aktif (sumber `field_id`).
  - `GET /schedule?from=&to=` → booking pada rentang tanggal.
  - `GET /schedule/availability` / `.../day` → status slot.
- **Nama lapangan diperbarui otomatis** oleh sync kalender layanan; perubahan
  nama di aplikasi AYO muncul di `/fields` **dan** `/schedule` tanpa langkah
  manual. `POST /fields/sync` hanya untuk melengkapi detail lapangan
  (deskripsi/harga/gambar) — bukan syarat agar nama tampil.
- Semua respons API mengirim `Cache-Control: no-store`.

## 2. Aturan wajib di dashboard

1. **Sumber `field_id` = `GET /fields`.** Jangan hardcode `10479`+ atau `1664`+.
2. **Jangan meng-cache daftar lapangan** melewati muat ulang halaman. Bila
   memakai localStorage, sertakan penanda mode/waktu dan refetch saat halaman
   dibuka; jangan menahan daftar lama setelah mode berubah.
3. **Dropdown lapangan** di semua form diisi dari `GET /fields`; simpan
   `field_id` (angka), bukan nama.
4. **Tangani `status: "unknown"`** (artinya id tidak dikenal pada mode aktif):
   tampilkan "muat ulang daftar lapangan", panggil ulang `GET /fields`, lalu
   ulangi. Jangan menganggap `unknown` = tersedia.
5. **Jangan mencampur** data sandbox dan produksi dalam satu tampilan.
6. **Jangan memanggil endpoint internal AYO** dari browser; cukup API layanan.

## 3. Kontrak singkat

| Endpoint | Keterangan |
|---|---|
| `GET /fields` | `{ "fields": [ { "field_id", "name", "sport", "session_duration", "open_time", "close_time" } ] }` |
| `GET /schedule/availability?date=YYYY-MM-DD&time=HH:MM[&duration][&field_id]` | `fields[].status`: `available`/`booked`/`past`/`unknown` |
| `GET /schedule/availability/day?date=YYYY-MM-DD[&duration][&field_id]` | slot per jam |
| `GET /schedule?from=&to=` | daftar booking (`field_name` sudah terisi) |

Semua butuh header `X-API-Key`.

## 4. Verifikasi (laporkan bukti)

1. `GET /fields` → hanya id lingkungan aktif.
2. Ubah nama lapangan di aplikasi AYO (sandbox), lalu tunggu satu siklus sync
   (≤ ±2 menit untuk tanggal dekat) atau buka ulang halaman: nama baru tampil di
   `/fields` dan `/schedule` tanpa `/fields/sync`.
3. Availability dengan `field_id` dari `/fields` → `available`/`booked`/`past`,
   bukan `unknown`.
4. Di DevTools → Network, pastikan dashboard memakai `field_id` dari `/fields`
   dan tidak ada `10479` saat mode sandbox.
5. Uji mode production: `GET /fields` otomatis `10479`+; dashboard tidak perlu
   diubah.

## 5. Larangan

- Jangan hardcode `venue_id`, `field_id`, atau host AYO di dashboard.
- Jangan menulis data produksi atau mengubah layanan `ayo-sync`.
- Jangan menampilkan/menyimpan rahasia (`mobile_token`, `api_token`,
  `private_key`, `X-API-Key`) di frontend, log, atau commit.