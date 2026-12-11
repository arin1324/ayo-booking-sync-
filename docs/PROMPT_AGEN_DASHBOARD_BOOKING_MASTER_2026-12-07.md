# Prompt Agen Dashboard — Booking (Master)

Dokumen ini **berdiri sendiri** dan menggantikan prompt booking/payment/harga
yang terpisah. Fokus: halaman **Schedule → tab Booking** dan form **Tambah
Reservasi**. Coaching terpisah.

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

## 0. Ruang lingkup & aturan wajib

- Semua lewat layanan `ayo-sync` (`X-API-Key`); **jangan** panggil AYO langsung.
- Jangan simpan/terima `mobile_token`, `api_token`, `private_key` AYO.
- Jangan log `url`, `random_token`, atau `phone`.
- Operator **tidak mengetik harga**. Harga lapangan **tidak bisa diubah** di
  Booking.
- Harga normal memakai **harga rekomendasi AYO** per slot (dasar + khusus per
  jam/hari + holiday + pajak). Bila dashboard menerapkan diskon internal
  (member/rekanan), kurangkan dari harga normal; yang dikirim ke AYO hanya
  nominal final lewat `amount`/`amounts`.
- Sandbox lebih dulu; production hanya setelah persetujuan pemilik.

## 1. Istilah (untuk dipahami, jangan ditampilkan ke operator)

| Istilah | Arti |
|---|---|
| `order_ref` | ID order (lokal) yang mengelompokkan beberapa sesi |
| `order_detail_id` | ID satu slot; = `reservation_time_id` |
| `amount` | Jumlah dibayar untuk **satu** slot (dipakai single link) |
| `amounts` | Daftar jumlah per slot (dipakai multiple link) |
| harga rekomendasi | Harga normal yang dihitung AYO untuk slot itu (sebelum diskon internal) |

`amount`/`amounts` **diisi otomatis dashboard**, bukan oleh operator, dan
merupakan **nominal yang harus dibayar**. Default sama dengan harga rekomendasi;
boleh harga final setelah diskon internal dashboard. Diskon, identitas member,
dan alasan diskon **tidak** dikirim ke AYO.

## 2. Sumber booking di tab Booking

| Sumber | Penanda | Kirim pembayaran | Batalkan |
|---|---|---|---|
| Reservasi manual (dashboard) | `source=reservation` | Ya | Ya |
| Order online (aplikasi AYO) | `source=order` | Tidak perlu (ditangani AYO) | **Tidak** — pelanggan membatalkan sendiri di AYO |

- Tampilkan badge **Manual** / **Online**.
- Kelompokkan per `order_ref` (accordion), bukan per jam.
- Order online read-only: tanpa tombol kirim/batal.

### 2.1 Filter daftar Booking

- **Default: hanya order dengan sesi aktif** (`removed_at` kosong /
  `removed=false`).
- Order yang **semua sesinya sudah removed** → status **“Dibatalkan”** dan
  **disembunyikan** dari daftar aktif.
- Sediakan toggle **“Tampilkan dibatalkan/riwayat”** bila ingin melihatnya.
- Daftar harus konsisten dengan grid Per Jam/Per Lapangan: jika grid kosong,
  daftar aktif juga harus kosong.
- Order lokal yang tidak punya sesi aktif di AYO → tandai
  **“tidak ada di AYO”/“Dibatalkan”**, jangan tampil sebagai aktif.
- Contoh: tanggal yang semua booking-nya `removed_at` terisi → grid kosong,
  daftar aktif kosong; riwayat tetap bisa dibuka lewat toggle.

### 2.2 Rekonsiliasi status order dengan AYO

- Jangan hanya mengandalkan tombol Cancel dashboard. Pembatalan bisa dilakukan
  di aplikasi AYO/AVM.
- Saat membuka tab Booking (atau detail order), cek status sesi ke
  `GET /schedule` (aktif) atau `GET /schedule?include_removed=true`.
- Jika **semua sesi** sebuah order `removed`:
  - status order = **Dibatalkan**,
  - sembunyikan dari daftar aktif.
- Berlaku juga untuk order lama tanpa `order_ref` dan untuk order yang dibuat
  sebelum fitur `order_ref`.
- Jangan menampilkan order sebagai aktif hanya karena baris lokalnya masih ada;
  AYO adalah sumber kebenaran status booking.

## 3. Alur A — Tambah Reservasi (harga otomatis)

```
1. Operator pilih lapangan + tanggal + jam
2. Simpan → buat booking satu per sesi
3. Ambil harga rekomendasi tiap slot (harga normal)
4. Hitung nominal final (harga normal − diskon internal, bila ada)
5. Buat link: amount/amounts = nominal final
6. Tampilkan total + link/QR di panel hasil
```

