# Dokumentasi API Payment Link — Venue Owner (AYO)

> **Aturan integrasi proyek ini (wajib):** dashboard/aplikasi pemilik **tidak
> boleh** memanggil endpoint AYO di dokumen ini secara langsung. Semua akses
> payment link harus lewat REST API layanan `ayo-sync`. Token AYO
> (`mobile_token`) tidak boleh diberikan ke dashboard/browser. Dokumen ini
> hanya rujukan internal untuk implementasi layanan. Tahap awal hanya **single
> payment link**; multiple link belum diizinkan.

Dokumen ini merangkum endpoint modul **Payment Link** pada sisi *Venue Owner* untuk kebutuhan integrasi **API Agen**. Seluruh informasi diturunkan dari contoh request/response yang tersedia. Bagian yang bersifat **inferensi** (bukan fakta pasti dari sampel) ditandai dengan label `(inferensi)`.

> **Zona waktu (temuan 6 Des 2026):** `created_at`, `transaction_date`, dan
> `expired_date` pada respons payment link dikirim dalam **WIB
> (Asia/Jakarta)**, sedangkan `updated_at` dalam UTC. Layanan `ayo-sync`
> mengonversi field lokal ke **WITA** (`AYO_TZ`) sebelum meneruskannya ke
> dashboard.

---

## 1. Informasi Umum

| Item | Nilai |
|---|---|
| Base URL (Beta/Dev) | `https://beta-1.ayodev.xyz` |
| Prefix API | `/api/v2/venue-owner` |
| Format respons | JSON |
| Autentikasi | `mobile_token` (query string pada GET, field payload pada POST) |
| Contoh `venue_id` | `1330` |
| Bahasa pesan | Indonesia |

### 1.1 Struktur Respons Standar

Semua endpoint mengembalikan envelope yang sama:

```json
{
  "error": false,
  "message": "Berhasil mengambil data",
  "data": {},
  "status_code": 200,
  "signature": null
}
```

| Field | Tipe | Keterangan |
|---|---|---|
| `error` | boolean | `true` bila request gagal secara bisnis/validasi |
| `message` | string | Pesan untuk ditampilkan/di-log (Bahasa Indonesia) |
| `data` | object / array / number / null | Isi hasil; `null` saat error |
| `status_code` | integer | Kode status logis (200, 403, dst.) |
| `signature` | string / null | Pada sampel selalu `null` |

> **Catatan untuk Agen:** selalu cek `error` **dan** `status_code`, jangan hanya mengandalkan HTTP status.

### 1.2 Autentikasi

- Token dikirim sebagai `mobile_token`.
- Pada **GET**: sebagai query parameter `?mobile_token={token}`.
- Pada **POST**: sebagai field di body payload (`"mobile_token": "token"`).
- Jangan menulis token asli ke log atau dokumen.

### 1.3 Parameter `signature`

Endpoint POST memiliki query `?signature=` dengan **nilai kosong** pada sampel. Agen sebaiknya tetap mengirimkannya persis seperti itu (`?signature=`) sampai ada informasi bahwa nilainya harus diisi. `(inferensi)`

---

## 2. Alur Kerja (Flow)

```
[Buka daftar payment link]            GET  /payment-links
        │
        ▼
[Klik "Create Payment Link"]          GET  /venue-payment-link/check-tnc
        │   (data = 1 → TnC sudah disetujui)
        ▼
[Ambil harga rekomendasi per jadwal]  GET  /reservation-payment/get-recommended-price
[Ambil opsi masa berlaku]             GET  /payment-expiry-time
        │
        ├── 1 jadwal  ───────────────► POST /reservation-payment/single-payment-link
        └── >1 jadwal ───────────────► POST /reservation-payment/multiple-payment-link
        │
        ▼
[Refresh daftar]                      GET  /payment-links
```

---

## 3. Ringkasan Endpoint

| # | Nama | Method | Path |
|---|---|---|---|
| 1 | Daftar Payment Link | GET | `/payment-links` |
| 2 | Harga Rekomendasi | GET | `/reservation-payment/get-recommended-price` |
| 3 | Opsi Masa Berlaku | GET | `/payment-expiry-time` |
| 4 | Cek TnC | GET | `/venue-payment-link/check-tnc` |
| 5 | Buat Payment Link (Single) | POST | `/reservation-payment/single-payment-link` |
| 6 | Buat Payment Link (Multiple) | POST | `/reservation-payment/multiple-payment-link` |

