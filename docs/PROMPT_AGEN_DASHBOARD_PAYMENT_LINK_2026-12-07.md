# Prompt Agen Dashboard — Order multi-sesi + Payment Link (7 Des 2026)

Dokumen ini **berdiri sendiri**. Semua kontrak yang dibutuhkan ada di sini;
tidak perlu membaca file lain. Dashboard **tidak** boleh memanggil AYO langsung
dan **tidak** menyimpan token AYO.

## 0. Layanan yang dipanggil

- Layanan: `ayo-sync` (server terpisah), base URL `https://api.fitcitypadel.com`.
- Auth: header `X-API-Key: <kunci layanan>` (dari konfigurasi dashboard).
- **Jangan** pakai `mobile_token`/`api_token`/`private_key` AYO di dashboard.
- Mode sandbox/production ditentukan layanan; cek `GET /meta` → `env`.

## 1. Booking beberapa sesi (satu request per sesi)

`POST /bookings` = **satu slot**. Durasi harus sama dengan `session_duration`
lapangan (mis. 60 menit). Rentang 5 jam (15:00–20:00) ditolak `422`.

```json
{
  "field_id": 1686,
  "date": "2026-12-10",
  "start_time": "15:00",
  "end_time": "16:00",
  "total_price": 250000,
  "user": { "name": "Nama Pemesan", "phone": "0812..." },
  "order_ref": "ORDER-123",
  "source_ref": "ORDER-123-S1",
  "confirm": true
}
```

Aturan:

- Untuk 5 sesi: kirim **5 request**, satu per jam (15–16, 16–17, …).
- `order_ref` **sama** untuk semua sesi (lokal; tidak dikirim ke AYO).
- `source_ref` **unik per slot**. Kalau sama, slot berikutnya `duplicate: true`.
- Simpan `order_detail_id` tiap sesi; itu = `reservation_time_id` untuk payment.

Respons `200`:

```json
{
  "saved": true, "action": "created",
  "order_detail_id": 1295935, "booking_id": "MN/...",
  "field_id": 1686, "date": "2026-12-10",
  "start_time": "15:00", "end_time": "16:00",
  "status": "SUCCESS", "order_ref": "ORDER-123",
  "duplicate": false, "refreshed": true
}
```

Error penting: `409 slot_taken` (bentrok), `422 invalid_parameter` (durasi
bukan `session_duration`), `403 write_disabled`, `400 confirm_required`,
`422 ayo_rejected`.

## 2. Buat satu pembayaran untuk semua sesi

### `POST /payment-links/multiple`

```json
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

- `reservation_time_ids` 2–20 slot, tidak boleh duplikat.
- Satu link mencakup semua sesi; pelanggan bayar sekali.
- **`amounts` wajib**: nominal tiap slot, urut sama dengan `reservation_time_ids`.
  Jumlah elemen harus sama dengan jumlah slot; tiap nilai >= 1.
- Total link = jumlah seluruh `amounts` (layanan yang menghitung).
- Sudah termasuk tambahan (raket/layanan) pada sesi terkait.
- `total_amount` **tidak ada**; tidak ada pembagian rata.
- AYO menerima nominal ≠ harga rekomendasi (teruji sandbox `1951513`).

Respons `200`:

```json
{
  "saved": true, "action": "created", "duplicate": false,
  "is_multiple": true,
  "payment_link_id": 1951511,
  "reservation_time_ids": [1295935, 1295936, 1295937],
  "amounts": [150000, 150000, 200000],
  "amount": 500000, "amount_source": "explicit",
  "expired_in": 24, "expired_date": "2026-12-08 00:43:59",
  "timezone": "Asia/Makassar",
  "payment_link_type": "Hanya Jadwal Ini", "status": "CREATED",
  "source_ref": "ORDER-123-LINK", "total_slots": 3,
  "message": "Berhasil membuat link pembayaran"
}
```

- `409 payment_link_pending` = salah satu slot masih punya link belum lunas.
- Simpan `payment_link_id` di order dashboard.

### `POST /payment-links` (bila hanya 1 sesi)

```json
{ "reservation_time_id": 1295935, "amount": 150000, "expired_in": 24,
  "is_dp": 0, "note": "opsional", "source_ref": "ORDER-123-LINK",
  "confirm": true }