Di form: hanya **jumlah sesi**, tanpa total dan tanpa harga per sesi. Total
baru muncul **setelah Simpan**, di panel hasil bersama payment link.

### Langkah 2 — buat booking

Untuk tiap jam, satu request:

```json
POST /bookings
{
  "field_id": 1686,
  "date": "2026-12-08",
  "start_time": "08:00",
  "end_time": "09:00",
  "total_price": 0,
  "user": { "name": "Nama Pemesan", "phone": "0812..." },
  "order_ref": "ORDER-123",
  "source_ref": "ORDER-123-S1",
  "confirm": true
}
```

- Satu request = satu sesi; durasi = `session_duration` (mis. 60 menit).
- `order_ref` sama untuk semua sesi; `source_ref` unik per slot.
- `total_price`: isi `0`. Nominal final dihitung terpisah dan dikirim lewat
  `amount`/`amounts` saat membuat payment link.
- Simpan `order_detail_id` tiap respons.

### Langkah 3 — harga normal dan nominal final

Untuk tiap slot:

```
GET /payment-links/recommended-price?reservation_time_id=<order_detail_id>
```

Ambil `field_price.price`. Ini **harga normal** slot itu (termasuk harga Senin,
peak, holiday). Nominal final = harga normal − diskon internal dashboard (bila
ada). **Tidak ditampilkan per sesi**, hanya dijumlahkan.

### Langkah 4 — ringkasan

Di form, ringkasan hanya:

```
Jumlah sesi   5
```

- **Tidak ada total** dan tidak ada harga per sesi di form.
- Total = **jumlah nominal final** tiap sesi, ditampilkan **setelah Simpan**
  di panel hasil.
- Simpan total di order (mis. `schedule_order.total_price`) untuk
  daftar/detail setelahnya.
- Jangan meminta operator mengetik harga; jangan menampilkan estimasi.

### Langkah 5 — buat link

- 1 sesi: `POST /payment-links` dengan **`amount`** = nominal final sesi.
- >1 sesi: `POST /payment-links/multiple` dengan **`amounts`** = nominal final
  tiap sesi, urut sama dengan `reservation_time_ids`.

Nominal final default = harga rekomendasi. Bila ada diskon internal, pakai
harga setelah diskon.

```json
POST /payment-links/multiple
{
  "reservation_time_ids": [1295935, 1295936, 1295937],
  "amounts": [150000, 150000, 200000],
  "expired_in": 24,
  "is_dp": 0,
  "payment_link_name": "ORDER-123",
  "source_ref": "ORDER-123-LINK",
  "confirm": true
}
```

- `amount`/`amounts` **wajib**; tidak ada `total_amount`.
- Total link = jumlah `amounts` (layanan yang menghitung).
- Tidak ada fallback harga rekomendasi di sisi layanan.

## 4. Alur B — Detail booking

Di tab Booking, klik baris order → buka **drawer/accordion**:

```
Detail ORDER-123
Pelanggan: ...
Sumber: Manual
Jumlah sesi: 5
Total: Rp750.000
Sesi:
  1. Padel #1 · 2026-12-08 08:00–09:00
  2. Padel #1 · 2026-12-08 09:00–10:00
  ...
Pembayaran:
  status: PENDING
  kedaluwarsa: ... WITA
  [Salin Link] [Kirim WhatsApp] [QR] [Buat Link Baru]
Batalkan:
  [Batalkan Sesi] [Batalkan Order]
```

- Tidak ada harga per sesi di detail; cukup **jumlah sesi** dan **total**.
- Total di detail = total order (jumlah nominal final), bukan hanya amount
  link.
- **Tidak perlu cek TNC.** Langsung buat link; bila create ditolak AYO dengan
  pesan TNC/S&K, tampilkan `error.message` dan arahkan operator ke AVM AYO.
- Saat detail pertama dibuka, segarkan status link **sekali**.
- Untuk Online: bagian pembayaran read-only; tidak ada tombol kirim/batal.

## 5. Alur C — Kirim pembayaran

1. Jika belum ada link → buat (`amount`/`amounts` = nominal final; default
   harga rekomendasi).
   **Sukses = `payment_link_id` ada**, bukan `url`. Create tidak mengembalikan
   `url`; jangan menganggapnya gagal.
2. Ambil `url`:
   `GET /payment-links?start_date=<tanggal link dibuat>&end_date=<tanggal link dibuat>&status=all&limit=50`
   lalu cari `payment_link_id` yang sama.
   - Tanggal = **tanggal link dibuat**, bukan tanggal main.
   - Link yang **baru dibuat pada request ini**: cari dengan tanggal **hari
     ini (WITA) ±1 hari**.
   - Order lama tanpa `link_created_at`: pakai tanggal order (WITA) ±1 hari.
   - Belum ketemu → retry sekali (±1,5 detik), lalu tampilkan **Muat ulang**;
     jangan bilang "belum terbentuk" dan jangan create ulang.