---

## 4. Detail Endpoint

### 4.1 Daftar Payment Link

Mengambil daftar payment link milik sebuah venue, dengan filter status dan rentang tanggal.

**Request**

```
GET /api/v2/venue-owner/payment-links
```

**Query Parameters**

| Parameter | Wajib | Tipe | Contoh | Keterangan |
|---|---|---|---|---|
| `mobile_token` | Ya | string | `{token}` | Token autentikasi |
| `venue_id` | Ya | integer | `1330` | ID venue |
| `start_from` | Ya | integer | `0` | Offset paginasi |
| `limit` | Ya | integer | `10` | Jumlah data per halaman |
| `status` | Ya | string | `all` | Filter status. Nilai pada sampel: `all`. Nilai lain yang terlihat di data: `PENDING` `(inferensi untuk filter)` |
| `is_recurring_schedule` | Ya | 0/1 | `0` | `0` = jadwal biasa, `1` = jadwal berulang |
| `start_date` | Ya | date `YYYY-MM-DD` | `2026-12-05` | Awal rentang tanggal |
| `end_date` | Ya | date `YYYY-MM-DD` | `2026-12-05` | Akhir rentang tanggal |

**Contoh Request**

```
GET https://beta-1.ayodev.xyz/api/v2/venue-owner/payment-links?mobile_token={token}&venue_id=1330&start_from=0&limit=10&status=all&is_recurring_schedule=0&start_date=2026-12-05&end_date=2026-12-05
```

**Respons Sukses (dipersingkat)**

```json
{
  "error": false,
  "message": "Berhasil mengambil data",
  "data": [
    {
      "id": 1951499,
      "transaction_number": "AVMDEV2612050000002",
      "amount": 150000,
      "status": "PENDING",
      "transaction_date": "2026-12-05 15:48:48",
      "expired_date": "2026-12-06 15:48:48",
      "note": "ERERE",
      "payment_name": "ewewe",
      "is_dp": 0,
      "total_fields": 1,
      "total_slots": 1,
      "venue_id": 1330
    }
  ],
  "status_code": 200,
  "signature": null
}
```

**Kamus Field Item `data[]`**

*Identitas & status*

| Field | Tipe | Keterangan |
|---|---|---|
| `id` | integer | ID payment link (sama dengan `payment_link_id` saat pembuatan) |
| `transaction_number` | string | Nomor transaksi, mis. `AVMDEV2612050000002` |
| `status` | string | Status link, mis. `PENDING` |
| `transaction_status` | string | Status dari gateway (kosong bila belum dibayar) |
| `fraud_status` | string | Status fraud dari gateway |
| `random_token` | string | Token unik link, format `{transaction_number}-{random}`; bersifat sensitif |
| `url` | string | URL pembayaran (kosong pada sampel) |

> **Catatan lapangan (sandbox 6 Des 2026):** setelah `expired_date`
> terlewati, `status` dapat berubah dari `PENDING` menjadi `FAILED`.
> Reservasi tidak otomatis dibatalkan; slot tetap aktif.

*Nominal & pajak*

| Field | Tipe | Keterangan |
|---|---|---|
| `amount` | integer | Nominal tagihan (Rupiah) |
| `amount_before_tax` | string (decimal) | Nominal sebelum pajak |
| `tax_amount`, `total_tax` | string (decimal) | Nilai pajak |
| `venue_tax_id` | integer / null | ID pajak venue |
| `venue_tax_rate` | string (decimal) | Persentase pajak |
| `tax_type_code` | string / null | Kode jenis pajak |
| `discount_amount` | integer | Diskon |
| `ayo_service_amount` | integer | Biaya layanan AYO |
| `ayo_discount_amount` | integer | Diskon dari AYO |
| `payment_service_charge_amount` | integer | Biaya layanan pembayaran |

*Biaya / fee*

| Field | Tipe | Keterangan |
|---|---|---|
| `fee_deduction_id` | integer | ID aturan potongan fee |
| `fee_before_deduction` | string (decimal) | Fee sebelum potongan |
| `fee_deduction_amount` | string (decimal) | Nilai potongan fee |
| `fee_charged_amount` | string / null | Fee yang dibebankan |
| `ayo_fee_waived_amount` | string (decimal) | Fee AYO yang dibebaskan |
| `payment_gateway_actual_fee` | any / null | Fee aktual gateway |
| `fee_income_ayo` | any / null | Pendapatan fee AYO |
| `payment_gateway_fee_transfer` | integer | Flag transfer fee gateway |

