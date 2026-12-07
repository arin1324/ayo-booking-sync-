# Prompt Agen Dashboard — Booking: Detail, Payment, Cancel

Dokumen ini **berdiri sendiri**. Fokus: menu **Booking** (tab Booking di halaman
Schedule). Coaching terpisah, jangan dicampur di sini.

## 0. Tujuan

Tab Booking saat ini menampilkan **reservasi manual** dan **order online**.
Tambahkan:

1. **Detail booking** (expandable row atau drawer).
2. **Kirim pembayaran** (buat/ambil link, salin/WA/QR).
3. **Batalkan** (per sesi dan per order).

Layanan `ayo-sync` sudah menyediakan API-nya. Dashboard tidak memanggil AYO
langsung dan tidak menyimpan token AYO.

## 1. Bedakan sumber data

| Sumber | Penanda | Bisa kirim link? | Bisa batalkan? |
|---|---|---|---|
| Reservasi manual | `source = reservation` | Ya | Ya, dari dashboard |
| Order online (aplikasi) | `source = order` | Tidak perlu (ditangani AYO) | **Tidak** — pelanggan AYO membatalkan sendiri di aplikasi AYO |

Tampilkan badge **Manual** / **Online** di baris booking.

> **Order online tidak memiliki tombol Batalkan di dashboard.** Jika pelanggan
> membatalkan di AYO, status cukup tersinkron dan dashboard hanya menampilkan.
> Jangan memanggil endpoint cancel untuk `source=order`.

## 2. Tampilan tab Booking

Kelompokkan per order (`order_ref`), bukan per sesi:

```
[ORDER-123] [Manual]  5 sesi · Rp750.000 · PENDING
   Sesi 1  15:00–16:00  Rp150.000
   Sesi 2  16:00–17:00  Rp150.000
   Sesi 3  17:00–18:00  Rp200.000
   ...
   [Kirim Pembayaran] [Batalkan Order]

[AYO-...] [Online]  1 sesi · Rp150.000 · LUNAS
   Pembayaran ditangani AYO (read-only)
```

- Baris bisa diklik → buka **drawer/expandable detail**.
- Order tanpa `order_ref` (booking satuan) ditampilkan sebagai order 1 sesi.
- Jangan membuat halaman/tab baru; cukup drawer atau accordion.

## 3. Detail booking

Isi drawer/expandable:

```
Detail ORDER-123
Pelanggan: ...
Sumber: Manual
Sesi:
  1. Padel #1 · 2026-12-10 15:00–16:00 · Rp150.000
  2. Padel #1 · 2026-12-10 16:00–17:00 · Rp150.000
  ...
Pembayaran:
  payment_link_id: 1951514
  status: PENDING
  kedaluwarsa: 2026-12-08 00:43 WITA
  [Salin Link] [Kirim WhatsApp] [QR] [Buat Link Baru]
Batalkan:
  [Batalkan Sesi] [Batalkan Order]
```

Untuk **Online**, bagian pembayaran read-only; tombol kirim/batal tidak muncul.

## 4. Kontrak API layanan

Base URL: `https://api.fitcitypadel.com`
Header: `X-API-Key: <kunci layanan>`

### 4.1 Buat single link (1 sesi)

```json
POST /payment-links
{
  "reservation_time_id": 1295935,
  "amount": 150000,
  "expired_in": 24,
  "is_dp": 0,
  "confirm": true
}
```

- **`amount` wajib**.
- `amount` = jumlah yang harus dibayar untuk slot itu.

### 4.2 Buat multiple link (beberapa sesi)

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

- **`amounts` wajib**, satu angka per slot, urut sama dengan
  `reservation_time_ids`; jumlah elemen harus sama; tiap nilai >= 1.
- Total link = jumlah `amounts` (layanan yang menghitung).
- Tidak ada `total_amount` dan tidak ada pembagian rata.
- `amounts` sudah termasuk tambahan (raket/layanan) pada sesi terkait.

### 4.3 Ambil URL & status