3. Tampilkan:
   - **Salin Link** → clipboard
   - **Kirim WhatsApp** → `wa.me/<nomor>?text=<url>`
   - **QR** → QR dari URL
   - Bila `url` kosong: tampilkan `Link #<id>` + status + "URL belum
     tersedia" + **Muat ulang**. Jangan menebak URL dari `random_token`.
4. Status `PENDING` → tampilkan link + **Salin / WA / QR** + **Kirim Ulang**.
   **Jangan** tampilkan **Buat Link Baru** selama link masih bisa dibayar.
5. Status `FAILED`/`CANCELLED` (kedaluwarsa) **dan masih ada sesi aktif** →
   baru tampilkan **Buat Link Baru**, dengan konfirmasi yang menyebut link
   lama. Order yang semua sesinya dibatalkan tidak menampilkan tombol link.
6. Belum pernah ada link → label **Buat Link Pembayaran**, bukan "Buat Link
   Baru".
7. Panel **"Order tersimpan"** boleh ditutup; link **wajib** tetap tersedia
   di detail/accordion order. Panel itu bukan satu-satunya tempat.

Catatan: filter daftar = **tanggal link dibuat**, bukan tanggal main.
Timestamps `transaction_date`/`expired_date`/`created_at` sudah **WITA**;
jangan konversi ulang. `updated_at` UTC.

## 6. Alur D — Batalkan

### Reservasi manual, satu sesi

```json
POST /bookings/{order_detail_id}/cancel
{ "confirm": true }
```

Respons memuat `payment_link_id` dan `refund_amount`.

- Belum bayar: link lama otomatis `CANCELLED`; buat link baru untuk sesi
  tersisa dengan `amounts` baru (nominal final sesi aktif).
- Sudah bayar: tampilkan `refund_amount`; refund **manual**, jangan otomatis.
- Setelah cancel sukses, **hitung ulang total order** = jumlah nominal final
  sesi yang masih aktif. Jangan memakai `payment_amount` link lama (link itu
  sudah `CANCELLED`).
- Jika semua sesi order dibatalkan, total order = 0 dan order berstatus
  **Dibatalkan**.

### Reservasi manual, satu order

```json
POST /bookings/cancel-order
{ "order_ref": "ORDER-123", "confirm": true }
```

Respons: `cancelled[]`, `failed[]`, `cancelled_count`, `failed_count`,
`refund_total`.

### Order online

- **Tidak ada tombol Batalkan.**
- Pelanggan membatalkan sendiri di aplikasi AYO.
- Dashboard hanya menampilkan status hasil sinkronisasi.

## 7. Kontrak API ringkas

Base URL `https://api.fitcitypadel.com`, header `X-API-Key`.

| Endpoint | Fungsi |
|---|---|
| `POST /bookings` | Buat satu slot |
| `POST /bookings/{order_detail_id}/cancel` | Batalkan satu slot |
| `POST /bookings/cancel-order` | Batalkan beberapa slot satu order |
| `GET /payment-links/recommended-price` | Harga final satu slot |
| `POST /payment-links` | Single link (`amount` wajib) |
| `POST /payment-links/multiple` | Multiple link (`amounts` wajib) |
| `GET /payment-links` | Daftar link (ambil `url`, status) |
| `GET /payment-links/expiry-options` | Pilihan `expired_in` (jam) |

Catatan:

- `expired_in`: ambil pilihan dari `GET /payment-links/expiry-options`; jika
  tidak, pakai `24`.
- **Jangan** memanggil `GET /payment-links/tnc`. TNC tidak dicek dashboard;
  AYO memeriksanya saat create. Bila create gagal karena TNC, tampilkan
  `error.message`.

Bentuk respons yang bisa diandalkan (jangan menebak field lain):

```json
GET /payment-links/recommended-price?reservation_time_id=1295911
{
  "env": "sandbox",
  "reservation_time_id": 1295911,
  "timezone": "Asia/Makassar",
  "field_price": {
    "reservation_time_id": 1295911, "venue_id": 1330, "field_id": 1664,
    "field_name": "Padel #1", "sport_name": "Padel",
    "date": "2026-12-05", "start_time": "20:00:00", "end_time": "21:00:00",
    "price": 150000, "price_before_tax": 150000, "total_tax": 0,
    "is_recurring_schedule": 0, "multi_slot_price": 0, "total_slot": 1
  },
  "add_on_prices": []
}
```

