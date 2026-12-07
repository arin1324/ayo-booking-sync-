# Prompt Agen Dashboard — Nominal Payment Link WAJIB (`amount` / `amounts`)

Dokumen ini **berdiri sendiri**. Tujuannya: memastikan nominal payment link
**selalu sama dengan harga yang ditampilkan ke pelanggan**, termasuk tambahan
seperti raket/layanan lain.

## 0. Perubahan kontrak (penting)

- `total_amount` **dihapus**.
- `POST /payment-links` (single): **`amount` wajib**.
- `POST /payment-links/multiple`: **`amounts` wajib** (satu angka per slot).
- Jika tidak diisi → `422 invalid_parameter`; AYO tidak dipanggil.
- Layanan **tidak** lagi memakai harga rekomendasi AYO sebagai fallback.

## 1. Single link — `POST /payment-links`

```json
{
  "reservation_time_id": 1295935,
  "amount": 150000,
  "expired_in": 24,
  "is_dp": 0,
  "note": "opsional",
  "source_ref": "ORDER-123-LINK",
  "confirm": true
}
```

- `amount` = **jumlah yang harus dibayar** untuk satu slot.
- Sudah termasuk tambahan (raket, dll) bila ada.
- Wajib angka rupiah utuh (integer), minimal 1.

## 2. Multiple link — `POST /payment-links/multiple`

```json
{
  "reservation_time_ids": [1295935, 1295936, 1295937, 1295938, 1295939],
  "amounts": [150000, 150000, 200000, 200000, 150000],
  "expired_in": 24,
  "is_dp": 0,
  "payment_link_name": "ORDER-123",
  "source_ref": "ORDER-123-LINK",
  "confirm": true
}
```

- `amounts` = nominal **tiap slot**, urut sama dengan `reservation_time_ids`.
- Jumlah elemen `amounts` harus **sama** dengan jumlah slot.
- Tiap nilai minimal 1.
- Total yang dibayar = **jumlah seluruh `amounts`** (dihitung layanan).
- Tidak ada pembagian rata; tiap slot memakai angkanya sendiri.

Contoh:

| Sesi | Harga | `amounts` |
|---|---|---|
| 1 | 150.000 | 150000 |
| 2 | 150.000 | 150000 |
| 3 | 200.000 | 200000 |
| 4 | 200.000 | 200000 |
| 5 | 150.000 | 150000 |
| **Total** | **850.000** | — |

Jika ada raket Rp20.000 di sesi 3:

```json
"amounts": [150000, 150000, 220000, 200000, 150000]
```

## 3. Respons

```json
{
  "saved": true,
  "is_multiple": true,
  "payment_link_id": 1951514,
  "reservation_time_ids": [1295935, 1295936, 1295937],
  "amounts": [150000, 150000, 200000],
  "amount": 500000,
  "amount_source": "explicit",
  "expired_date": "2026-12-08 00:00:00",
  "timezone": "Asia/Makassar",
  "status": "CREATED",
  "total_slots": 3
}
```

- Simpan `payment_link_id` dan `amounts`.
- `amount` = total; `amounts` = rincian per slot (acuan refund).
- `amount_source` kini selalu `explicit`.

## 4. Alur di dashboard

1. Tentukan harga tiap sesi (lapangan + tambahan).
2. Tampilkan **total** ke pelanggan.
3. Buat booking satu per sesi (`POST /bookings`, `order_ref` sama, `source_ref` unik).
4. Kumpulkan `order_detail_id` tiap sesi.
5. Panggil `POST /payment-links/multiple` dengan `amounts` per sesi.
6. Simpan `payment_link_id` + `amounts`; tampilkan link/QR.

## 5. Checklist uji

1. Single: tanpa `amount` → `422`; dengan `amount` → link sesuai.
2. Multiple: tanpa `amounts` → `422`.
3. `amounts` kurang/lebih dari jumlah slot → `422`.
4. `amounts` berisi 0/negatif → `422`.
5. Total link = jumlah `amounts`.
6. Harga sesi berbeda → link per slot mengikuti `amounts`, bukan dibagi rata.
7. Tambahan raket/layanan masuk ke `amounts` sesi terkait.
8. Respons `amounts` sama dengan yang dikirim.
9. `amount` link di `GET /payment-links` sama dengan total yang tampil.
10. Tidak ada token AYO / `url` / `random_token` di log.

## 6. Catatan

- `amount`/`amounts` **tidak** dikirim langsung ke AYO oleh dashboard; layanan
  yang meneruskan.
- AYO menerima nominal eksplisit (teruji sandbox `1951513`).
- Nominal link boleh berbeda dari `total_price` booking di AYO.