`GET /payment-links?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

- Filter = **tanggal link dibuat**, bukan tanggal main.
- Item memuat `payment_link_id`, `amount`, `status`, `expired_date`, `url`,
  `random_token`.
- `url` dipakai untuk Salin/WA/QR; jangan di-log.

### 4.4 Batalkan satu sesi

```json
POST /bookings/{order_detail_id}/cancel
{ "confirm": true }
```

Respons memuat `payment_link_id` dan `refund_amount`.

- Belum bayar: link lama otomatis `CANCELLED`; buat link baru untuk sesi
  tersisa dengan `amounts` baru.
- Sudah bayar: tampilkan `refund_amount`; refund manual. Jangan auto-refund.

### 4.5 Batalkan satu order

```json
POST /bookings/cancel-order
{ "order_ref": "ORDER-123", "confirm": true }
```

Respons: `cancelled[]`, `failed[]`, `cancelled_count`, `failed_count`,
`refund_total`.

## 5. Alur aksi

### Kirim Pembayaran

1. Jika belum ada link → buat (`amount` / `amounts` dari harga sesi).
2. Ambil `url` dari `GET /payment-links` (tanggal link dibuat).
3. Tampilkan:
   - **Salin Link** → clipboard
   - **Kirim WhatsApp** → `wa.me/<nomor>?text=<url>`
   - **QR** → QR dari URL
4. Jika status `PENDING` → tombol **Kirim Ulang**.
5. Jika `FAILED`/`CANCELLED` → tombol **Buat Link Baru**.

### Batalkan Sesi

1. `POST /bookings/{order_detail_id}/cancel`.
2. Jika belum bayar: link lama `CANCELLED`; buat link baru untuk sesi tersisa:
   - hitung ulang `amounts` untuk sesi yang masih aktif,
   - `POST /payment-links/multiple` (atau single jika tersisa 1).
3. Jika sudah bayar: tampilkan `refund_amount`; refund manual.

### Batalkan Order

`POST /bookings/cancel-order` dengan `order_ref`; tampilkan hasil per sesi.

### Order online (aplikasi AYO)

- **Tidak ada tombol Batalkan** di dashboard, baik per sesi maupun per order.
- Pembatalan dilakukan **pelanggan sendiri di aplikasi AYO**.
- Dashboard hanya menampilkan status hasil sinkronisasi (mis. batal).
- Jangan memanggil endpoint cancel untuk `source=order`; AYO akan menolak.

## 6. Data yang perlu disiapkan dashboard

- Daftar booking/order: `order_ref`, `source`, pelanggan, total, status bayar,
  jumlah sesi.
- Detail sesi: `order_detail_id`, lapangan, tanggal, jam, nominal.
- Payment: `payment_link_id`, status, `expired_date`, `amounts`, `url`.
- Jika data ini belum ada di query Booking, ambil dari tabel order/schedule
  dashboard atau dari `GET /schedule`.

## 7. Aturan wajib

1. Jangan memanggil AYO langsung; semua lewat layanan.
2. Jangan simpan/terima token AYO.
3. Jangan log `url`, `random_token`, atau `phone`.
4. Order online (`source=order`) read-only; jangan tampilkan tombol kirim/batal.
5. Satu booking = satu sesi; jangan membuat satu booking rentang beberapa jam.
6. Sandbox lebih dulu; production hanya setelah persetujuan pemilik.

## 8. Checklist verifikasi (sandbox)

1. Tab Booking menampilkan badge Manual/Online.
2. Manual 5 sesi: detail menampilkan 5 sesi + total.
3. Kirim Pembayaran: link dibuat, URL bisa disalin, QR tampil.
4. Single link: tanpa `amount` → `422`; dengan `amount` → berhasil.
5. Multiple link: tanpa `amounts` → `422`; dengan `amounts` → total = jumlah.
6. Batalkan 1 sesi (belum bayar): link lama `CANCELLED`, link baru untuk sisa.
7. Batalkan 1 sesi (sudah bayar): `refund_amount` tampil; tidak auto-refund.
8. Batalkan Order: semua sesi tercatat, `failed[]` kosong.
9. Order online: tombol kirim/batal tidak muncul.
10. Tidak ada token AYO / URL / random_token di log.

## 9. Laporan

Kirim: file/fungsi yang diubah, screenshot/UX singkat, output uji sandbox
(tanpa data pribadi), dan pertanyaan/hambatan.