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
## 6. Kelola lapangan (nama, tambah, ubah) lewat API layanan

Kedepannya dashboard AYO (AVM) **tidak dipakai**; semua perubahan lapangan
dilakukan dari dashboard Anda melalui API layanan:

- Tambah lapangan: `POST /fields`
- Ubah lapangan (termasuk nama): `PATCH /fields/{field_id}`

Setelah setiap tulis, layanan langsung membaca ulang `field-list` dan
memperbarui tabel `fields` lokal (`save_and_sync`). Karena `/fields` dan
`/schedule` memakai DB yang sama, perubahan **langsung** terlihat di keduanya —
tanpa `/fields/sync` dan tanpa sync berkala.

Yang perlu diperhatikan:
1. Jangan mengubah lapangan langsung di AYO; perubahan di luar layanan tidak
   otomatis terdeteksi (butuh `POST /fields/sync` manual).
2. `PATCH /fields/{id}` memakai `field_id` dari `GET /fields`.
3. Tambah lapangan: respons AYO tidak mengembalikan `field_id` baru; layanan
   menebaknya dari selisih `field-list`. Bila hasil `field_id` null, jalankan
   `POST /fields/sync` sekali lalu ambil ID-nya dari `GET /fields`.
4. Tulis lapangan bergerbang `AVM_WRITE_ENABLED` (production juga butuh
   `AVM_ALLOW_PRODUCTION`).

## 7. Optimasi di sisi dashboard

Tujuan: banyak pengguna tetap lancar tanpa membanjiri layanan/AYO.

1. **`GET /fields` sekali per halaman** (bukan per ketikan, per komponen, atau
   per baris). Simpan hasil di memori halaman selama halaman terbuka.
2. **Cek ketersediaan harian**: gunakan
   `GET /schedule/availability/day?date=...` (satu request per hari) alih-alih
   memanggil per slot/per lapangan.
3. **Debounce** input pencarian/pilihan (mis. 300–500 ms) sebelum memanggil API.
4. **Interval polling wajar**: minimal 30–60 detik, atau pakai tombol refresh
   manual. Jangan polling tiap detik.
5. Jangan menyimpan daftar lapangan lintas mode di localStorage; API sudah
   mengirim `Cache-Control: no-store`. Bila menyimpan, sertakan penanda mode dan
   refetch saat halaman dibuka.
6. Gunakan header `X-Response-Time-Ms` pada respons untuk memantau request yang
   lambat; hindari mengulang request yang sama berkali-kali dalam satu render.

## 8. Pemetaan lapangan coaching → AYO (wajib eksplisit)

Dropdown coaching boleh memakai master sendiri (`coaching_lapangan`, FK), tetapi
**jangan pernah** memakai id/nama master coaching sebagai `field_id` AYO. Id
coaching lokal (mis. 1,2,3) berbeda dari id AYO (`1664`+ sandbox, `10479`+
production). Bila dikirim ke `POST /bookings`, layanan menolak `404 not_found`
atau salah lapangan. Pencocokan lewat nama/token juga rapuh (nama bisa berubah).

Rancangan:
- Simpan pemetaan eksplisit per environment:
  - tabel `coaching_lapangan_ayo (lapangan_id FK, env TEXT, ayo_field_id INTEGER)`
    unik `(lapangan_id, env)`; atau
  - kolom `ayo_field_id_sandbox` / `ayo_field_id_production` pada
    `coaching_lapangan`.
- Isi pemetaan dari `GET /fields` (admin memilih), **bukan** hardcode/tebak nama.
- Cek ketersediaan: pakai `ayo_field_id` untuk `AYO_ENV` aktif.
- Buat pesanan coaching → `POST /bookings` dengan:
  `field_id = ayo_field_id`, `source_ref = <id pesanan coaching>`,
  `confirm: true`, data pemesan. Simpan `order_detail_id`/`booking_id` hasilnya
  ke pesanan coaching.
- Bila pemetaan env aktif belum ada: **jangan menebak**; tandai pesanan
  `pending`/blokir dengan pesan jelas sampai pemetaan diisi.
- Cancel/replace memakai `order_detail_id` tersimpan; `source_ref` menjamin
  idempotensi saat retry.
- Pindah sandbox↔production: pilih pemetaan berdasarkan `AYO_ENV`; tidak perlu
  ubah kode.

Kontrak layanan yang mendukung: `GET /fields` (id/nama lingkungan aktif),
`POST /bookings` (tolak `404 not_found` bila id bukan milik env aktif,
`409 slot_taken` bila bentrok, `duplicate: true` bila `source_ref` diulang).

## 8.1 Aturan harga & pengiriman coaching ke AYO

- **Coaching memakai lapangan** → kirim reservasi ke AYO dengan
  `total_price` = **harga lapangan untuk sesi itu** (bukan harga paket
  coaching/jasa coach).
- **Coaching tanpa lapangan** → **jangan** kirim apa pun ke AYO.
- Kirim **per sesi lapangan**, bukan per paket:
  - satu sesi = satu reservasi; bila sesi melebihi satu slot
    (`session_duration`), buat reservasi per slot (atau konfirmasi ke AYO bila
    satu reservasi multi-jam diterima).
  - `source_ref` per sesi: `coaching:<order_id>:<session_id>` (idempotensi).
  - simpan `order_detail_id`/`booking_id` per sesi; cancel/reschedule per sesi.
- Tujuan AYO: mencatat pemakaian lapangan/okupansi agar slot tidak bisa
  dipesan lagi. Harga lapangan berasal dari DB internal dashboard; AYO hanya
  menerima porsi lapangan.
- Saran struktur: `coaching_order` + `coaching_session(order_id, field_id NULL,
  date, start_time, end_time, field_price, ayo_order_detail_id, ayo_booking_id,
  ayo_status)`.