*Pembayaran / gateway*

| Field | Tipe | Keterangan |
|---|---|---|
| `payment_method`, `payment_method_id` | string / integer | Metode pembayaran (kosong/0 sebelum dibayar) |
| `payment_gateway` | string / null | Gateway yang dipakai |
| `xendit_payment_method_id` | integer / null | ID metode Xendit |
| `doku_reference_no` | string / null | Nomor referensi DOKU |
| `transaction_code`, `transaction_code_prefix` | string / null | Kode transaksi |
| `is_payment_transferred` | 0/1 | Apakah dana sudah ditransfer ke venue |

*Atribut bisnis*

| Field | Tipe | Keterangan |
|---|---|---|
| `payment_name` | string | Nama payment link (input pengguna) |
| `note` | string | Catatan |
| `is_dp` | 0/1 | `1` = pembayaran DP (uang muka) |
| `is_multiple` | 0/1 | `1` = link mencakup banyak jadwal |
| `is_recurring_schedule` | 0/1 | Jadwal berulang |
| `is_new_version` | 0/1 | Versi payment link baru |
| `is_add_on_only` | 0/1 | Hanya add-on (tanpa lapangan) |
| `is_pending_cancel` | 0/1 | Sedang menunggu pembatalan |
| `total_fields` | integer | Jumlah lapangan |
| `total_slots` | integer | Jumlah slot |
| `phone` | string / null | Nomor telepon pelanggan |
| `additional_info` | any / null | Info tambahan |

*Waktu & audit*

| Field | Tipe | Keterangan |
|---|---|---|
| `transaction_date` | datetime | Waktu pembuatan (format `YYYY-MM-DD HH:mm:ss`, zona WIB) `(inferensi zona)` |
| `expired_date` | datetime | Batas kedaluwarsa |
| `created_at`, `updated_at` | string | `updated_at` berformat ISO UTC (`...Z`), sedangkan `created_at` berformat lokal — **format tidak seragam** |
| `deleted_at` | string / null | Soft delete |
| `created_by`, `updated_by`, `deleted_by` | integer | ID user pelaku (`0` = belum ada) |
| `venue_id` | integer | ID venue |

> **Catatan:** `expired_date` konsisten dengan `transaction_date + expired_in` jam. Contoh: 15:28:30 + 12 jam = 03:28:30 hari berikutnya.

---

### 4.2 Harga Rekomendasi

Mengambil harga lapangan (dan add-on) untuk sebuah slot reservasi, dipakai untuk mengisi nominal default saat membuat payment link.

**Request**

```
GET /api/v2/venue-owner/reservation-payment/get-recommended-price
```

**Query Parameters**

| Parameter | Wajib | Tipe | Contoh | Keterangan |
|---|---|---|---|---|
| `mobile_token` | Ya | string | `{token}` | Token autentikasi |
| `venue_id` | Ya | integer | `1330` | ID venue |
| `reservation_time_id` | Ya | integer | `1295911` | ID slot waktu reservasi |
| `is_recurring_schedule` | Ya | 0/1 | `0` | Jadwal berulang atau tidak |
| `payment_link_type` | Tidak | string | *(kosong)* | Jenis link, mis. `Hanya Jadwal Ini`. Kosong pada sampel |

**Respons Sukses**

```json
{
  "error": false,
  "message": "Recommended price succesfully fetched",
  "data": {
    "field_price": {
      "reservation_time_id": 1295911,
      "venue_id": 1330,
      "field_id": 1664,
      "field_name": "Padel #1",
      "sport_name": "Padel",
      "date": "2026-12-05",
      "start_time": "20:00:00",
      "end_time": "21:00:00",
      "price": 150000,
      "price_before_tax": 150000,
      "venue_tax_id": null,
      "venue_tax_rate": "0",
      "tax_type_code": null,
      "total_tax": 0,
      "is_recurring_schedule": 0,
      "multi_slot_price": 0,
      "total_slot": 1,
      "start_date_period": "2026-12-05",
      "end_date_period": "2026-12-05"
    },
    "add_on_prices": []
  },
  "status_code": 200
}
```

**Kamus Field `data.field_price`**

