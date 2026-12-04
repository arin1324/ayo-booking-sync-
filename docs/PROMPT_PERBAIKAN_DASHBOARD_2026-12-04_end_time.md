# Prompt Perbaikan Dashboard — `end_time` (4 Des 2026)

Dokumen ini **terpisah** dari `PROMPT_PERBAIKAN_DASHBOARD.md` dan
`INSTRUKSI_AGEN_DASHBOARD.md` yang sedang dibekukan. Jangan menggabungkan
isinya ke dokumen lama. Kirim dokumen ini ke agen kode Dashboard (VPS-DASH).

## Tujuan

Memperbaiki kegagalan `POST /bookings` dari Dashboard ke layanan `ayo-sync`
(VPS-API). Saat ini semua penjadwalan sesi coaching gagal dengan `422`.

## Kondisi saat ini

- `AYO_ENV=sandbox` di VPS-API; `AYO_WRITE_ENABLED=true`; kredensial terisi;
  `/meta` mengembalikan `booking_write_enabled=true`.
- Request Dashboard **sampai** ke VPS-API (bukan masalah jaringan/gate).
- Layanan menolak di **validasi payload**, bukan oleh AYO.

Bukti dari `ayo.ayo_sync_log`:

```
log_id  aksi     status  sesi_id  slot_id  source_ref                             kode       pesan
2       booking  gagal   15       2        coaching:8:15:1:2026120410001664      ayo_error  Parameter 'end_time' harus berformat HH:MM.
1       booking  gagal   14       1        coaching:8:14:1:2026120411001664      ayo_error  Parameter 'end_time' harus berformat HH:MM.
```

Bukti dari VPS-API (`journalctl -u ayo-sync`):

```
Dec 04 00:33:59 "POST /bookings HTTP/1.1" 422 Unprocessable Entity
Dec 04 00:48:56 "POST /bookings HTTP/1.1" 422 Unprocessable Entity
```

`start_time` lolos, `end_time` ditolak. `source_ref` sudah berbentuk benar.

## Perbaikan yang diminta

### 1. Kirim `start_time`/`end_time` sebagai `HH:MM` 24 jam (wajib)

Temukan tempat payload booking dibangun (mis. `backend/api/internal/ayo_booking.py`)
dan pastikan nilainya `HH:MM`, mis. `11:00`.

Yang diterima layanan: `HH:MM` (`11:00`) dan `HH:MM:SS` (`11:00:00`).

Yang ditolak:

| Nilai | Sebab |
|---|---|
| `11.00` | pemisah titik — **khas format locale `id-ID`** |
| `11:00 WITA` | ada teks setelah menit |
| `11:00+08:00` | ada offset zona waktu |
| `660` | bukan jam:menit |
| `null` / `""` / tidak dikirim | kosong |

Jangan memakai `Intl.DateTimeFormat('id-ID', ...)`, `toLocaleTimeString()`,
atau format lokal lain. Pakai salah satu:

```js
const jam = String(d.getHours()).padStart(2, '0');
const menit = String(d.getMinutes()).padStart(2, '0');
const end_time = `${jam}:${menit}`;
// atau
dayjs(d).format('HH:mm');
```

Kalau `end_time` dihitung dari `jam_mulai` + durasi, hitung di menit lalu
format ulang — jangan mengandalkan locale.

### 2. Pastikan `total_price` bilangan bulat

Kolom harga di MariaDB biasanya `DECIMAL`, dan JSON-nya bisa menjadi
`150000.00`. Layanan menolak desimal. Bulatkan sebelum dikirim:

```js
total_price: Math.round(Number(harga_lapangan)),
```

### 3. Simpan `error.code` dari layanan, jangan `ayo_error`

Respons layanan berbentuk:

```json
{"error": {"code": "invalid_parameter",
           "message": "Parameter 'end_time' harus berformat HH:MM. Diterima: '11.00'."}}
```

Tulis `error.code` ke kolom `kode` dan `error.message` ke kolom `pesan` pada
`ayo_sync_log`. Jangan memakai satu kode generik `ayo_error` untuk semua
kegagalan, karena menyamarkan beda antara:

- `invalid_parameter` — payload Dashboard salah;
- `ayo_rejected` — AYO menolak (pesan AYO ikut di `message`);
- `slot_taken` — slot sudah terisi;
- `write_disabled`, `ayo_not_configured` — pengaman/kredensial.

Sekaligus perbarui `coaching_sesi.ayo_booking_status` dan status per slot di
`coaching_sesi_slot` berdasarkan hasil ini.

### 4. Yang tidak boleh diubah

- Kontrak layanan: `field_id` tetap angka dari `GET /fields` env aktif
  (jangan mengirim `ayo_field_id` sebagai nama field).
- Format `source_ref`: `coaching:<order_id>:<sesi_id>:<slot_index>:<id>` sudah benar.
- Jangan menambahkan saklar `AYO_ENV` sendiri di Dashboard; env hanya dari `GET /meta`.
- Jangan menaruh token/`X-API-Key`/nama pelanggan di log atau test.

