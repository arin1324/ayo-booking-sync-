# Prompt Agen Dashboard — Order multi-sesi + Payment Link (7 Des 2026)

Untuk agen dashboard. Layanan `ayo-sync` sudah menyediakan pembuatan **single**
dan **multiple payment link**, `order_ref`, `cancel-order`, dan `refund_amount`.
Tugas dashboard: mengalirkannya untuk order beberapa sesi.

## 0. Kontrak baru dari layanan

| Endpoint | Fungsi |
|---|---|
| `POST /bookings` | Buat satu slot; terima `order_ref` opsional |
| `POST /bookings/cancel-order` | Batalkan beberapa slot satu order |
| `POST /bookings/{order_detail_id}/cancel` | Batalkan satu slot; kembalikan `refund_amount` |
| `POST /payment-links` | Buat single link (1 slot) |
| `POST /payment-links/multiple` | Buat satu link untuk 2–20 slot |
| `GET /payment-links` | Daftar link; filter tanggal **pembuatan link** |

Rujukan lengkap: `docs/API_SERVICE.md` §5.2–§5.5 dan
`docs/INSTRUKSI_AGEN_DASHBOARD.md` §11.

## 1. Aturan wajib

1. **Jangan panggil AYO langsung.** Semua lewat layanan dengan `X-API-Key`.
2. **Jangan simpan/terima** `mobile_token`, `api_token`, atau `private_key`.
3. **Jangan log** `url`, `random_token`, atau `phone`; `phone` hanya bila
   `AYO_EXPOSE_CUSTOMER_CONTACT=true`.
4. Timestamp `transaction_date`/`expired_date`/`created_at` dari layanan sudah
   **WITA**. `updated_at` UTC. Jangan menambah 1 jam lagi.
5. Sandbox lebih dulu. Production hanya setelah disetujui pemilik.

## 2. Buat order beberapa sesi

Satu `POST /bookings` = satu sesi (durasi harus sama dengan
`session_duration`; rentang 5 jam ditolak `422`).

```
POST /bookings  { ..., "order_ref":"ORDER-123", "source_ref":"ORDER-123-S1" }
POST /bookings  { ..., "order_ref":"ORDER-123", "source_ref":"ORDER-123-S2" }
... (satu per sesi)
```

- `order_ref` sama untuk semua sesi (lokal; tidak dikirim ke AYO).
- `source_ref` **unik per slot**. Jangan pakai satu `source_ref` untuk semua
  request (slot berikutnya mengembalikan `duplicate: true`).
- Simpan `order_detail_id` tiap sesi. Untuk payment, nilainya =
  `reservation_time_id`.

## 3. Buat satu pembayaran untuk semua sesi

```
POST /payment-links/multiple
{
  "reservation_time_ids": [<order_detail_id sesi 1..N>],
  "expired_in": 24,
  "is_dp": 0,
  "payment_link_name": "ORDER-123",
  "source_ref": "ORDER-123-LINK",
  "confirm": true
}
```

- Satu link untuk semua sesi; pelanggan bayar sekali.
- `409 payment_link_pending` = salah satu slot masih punya link PENDING.
- Simpan `payment_link_id` di order dashboard.

## 4. Baca status

- `GET /payment-links?start_date=&end_date=` memfilter berdasarkan **tanggal
  link dibuat**, bukan tanggal main. Untuk order baru, pakai hari ini.
- Status: `CREATED` (lokal), lalu `PENDING`, `FAILED`, atau `CANCELLED` dari AYO.
- Sinkronkan status lokal dari daftar; jangan menganggap `PENDING` satu-satunya.

## 5. Cancel

**Belum bayar, cancel sebagian:**
1. `POST /bookings/{order_detail_id}/cancel` untuk slot yang dibatalkan.
2. Link lama otomatis menjadi `CANCELLED` (seluruh paket).
3. Buat link baru untuk sesi tersisa: `POST /payment-links/multiple`
   (atau `POST /payment-links` bila tersisa satu slot).

**Sudah bayar, cancel sebagian (ditunda):**
1. Cancel slot seperti biasa.
2. Respons memuat `refund_amount` (nominal slot). Tampilkan ke admin.
3. Refund **manual**; jangan otomatis mengubah link.

**Cancel semua slot satu order:**

```
POST /bookings/cancel-order
{ "order_ref": "ORDER-123", "confirm": true }
```

## 6. Verifikasi wajib (sandbox)

1. Order 5 sesi → 5 baris booking, `order_ref` sama, `source_ref` unik.
2. Satu multiple link → `is_multiple: 1`, `total_slots: 5`.
3. Cancel 1 slot (belum bayar) → link lama `CANCELLED` + link baru untuk 4 slot.
4. Cancel 1 slot (sudah bayar) → tampilkan `refund_amount`; tidak auto-refund.
5. Tidak ada `mobile_token` di dashboard; tidak ada `url`/`random_token` di log.
6. Rentang 5 jam ditolak `422`; lima request satu jam diterima.

## 7. Yang dilaporkan

- Perubahan kode (file/fungsi) dan alur yang dipakai.
- Output uji sandbox (booking, link, cancel, link baru) tanpa data pribadi.
- Pertanyaan/hambatan.