| Field | Tipe | Keterangan |
|---|---|---|
| `reservation_time_id` | integer | ID slot reservasi |
| `venue_id` | integer | ID venue |
| `field_id` | integer | ID lapangan (dipakai di endpoint multiple) |
| `field_name` | string | Nama lapangan |
| `sport_name` | string | Cabang olahraga |
| `date` | date | Tanggal main |
| `start_time`, `end_time` | time | Jam mulai/selesai |
| `price` | integer | Harga (termasuk pajak) |
| `price_before_tax` | integer | Harga sebelum pajak |
| `venue_tax_id`, `venue_tax_rate`, `tax_type_code`, `total_tax` | – | Informasi pajak |
| `is_recurring_schedule` | 0/1 | Jadwal berulang |
| `multi_slot_price` | integer | Harga gabungan multi-slot |
| `total_slot` | integer | Jumlah slot |
| `start_date_period`, `end_date_period` | date | Periode (relevan untuk jadwal berulang) |

`data.add_on_prices` berupa array layanan tambahan (kosong pada sampel; struktur item tidak tersedia).

---

### 4.3 Opsi Masa Berlaku (Expiry Time)

Mengambil daftar pilihan durasi kedaluwarsa link. Nilai `value` (dalam **jam**) dipakai sebagai `expired_in` saat membuat link.

**Request**

```
GET /api/v2/venue-owner/payment-expiry-time?mobile_token={token}
```

**Respons Sukses**

| `id` | `name` | `value` (jam) |
|---|---|---|
| 6 | 1 Jam | 1 |
| 1 | 12 Jam | 12 |
| 2 | 24 Jam | 24 |
| 3 | 3 Hari | 72 |
| 4 | 7 Hari | 168 |
| 5 | 30 Hari | 720 |

> **Catatan:** urutan array dari server tidak terurut berdasarkan durasi (opsi "1 Jam" berada di akhir). Agen sebaiknya mengurutkan sendiri berdasarkan `value` bila ditampilkan ke pengguna. Kirim `value`, **bukan** `id`, ke `expired_in`.

---

### 4.4 Cek Syarat & Ketentuan (TnC)

Dipanggil saat pengguna menekan **Create Payment Link**, untuk memastikan venue sudah menyetujui TnC fitur payment link.

**Request**

```
GET /api/v2/venue-owner/venue-payment-link/check-tnc?mobile_token={token}&venue_id=1330
```

> Pada sampel, dokumen menuliskan `#Payload` berisi `mobile_token` dan `venue_id`, namun endpoint dipanggil sebagai GET dengan query string. Gunakan query string.

| Parameter | Wajib | Tipe | Keterangan |
|---|---|---|---|
| `mobile_token` | Ya | string | Token autentikasi |
| `venue_id` | Ya | integer | ID venue |

**Respons Sukses**

```json
{
  "error": false,
  "message": "Berhasil mengambil Data",
  "data": 1,
  "status_code": 200,
  "signature": null
}
```

| `data` | Arti `(inferensi)` |
|---|---|
| `1` | TnC sudah disetujui — lanjut ke form pembuatan link |
| `0` | TnC belum disetujui — tampilkan/minta persetujuan TnC dahulu |

---

### 4.5 Buat Payment Link — Single (satu jadwal)

Membuat payment link untuk **satu** slot reservasi.

**Request**

```
POST /api/v2/venue-owner/reservation-payment/single-payment-link?signature=
```

**Payload**

| Field | Wajib | Tipe | Contoh | Keterangan |
|---|---|---|---|---|
| `mobile_token` | Ya | string | `token` | Token autentikasi |
| `venue_id` | Ya | integer | `1330` | ID venue |
| `reservation_time_id` | Ya | integer | `1295911` | ID slot reservasi |
| `amount` | Ya | integer | `150000` | Nominal tagihan (Rupiah). Default dari `price` pada harga rekomendasi, dapat diubah |
| `expired_in` | Ya | integer | `24` | Masa berlaku dalam **jam** (lihat 4.3) |
| `is_dp` | Ya | 0/1 | `0` | `1` jika nominal adalah DP |
| `note` | Tidak | string | `"ERERE"` | Catatan |
| `payment_link_type` | Ya | string | `"Hanya jadwal ini"` | Cakupan link (lihat 6.2) |

> Format body (JSON vs form-data) tidak dinyatakan secara eksplisit pada sampel. Untuk endpoint multiple, body berupa JSON; gunakan JSON juga di sini kecuali server menolak. `(inferensi)`

