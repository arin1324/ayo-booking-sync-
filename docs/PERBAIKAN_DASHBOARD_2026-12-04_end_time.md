# Perbaikan Dashboard — `end_time` ditolak layanan (4 Des 2026)

Dokumen ini **terpisah** dari `PROMPT_PERBAIKAN_DASHBOARD.md` dan
`INSTRUKSI_AGEN_DASHBOARD.md`. Jangan menggabungkan isinya ke dokumen lama.

## Temuan

Bukti dari `ayo.ayo_sync_log` (VPS-DASH):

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

Kesimpulan:

- Request Dashboard **sampai** ke layanan. Gate tulis, kredensial, dan jaringan
  bukan penyebab.
- Penolakan terjadi di **validasi payload layanan**, bukan di AYO.
- `source_ref` sudah berbentuk benar (`coaching:<order_id>:<sesi_id>:<slot_index>:<id>`).
- Kolom `kode` di Dashboard berisi `ayo_error` generik. Layanan sebenarnya
  mengembalikan `invalid_parameter`. Dashboard perlu membaca `error.code` dari
  respons layanan, bukan menamainya sendiri.

## Yang harus diperbaiki di Dashboard

### 1. `end_time` harus `HH:MM` 24 jam

Layanan menerima:

- `HH:MM` (mis. `11:00`) — kontrak resmi;
- `HH:MM:SS` (mis. `11:00:00`) — diterima dan dinormalkan.

Layanan **menolak** bentuk lain, misalnya:

| Nilai | Alasan ditolak |
|---|---|
| `11.00` | pemisah titik, bukan `:` |
| `11:00 WITA` | ada teks setelah menit |
| `11:00+08:00` | ada offset zona waktu |
| `660` (menit) | bukan jam:menit |
| `null` / `""` / tidak dikirim | kosong |

Perbaikan di Dashboard: hasilkan `end_time` dengan
`String(jam).padStart(2, '0') + ':' + String(menit).padStart(2, '0')`, atau
`dayjs(...).format('HH:mm')`. **Jangan** memakai format locale `id-ID`
(`Intl.DateTimeFormat` menghasilkan titik, mis. `11.00`).

`start_time` pada dua percobaan itu lolos, jadi hanya `end_time` yang salah.

### 2. Simpan kode error dari layanan

Respons layanan berbentuk:

```json
{"error": {"code": "invalid_parameter", "message": "Parameter 'end_time' harus berformat HH:MM. Diterima: '11.00'."}}
```

Dashboard perlu menyimpan `error.code` ke kolom `kode` dan `error.message` ke
kolom `pesan`. Jangan memakai `ayo_error` untuk semua kegagalan, karena itu
menyamarkan beda antara kesalahan payload (`invalid_parameter`), penolakan AYO
(`ayo_rejected`), dan slot terisi (`slot_taken`).

### 3. Kontrak payload yang sudah benar

| Field | Ketentuan |
|---|---|
| `field_id` | bilangan bulat (JSON number), dari `GET /fields` env aktif |
| `date` | `YYYY-MM-DD` saja, tanpa waktu |
| `start_time`, `end_time` | `HH:MM` 24 jam, `end_time > start_time` |
| `total_price` | bilangan bulat ≥ 0, bukan desimal/string |
| `user.name` | wajib; `user.email`/`user.phone` opsional |
| `source_ref` | sudah benar; pertahankan |
| `confirm` | `true` |

Catatan: `total_price` dari kolom `DECIMAL` di MariaDB berisiko terkirim sebagai
desimal (`150000.00`). Bulatkan ke `int` sebelum dikirim.

## Perubahan di layanan (VPS-API)

Mulai commit ini, pesan `422` untuk `start_time`/`end_time` menyertakan bentuk
nilai yang ditolak, mis. `Diterima: '11.00'.`, dan nilai panjang dipendekkan
(32 karakter + `...`). Tujuannya agar satu percobaan berikutnya langsung
menunjukkan nilai yang dikirim Dashboard, tanpa mencatat isi permintaan penuh.

Jalankan `systemctl restart ayo-sync` agar pesan baru berlaku.

## Bukti yang diminta

1. Ulangi satu sesi, kirim `kode` dan `pesan` terbaru dari `ayo_sync_log`.
2. Setelah `end_time` diperbaiki: `POST /bookings` → `200` dengan
   `order_detail_id` terisi, dan `kode`/`pesan` tidak lagi menunjuk parameter.
3. Screenshot AVM sandbox (`avm-sandbox.ayodev.xyz`) yang menampilkan reservasi
   untuk venue `1330` pada tanggal dan jam yang dipesan.