## Test yang wajib ditambahkan

1. **Format `end_time` stabil terhadap locale.** Bangun payload dengan
   `process.env.LANG=id_ID.UTF-8` (atau mock locale) dan pastikan
   `end_time` cocok `^\d{2}:\d{2}$`. Ini regresi inti.
2. **Sumber jam: menit.** Uji bahwa `end_time` dihitung dari `jam_mulai` +
   durasi dengan benar (mis. `10:00` + 60 menit → `11:00`), termasuk kasus
   melewati tengah malam yang harus ditolak, bukan menghasilkan `24:00`.
3. **`total_price` bulat.** Desimal `150000.00` → `150000`.
4. **Pemetaan kode error.** Respons layanan `422 invalid_parameter` disimpan
   sebagai `kode='invalid_parameter'`, bukan `ayo_error`.

## Bukti yang harus dikirim balik

1. Output mentah `pytest` dan `npm test` (nama test baru terlihat).
2. Body JSON yang benar-benar dikirim ke `POST /bookings`, dengan
   `X-API-Key` dan data pelanggan disensor.
3. Satu sesi coaching baru di slot kosong → `POST /bookings` `200` dengan
   `order_detail_id`/`booking_id` terisi, lalu baris `ayo_sync_log`
   berstatus sukses.
4. Tangkapan layar AVM sandbox (`https://avm-sandbox.ayodev.xyz/`) yang
   menampilkan reservasi venue `1330` pada tanggal dan jam tersebut.

## Catatan dari VPS-API

Mulai commit `d4950e3`, pesan `422` untuk `start_time`/`end_time` menyertakan
nilai yang ditolak, mis. `Diterima: '11.00'.` (dipotong 32 karakter). Jadi satu
percobaan setelah `systemctl restart ayo-sync` langsung menunjukkan bentuk nilai
yang dikirim Dashboard, tanpa perlu mencatat isi permintaan penuh.

---

## Pembaruan (4 Des 2026 13:47) — `user.name` wajib diisi

`end_time` sudah diterima, `total_price` lolos, dan `kode` sudah terisi
`invalid_parameter` (bukan lagi `ayo_error`). Kegagalan berpindah ke field
berikutnya dalam urutan validasi:

```
log_id  aksi     status  sesi_id  slot_id  source_ref                              kode               pesan
3       booking  gagal   16       3        coaching:8:16:1:2026120510001686       invalid_parameter  Parameter 'user.name' wajib diisi.
```

Artinya Dashboard mengirim objek `user` yang kosong, tidak ada, atau memakai
nama field lain (mis. `customer`). Layanan **mewajibkan**:

```json
"user": { "name": "Nama Pemesan", "email": "opsional@example.com", "phone": "0812..." }
```

- `user.name` **wajib** dan tidak boleh kosong; `user.email`/`user.phone` opsional.
- Jangan mengirim `customer`, `booker_name`, atau `nama` di luar objek `user`.
- Isi `user.name` dengan nama pemesan dari data pembelian, atau nama peserta
  kalau pemesan tidak diketahui. Bila benar-benar tidak ada nama, pakai label
  non-PII yang disetujui pemilik, mis. `Coaching <public_id>` — jangan mengirim
  string kosong.
- Sertakan `email`/`phone` bila tersedia; tanpa data pemesan yang cukup, AYO
  bisa menolak dengan `422 ayo_rejected` (pesan AYO diteruskan di `message`).

Test tambahan yang diminta:

1. Payload selalu memuat `user.name` non-kosong (mock `POST /bookings` menerima
   `user.name`).
2. Bila data pemesan tidak tersedia, Dashboard mengisi label fallback yang
   disetujui, bukan string kosong dan bukan `undefined`.

Setelah ini, kemungkinan penolakan berikutnya hanya dari AYO
(`ayo_rejected`) atau slot (`slot_taken`) — bukan lagi bentuk payload.

---

## Status akhir (dikonfirmasi pemilik, 4 Des 2026)

- Penjadwalan sesi coaching dari Dashboard **berhasil** membuat reservasi lewat
  Open API sandbox, dan reservasi tampil di AVM sandbox
  (`https://avm-sandbox.ayodev.xyz/`).
- `booking_id` di Dashboard **sama** dengan `booking_id` di AVM sandbox.
- **Keputusan nama pemesan:** `user.name` memakai **nama peserta** (sama dengan
  yang tampil di Dashboard). Pertahankan konvensi ini; jangan ganti ke nama
  pembeli atau label netral tanpa persetujuan pemilik.
- `end_time` sudah `HH:MM`, `total_price` bulat, dan `kode` di `ayo_sync_log`
  sudah memakai `error.code` dari layanan.

Yang masih diminta (belum dikirim): bukti **per slot** —
`SHOW CREATE TABLE ayo.coaching_sesi_slot` dan isinya, untuk memastikan
`order_detail_id`/`booking_id` tersimpan di tiap slot agar cancel/reschedule
per slot aman.