**Contoh Body**

```json
{
  "mobile_token": "token",
  "venue_id": 1330,
  "reservation_time_id": 1295911,
  "amount": 150000,
  "expired_in": 24,
  "is_dp": 0,
  "note": "ERERE",
  "payment_link_type": "Hanya jadwal ini"
}
```

**Respons Sukses**

```json
{
  "error": false,
  "message": "Berhasil membuat link pembayaran",
  "data": {
    "venue_id": 1330,
    "payment_link_id": 1951499,
    "expired_date": "2026-12-06 15:48:48"
  },
  "status_code": 200,
  "signature": null
}
```

| Field `data` | Tipe | Keterangan |
|---|---|---|
| `venue_id` | integer | ID venue |
| `payment_link_id` | integer | ID link baru (= `id` di daftar payment link) |
| `expired_date` | datetime | Waktu kedaluwarsa hasil perhitungan server |

> Respons **tidak** mengembalikan URL/`random_token`. Untuk mendapatkan data lengkap, panggil ulang Daftar Payment Link (4.1).

---

### 4.6 Buat Payment Link — Multiple (banyak jadwal)

Membuat **satu** payment link yang mencakup beberapa slot reservasi sekaligus.

**Request**

```
POST /api/v2/venue-owner/reservation-payment/multiple-payment-link?signature=
```

**Payload (JSON)**

| Field | Wajib | Tipe | Keterangan |
|---|---|---|---|
| `mobile_token` | Ya | string | Token autentikasi |
| `venue_id` | Ya | integer | ID venue |
| `payment_link_name` | Ya | string | Nama payment link |
| `expired_in` | Ya | integer | Masa berlaku dalam jam |
| `is_dp` | Ya | 0/1 | Apakah pembayaran DP |
| `reservations` | Ya | array | Daftar jadwal yang disertakan (minimal 2 `(inferensi)`) |

**Objek `reservations[]`**

| Field | Wajib | Tipe | Keterangan |
|---|---|---|---|
| `reservation_time_id` | Ya | integer | ID slot reservasi |
| `reservation_id` | Ya | integer | ID reservasi induk |
| `payment_link_type` | Ya | string | Cakupan link, mis. `"Hanya Jadwal Ini"` |
| `additional_services` | Ya | array | Layanan tambahan (boleh `[]`) |
| `amount` | Ya | integer | Nominal slot ini |
| `field_id` | Ya | integer | ID lapangan (dari harga rekomendasi) |
| `field_price` | Ya | integer | Harga lapangan |
| `total_tax` | Ya | integer | Total pajak slot ini |

**Contoh Body**

```json
{
  "expired_in": 24,
  "is_dp": 0,
  "mobile_token": "token",
  "payment_link_name": "rttrtrtrt",
  "venue_id": 1330,
  "reservations": [
    {
      "reservation_time_id": 1295911,
      "reservation_id": 47045,
      "payment_link_type": "Hanya Jadwal Ini",
      "additional_services": [],
      "amount": 150000,
      "field_id": 1664,
      "field_price": 150000,
      "total_tax": 0
    },
    {
      "reservation_time_id": 1295896,
      "reservation_id": 47029,
      "payment_link_type": "Hanya Jadwal Ini",
      "additional_services": [],
      "amount": 200000,
      "field_id": 1686,
      "field_price": 200000,
      "total_tax": 0
    }
  ]
}
```

**Respons Error (sampel)**

```json
{
  "error": true,
  "message": "Masih terdapat payment link yang belum dilunasi!",
  "data": null,
  "status_code": 403,
  "signature": null
}
```

Artinya: salah satu (atau lebih) jadwal pada `reservations` sudah memiliki payment link berstatus belum lunas (mis. `PENDING`), sehingga link baru ditolak. Pada sampel, slot `1295911` memang sudah punya link PENDING dari pembuatan single sebelumnya (`1951499`).

> **Catatan lapangan (6 Des 2026, sandbox):** pesan bisa berbeda, mis.
> `"Terdapat pembayaran jadwal reservasi yang masih pending."` dengan
> `status_code: 403`. Layanan memetakan kedua bentuk pesan ke
> `409 payment_link_pending`.

**Rekomendasi penanganan oleh Agen:** sebelum membuat link, cek daftar payment link (4.1) untuk jadwal terkait; bila ada link PENDING, tawarkan untuk memakai link tersebut atau menunggu/membatalkannya.