Harga normal slot = `field_price.price` (sudah termasuk pajak). Jangan
menjumlahkan `price_before_tax` + `total_tax`; pakai `price`. Nominal final
(`amount`/`amounts`) default sama dengan harga normal; bila ada diskon internal,
pakai harga setelah diskon.

```json
GET /payment-links/expiry-options
{ "env": "sandbox", "timezone": "Asia/Makassar",
  "options": [ {"id": 6, "name": "1 Jam", "value": 1}, ... ] }
```

Kirim `value` (jam), bukan `id`. Urutan sudah menaik.

Create sukses (single) mengembalikan `saved`, `action`, `duplicate`,
`payment_link_id`, `reservation_time_id`, `amount`, `amount_source`
(`explicit`). Create **tidak** mengembalikan `url`; ambil dari
`GET /payment-links` (rentang **tanggal pembuatan link**, mis. hari ini).

Error penting: `409 slot_taken`, `422 invalid_parameter`,
`422 recommended_price_unavailable`, `403 write_disabled`,
`400 confirm_required`, `409 payment_link_pending`.

Semua error memakai amplop:

```json
{ "error": { "code": "ayo_rejected", "message": "Data jadwal tidak ditemukan" } }
```

- Baca `error.code`; `error.message` hanya untuk ditampilkan.
- `422 ayo_rejected "Data jadwal tidak ditemukan"` dari
  `recommended-price` berarti slot sudah batal/tidak ada di AYO. Jangan
  retry; tandai sesi tidak tersedia dan minta operator membuat booking baru.

## 8. Tampilan yang benar (bahasa operator)

- Hapus input “Harga per sesi (Rp)”, estimasi, dan catatan teknis.
- Di form, ringkasan hanya **Jumlah sesi**.
- **Jangan tampilkan total di form.** Total muncul setelah Simpan, di panel
  hasil bersama payment link.
- Hapus kartu “Harga” dan kalimat teknis tentang harga/total di form.
- Jangan tampilkan harga per sesi.
- Jangan tampilkan istilah teknis `amount`, `amounts`, `payment_link_id`,
  `recommended-price`; nomor link seperti `Link #1951514` boleh.
- **Buat Link Baru** hanya untuk link `FAILED`/`CANCELLED`. Saat `PENDING`,
  tampilkan link + Salin/WA/QR, bukan tombol buat baru.
- Link tetap bisa dibuka dari detail booking walau panel “Order tersimpan”
  sudah ditutup.

## 9. Checklist verifikasi

1. Form tidak menampilkan harga per sesi, estimasi, maupun total.
2. Ringkasan form hanya menampilkan **jumlah sesi**.
3. Harga khusus (mis. Senin) dan harga holiday diterapkan pada total **setelah
   Simpan**.
4. Tidak ada input/ubah harga di form Booking.
5. Panel hasil setelah Simpan menampilkan **total** + payment link.
6. Booking: 5 sesi → 5 baris, `order_ref` sama, `source_ref` unik.
7. Link: `amounts` = nominal final tiap sesi (default harga rekomendasi); total
   = jumlah `amounts`.
8. Kirim Pembayaran: URL bisa disalin, WA, QR.
9. Create sukses dinilai dari `payment_link_id`, bukan `url`.
10. Link yang dibuat **beda tanggal** dari tanggal main tetap ditemukan
    (filter tanggal pembuatan link), dan URL tampil di detail.
11. Link `PENDING` → Salin/WA/QR tampil; **Buat Link Baru tidak tampil**.
    Setelah `FAILED`/`CANCELLED` → Buat Link Baru tampil **hanya bila masih
    ada sesi aktif**; order yang semua sesinya dibatalkan tidak menampilkan
    tombol link.
12. Link tetap tersedia di detail booking setelah panel “Order tersimpan”
    ditutup.
13. Batalkan 1 sesi (belum bayar) → link lama `CANCELLED`, link baru untuk sisa.
14. Batalkan 1 sesi (sudah bayar) → `refund_amount` tampil; tidak auto-refund.
15. Setelah cancel 1 sesi, total order = jumlah harga sesi aktif (bukan
    `payment_amount` link lama).
16. Order online: tanpa tombol kirim/batal; tetap tampil status.
17. Tanggal yang semua booking-nya removed → grid dan daftar aktif kosong;
    toggle riwayat menampilkan yang dibatalkan.
18. Order yang dibatalkan **di luar dashboard** (AYO/AVM) ikut berstatus
    Dibatalkan setelah rekonsiliasi.
19. Tidak ada token AYO / `url` / `random_token` di log.
20. Tidak ada panggilan `GET /payment-links/tnc` dari dashboard.

## 10. Laporan

Kirim: file/fungsi yang diubah, screenshot sebelum/sesudah, contoh
`amount`/`amounts` yang dikirim, dan pertanyaan/hambatan.