```

- `amount` wajib: jumlah yang harus dibayar untuk slot itu.

## 3. Baca daftar & status

`GET /payment-links?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

- Filter `start_date`/`end_date` = **tanggal link dibuat**, bukan tanggal main.
- Item memuat: `payment_link_id`, `amount`, `status`, `is_multiple`,
  `total_slots`, `total_fields`, `transaction_date`, `expired_date`,
  `created_at`, `updated_at`, `url`, `random_token`, dan `phone` (bila
  diizinkan).
- **Zona waktu:** `transaction_date`, `expired_date`, `created_at` sudah
  **WITA**. `updated_at` UTC. Jangan menambah 1 jam lagi.
- Status link: `CREATED` (lokal setelah create) → `PENDING` → bisa `FAILED`
  (kedaluwarsa) atau `CANCELLED` (ada slot dibatalkan).
- `url`/`random_token` hanya untuk dikirim ke pelanggan; **jangan di-log**.

## 4. Cancel

### Belum bayar, cancel sebagian

1. `POST /bookings/{order_detail_id}/cancel`:

```json
{ "confirm": true }
```

Respons memuat `payment_link_id` dan `refund_amount`:

```json
{ "saved": true, "action": "cancelled",
  "order_detail_id": 1295936, "booking_id": "MN/...",
  "payment_link_id": 1951511, "refund_amount": 200000,
  "message": "Reservation time cancelled successfully", "refreshed": true }
```

2. Membatalkan **satu** slot membuat **seluruh** multiple link menjadi
   `CANCELLED` (bukan berkurang sebagian).
3. Buat link baru untuk sesi tersisa: `POST /payment-links/multiple` (atau
   `POST /payment-links` bila tersisa satu slot). Boleh langsung; tidak perlu
   menunggu kedaluwarsa.

### Sudah bayar, cancel sebagian (ditunda)

1. Cancel slot seperti di atas.
2. Tampilkan `refund_amount` ke admin.
3. Refund **manual**; jangan otomatis mengubah/membatalkan link.

### Cancel semua slot satu order

```json
POST /bookings/cancel-order
{ "order_ref": "ORDER-123", "confirm": true }
```

Respons: `cancelled[]` (dengan `refund_amount`), `failed[]`,
`cancelled_count`, `failed_count`, `refund_total`.

## 5. Aturan wajib dashboard

1. Semua lewat layanan (`X-API-Key`); **jangan** panggil AYO langsung.
2. Jangan simpan/terima token AYO.
3. Jangan log `url`, `random_token`, atau `phone`.
4. Satu booking = satu sesi; durasi = `session_duration`.
5. `source_ref` unik per slot; `order_ref` sama per order.
6. Sandbox lebih dulu; production hanya setelah persetujuan pemilik.

## 6. Checklist verifikasi (sandbox)

1. Buat order 5 sesi → 5 baris booking, `order_ref` sama, `source_ref` unik.
2. Satu `POST /payment-links/multiple` → `is_multiple: 1`, `total_slots: 5`.
3. Cancel 1 slot (belum bayar) → link lama `CANCELLED`, link baru untuk 4 slot.
4. Cancel 1 slot (sudah bayar) → tampilkan `refund_amount`; tidak auto-refund.
5. Rentang 5 jam ditolak `422`; lima request satu jam diterima.
6. Single tanpa `amount` → `422`; multiple tanpa `amounts` → `422`.
7. `amounts` sama dengan total yang tampil; harga beda per sesi tidak dibagi rata.
8. Tidak ada `mobile_token` di dashboard; tidak ada `url`/`random_token` di log.

## 7. Laporan

Kirim: perubahan kode (file/fungsi), output uji sandbox (tanpa data pribadi),
dan pertanyaan/hambatan.