> Respons sukses endpoint ini **tidak tersedia** pada sampel. Asumsikan strukturnya serupa dengan single (`payment_link_id`, `expired_date`) namun belum terverifikasi. `(inferensi)`

---

## 5. Kode Status & Penanganan Error

| `status_code` | `error` | Arti | Tindakan Agen |
|---|---|---|---|
| 200 | false | Berhasil | Lanjutkan |
| 403 | true | Ditolak oleh aturan bisnis (mis. masih ada link belum lunas) | Tampilkan `message`, jangan retry otomatis |
| Lainnya (401/422/5xx) | true | Tidak ada di sampel | `(inferensi)` 401 = token tidak valid/kedaluwarsa; 422 = validasi; 5xx = error server (boleh retry terbatas) |

---

## 6. Catatan Penting & Temuan untuk Implementasi Agen

### 6.1 Aturan bisnis yang terlihat

1. Satu slot reservasi tidak dapat dibuatkan payment link baru bila masih ada link yang **belum dilunasi** (403).
2. `amount` bersifat dapat diubah dari harga rekomendasi; untuk DP set `is_dp = 1` dan isi `amount` sesuai nominal DP.
3. `expired_date` = waktu pembuatan + `expired_in` jam.
4. Pada flow UI, **cek TnC** dilakukan sebelum membuka form pembuatan.

### 6.2 Inkonsistensi yang perlu diwaspadai

| Temuan | Detail | Saran |
|---|---|---|
| Kapitalisasi `payment_link_type` | Single: `"Hanya jadwal ini"`; Multiple: `"Hanya Jadwal Ini"` | Kirim persis sesuai endpoint masing-masing; jangan dinormalisasi |
| Penamaan nama link | Single memakai `note` (dan di daftar muncul `payment_name`); Multiple memakai `payment_link_name` | Pada single, tidak ada field nama di payload sampel; `payment_name` pada daftar tampak diisi dari input lain `(inferensi)` |
| Format waktu | `created_at` lokal, `updated_at` ISO UTC | Parse keduanya secara terpisah; hati-hati selisih zona (15:48 lokal vs 08:48Z → UTC+7) |
| Urutan opsi expiry | "1 Jam" berada di urutan terakhir | Urutkan berdasarkan `value` |
| Metode check-tnc | Ditulis sebagai `#Payload` tapi dipanggil via GET | Gunakan query string |
| Ejaan pesan | `"succesfully"` (typo) di harga rekomendasi | Jangan mencocokkan logika dengan string `message` |

### 6.3 Keamanan

- `mobile_token` dan `random_token` bersifat sensitif; jangan dicetak ke log atau diteruskan ke pihak ketiga.
- Gunakan environment terpisah untuk beta (`ayodev.xyz`) dan produksi; domain produksi tidak ada pada sampel.

### 6.4 Yang belum tersedia pada sampel

- Respons sukses endpoint **multiple**.
- Struktur item `add_on_prices` dan `additional_services`.
- Daftar lengkap nilai `status` (selain `PENDING`) dan nilai valid parameter `status` filter.
- Endpoint pembatalan, pelunasan, atau pengambilan URL pembayaran.
- Pembatasan rate limit dan kebijakan retry.

---

## 7. Contoh Skenario End-to-End untuk Agen

**Skenario: Buat payment link 24 jam untuk satu jadwal.**

1. `GET /venue-payment-link/check-tnc` → pastikan `data = 1`.
2. `GET /reservation-payment/get-recommended-price` dengan `reservation_time_id=1295911` → dapatkan `price = 150000`.
3. `GET /payment-expiry-time` → pilih `value = 24`.
4. `POST /reservation-payment/single-payment-link?signature=` dengan `amount=150000`, `expired_in=24`, `is_dp=0`, `payment_link_type="Hanya jadwal ini"`.
5. Simpan `payment_link_id` dari respons, lalu `GET /payment-links` untuk memverifikasi status `PENDING`.

**Skenario: Gabungkan dua jadwal menjadi satu link.**

1. Ambil harga rekomendasi untuk **setiap** `reservation_time_id` guna mendapatkan `field_id`, `field_price`, `total_tax`.
2. Pastikan tidak ada link `PENDING` pada kedua slot (hindari error 403).
3. `POST /reservation-payment/multiple-payment-link?signature=` dengan array `reservations`.
4. Tangani error 403 dengan menampilkan `message` ke pengguna.
