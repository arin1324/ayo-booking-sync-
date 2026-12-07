# Prompt Agen Dashboard — Nominal Payment Link (`total_amount`)

Dokumen ini **berdiri sendiri**. Tujuannya: memastikan nominal payment link
**sama dengan harga yang ditampilkan ke pelanggan** di dashboard.

## 0. Kontrak layanan

- Base URL: `https://api.fitcitypadel.com`
- Header: `X-API-Key: <kunci layanan>`
- Jangan memanggil AYO langsung; jangan menyimpan token AYO.

### Single link — `POST /payment-links`

Field nominal: **`amount`** (integer, opsional).

```json
{
  "reservation_time_id": 1295935,
  "amount": 150000,
  "expired_in": 24,
  "is_dp": 0,
  "confirm": true
}
```

- Jika `amount` tidak dikirim, layanan memakai harga rekomendasi AYO.
- `amount` = harga yang tampil ke pelanggan (bukan harga AYO kalau berbeda).

### Multiple link — `POST /payment-links/multiple`

Field nominal: **`total_amount`** (integer) atau **`amounts`** (array per slot).
Isi salah satu, jangan keduanya.

```json
{
  "reservation_time_ids": [1295935, 1295936, 1295937, 1295938, 1295939],
  "total_amount": 750000,
  "expired_in": 24,
  "is_dp": 0,
  "payment_link_name": "ORDER-123",
  "source_ref": "ORDER-123-LINK",
  "confirm": true
}
```

- `total_amount` = **jumlah yang harus dibayar pelanggan**, dihitung dashboard.
- Layanan membagi rata ke slot; sisa pembagian diberikan ke slot awal.
  Contoh: `100000` untuk 3 slot → `[33334, 33333, 33333]`.
- `amounts` dipakai bila dashboard ingin pembagian per slot sendiri.
- Jika `total_amount` tidak dikirim, layanan memakai harga rekomendasi AYO.

## 1. Aturan wajib

1. **Selalu kirim nominal** sebesar total yang tampil di dashboard:
   - single: `amount`
   - multiple: `total_amount`
2. Jangan mengandalkan harga rekomendasi AYO bila harga dashboard berbeda.
3. `total_amount` minimal sama dengan jumlah slot (setiap slot minimal 1).
4. `amounts` harus sepanjang `reservation_time_ids`; tiap nilai >= 1.
5. Jangan mengirim `total_amount` dan `amounts` bersamaan.
6. Nominal adalah **rupiah utuh** (integer), bukan string/desimal.

## 2. Respons yang harus disimpan

```json
{
  "saved": true,
  "is_multiple": true,
  "payment_link_id": 1951514,
  "reservation_time_ids": [1295935, 1295936, 1295937],
  "amounts": [250000, 250000, 250000],
  "amount": 750000,
  "amount_source": "explicit",
  "expired_date": "2026-12-08 00:00:00",
  "timezone": "Asia/Makassar",
  "status": "CREATED",
  "total_slots": 3
}
```

- Simpan `payment_link_id` dan `amounts` untuk referensi refund.
- `amount_source`: `explicit` (dashboard mengirim nominal) atau `recommended`.
- `amount` harus sama dengan total yang ditampilkan ke pelanggan.

## 3. Contoh penerapan

### Booking 5 sesi

- Harga tampil per sesi: `150000`
- Total tampil: `750000`

```json
POST /payment-links/multiple
{ "reservation_time_ids": [..5 id..], "total_amount": 750000,
  "expired_in": 24, "confirm": true }
```

### Satu sesi

```json
POST /payment-links
{ "reservation_time_id": 1295935, "amount": 150000,
  "expired_in": 24, "confirm": true }
```

## 4. Checklist uji

1. Buat order 5 sesi dengan total tampil `750000`; pastikan link `amount=750000`.
2. `amounts` pada respons berjumlah `750000`.
3. Ubah salah satu komponen harga (diskon) → `total_amount` ikut berubah dan
   link mengikuti.
4. Link tidak memakai harga rekomendasi AYO saat `total_amount` dikirim.
5. `total_amount` < jumlah slot → `422`.
6. `amounts` jumlahnya tidak sama dengan daftar slot → `422`.
7. Kirim `total_amount` dan `amounts` bersamaan → `422`.
8. Nominal link di `GET /payment-links` sama dengan yang ditampilkan dashboard.
9. Tidak ada token AYO / `url` / `random_token` di log.

## 5. Catatan

- `total_amount`/`amounts` **tidak** dikirim ke AYO oleh dashboard; layanan yang
  meneruskan.
- AYO menerima nominal eksplisit (teruji sandbox `1951513`: 2 slot × 50.000).
- Nominal link boleh berbeda dari `total_price` booking di AYO; keduanya punya
  peran berbeda.