# Prompt — Harga Spesial & Harga Hari Libur (Menu Lapangan)

Dokumen ini khusus untuk harga lanjutan di menu lapangan. Tidak perlu
membangun ulang halaman Tambah/Ubah; cukup menyalakan dan mengirim harga.

## Yang perlu dipahami dulu

**Tidak ada endpoint terpisah untuk harga.** Harga spesial dan harga libur
dikirim sebagai bagian dari payload lapangan yang sudah ada:

- `POST /fields` — tambah lapangan (JSON atau `multipart/form-data`);
- `PATCH /fields/{field_id}` — ubah lapangan;
- `GET /fields/{field_id}` — baca kembali (cache);
- `GET /fields/{field_id}?refresh=true` — paksa segar dari AVM (opsional);
- `POST /fields/sync?detail=true` — sinkron daftar + detail.

Kunci API hanya di server Dashboard. Jangan memanggil AVM langsung.

## Alur yang diminta

1. Form Atur Sesi/Harga sudah terstruktur; jangan minta pengguna menempel JSON.
2. Susun `specific_prices` dan/atau `holiday_prices` di server Dashboard.
3. Kirim lewat `POST /fields` atau `PATCH /fields/{field_id}`.
4. Setelah sukses, baca kembali `GET /fields/{field_id}` dan tampilkan hasil.

Nyalakan gerbang `HARGA_LANJUTAN_AKTIF = true` setelah dua bentuk di bawah
dipakai.

## Hasil uji sandbox (final)

- `specific_prices` harus dikirim sebagai **satu string JSON** (bukan kunci
  berindeks). Contoh `applike-nested` gagal; `applike-json` berhasil.
- `holiday_prices` harus dikirim sebagai **kunci berindeks**
  (`holiday_prices[0][holiday_price_data][0][title]`). JSON string gagal.
- **Hari tutup jangan kirim `hours`** (kosongkan saja). Layanan kini
  menghapus `hours` kosong otomatis.
- Saat dibaca balik, AVM mengembalikan `specific_prices[].day_slot` (string
  JSON) + `field_specific_price_history_id`/`is_priority`/`is_half_duration`.
  **Layanan menormalkannya** menjadi `special_price_slots[]` + `days[]`, jadi
  Dashboard selalu menerima bentuk tulis.
- Lapangan seed AVM `1664–1669` **tidak bisa diubah**; gunakan lapangan baru
  (mis. hasil create lewat Dashboard).

Kontrak ini sudah beku. `HARGA_LANJUTAN_AKTIF` boleh dinyalakan.

## 1. Bentuk `specific_prices` (harga spesial)

Array objek; satu objek = satu skema (mis. “Promo pagi”).

```json
[
  {
    "id": 0,
    "field_id": 0,
    "venue_id": 0,
    "duration_per_session": 60,
    "is_priority": 0,
    "title": "Promo pagi",
    "price": 135000,
    "strike_price": 150000,
    "field_specific_price_history_id": 0,
    "id_update_lapangan_terpengaruh": null,
    "type": "day",
    "days": [
      {"day": "Senin",  "session_type": "unavailable", "time_slots": []},
      {"day": "Selasa", "session_type": "unavailable", "time_slots": []},
      {"day": "Rabu",   "session_type": "unavailable", "time_slots": []},
      {"day": "Kamis",  "session_type": "unavailable", "time_slots": []},
      {"day": "Jum'at", "session_type": "unavailable", "time_slots": []},
      {"day": "Sabtu",  "session_type": "unavailable", "time_slots": []},
      {"day": "Minggu", "session_type": "unavailable", "time_slots": []}
    ],
    "start_date": null,
    "end_date": null,
    "is_deleted_all": false,
    "special_price_slots": [
      {"day": "Senin",  "is_open": true,  "hours": [{"start": "08:00", "end": "12:00"}]},
      {"day": "Selasa", "is_open": false, "hours": []},
      {"day": "Rabu",   "is_open": false, "hours": []},
      {"day": "Kamis",  "is_open": false, "hours": []},
      {"day": "Jum'at", "is_open": false, "hours": []},
      {"day": "Sabtu",  "is_open": false, "hours": []},
      {"day": "Minggu", "is_open": false, "hours": []}
    ]
  }
]
```

Pemetaan dari wireframe:

| Wireframe | JSON |
|---|---|
| Nama skema (mis. Promo pagi) | `title` |
| Harga spesial | `price` |
| Harga coret | `strike_price` |
| Durasi | `duration_per_session` |
| Hari & jam berlaku | `special_price_slots[]` (`day`, `is_open`, `hours[].start/end`) |
| Hari tersedia | `days[]` (7 hari, `session_type: "unavailable"`, `time_slots: []`) |

**Contoh terkonfirmasi dari AVM (satu skema, satu harga, dua hari):**

```json
{
  "id": 0,
  "field_id": 1669,
  "venue_id": 1330,
  "duration_per_session": 60,
  "is_priority": 0,
  "title": "special 1",
  "price": 250000,
  "strike_price": 300000,
  "field_specific_price_history_id": 0,
  "id_update_lapangan_terpengaruh": null,
  "type": "day",
  "start_date": null,
  "end_date": null,
  "is_deleted_all": false,
  "days": [
    {"day": "Senin", "session_type": "unavailable", "time_slots": []},
    {"day": "Selasa", "session_type": "unavailable", "time_slots": []},
    {"day": "Rabu", "session_type": "unavailable", "time_slots": []},
    {"day": "Kamis", "session_type": "unavailable", "time_slots": []},
    {"day": "Jum'at", "session_type": "unavailable", "time_slots": []},
    {"day": "Sabtu", "session_type": "unavailable", "time_slots": []},
    {"day": "Minggu", "session_type": "unavailable", "time_slots": []}
  ],
  "special_price_slots": [
    {"day": "Senin", "is_open": true, "hours": [
      {"start": "08:00", "end": "14:00"},
      {"start": "14:00", "end": "22:00"}
    ]},
    {"day": "Selasa", "is_open": true, "hours": [
      {"start": "08:00", "end": "22:00"}
    ]},
    {"day": "Rabu", "is_open": false, "hours": []},
    {"day": "Kamis", "is_open": false, "hours": []},
    {"day": "Jum'at", "is_open": false, "hours": []},
    {"day": "Sabtu", "is_open": false, "hours": []},
    {"day": "Minggu", "is_open": false, "hours": []}
  ]
}
```

Aturan:

- Nama hari Indonesia: `Senin`, `Selasa`, `Rabu`, `Kamis`, `Jum'at`, `Sabtu`,
  `Minggu` (`Jum'at` apostrof).
- **Satu objek = satu harga** (`price`/`strike_price`/`duration_per_session`).
- `days[]` selalu 7 hari, semuanya `session_type: "unavailable"` dan
  `time_slots: []`; ketersediaan sebenarnya ada di `special_price_slots[]`.
- `special_price_slots[]` selalu 7 hari; satu hari boleh punya beberapa rentang
  di `hours[]`.
- Kalau harga berbeda antar hari, buat beberapa objek dengan `title` sama
  (lihat §2a).
- `type` = `"day"`.
- `id` = `0` untuk skema baru.
- `field_id`/`venue_id` boleh `0`; layanan mengisinya.
- `price`/`strike_price` angka rupiah (tanpa titik).

## 2. Bentuk `holiday_prices` (harga hari libur)

Array objek; satu objek = satu **tema** libur, isinya satu atau beberapa
skema di `holiday_price_data`.

```json
[
  {
    "field_id": 0,
    "venue_id": 0,
    "is_deleted_all": false,
    "holiday_price_data": [
      {
        "title": "Harga Libur",
        "duration": 60,
        "price": "150.000",
        "strike_price": "250.000",
        "holiday_price_history_id": 0,
        "times": [
          {
            "duration": 60,
            "price": 150000,
            "strike_price": 250000,
            "start_time": "00:00",
            "end_time": "00:00"
          }
        ],
        "time_slots": [
          {"day": "Senin",  "is_open": true,  "hours": [{"start": "08:00", "end": "21:00"}]},
          {"day": "Selasa", "is_open": false},
          {"day": "Rabu",   "is_open": false},
          {"day": "Kamis",  "is_open": false},
          {"day": "Jum'at", "is_open": false},
          {"day": "Sabtu",  "is_open": false},
          {"day": "Minggu", "is_open": false}
        ]
      }
    ]
  }
]
```

Pemetaan dari wireframe “Harga hari libur nasional”:

| Wireframe | JSON |
|---|---|
| Nama skema (mis. Tahun Baru Imlek) | `holiday_price_data[].title` |
| Durasi | `holiday_price_data[].duration` |
| Harga per sesi | `holiday_price_data[].price` (string, mis. `"150.000"`) |
| Tampilkan harga coret | `holiday_price_data[].strike_price` (string) |
| Jam & durasi per hari | `holiday_price_data[].times[]` dan `time_slots[]` |
| Hari buka/tutup | `time_slots[].is_open`, `time_slots[].hours[]` |

Aturan:

- `price`/`strike_price` di tingkat skema: **string apa adanya** (boleh
  `"150.000"`). Di `times[]`: **angka** (`150000`).
- `time_slots[]` harus 7 hari; hari tutup cukup `{"day": ..., "is_open": false}`.
- `is_deleted_all`: `false` untuk normal.
- Bila tidak ada harga libur, layanan mengirim entri aman; jangan kirim
  `holiday_prices: []` saat PATCH kecuali memang mengosongkan.

Layanan meratakan bentuk ini menjadi kunci form AVM, mis.
`holiday_prices[0][holiday_price_data][0][title]` dan
`holiday_prices[0][holiday_price_data][0][time_slots][0][hours][0][start]`.

**Contoh terkonfirmasi dari AVM (satu skema, dua hari, harga sama):**

```json
{
  "holiday_price_data": [
    {
      "title": "tester",
      "duration": 60,
      "price": "300.000",
      "strike_price": "350.000",
      "holiday_price_history_id": 0,
      "times": [
        {"duration": 60, "price": 300000, "strike_price": 350000,
         "start_time": "00:00", "end_time": "00:00"}
      ],
      "time_slots": [
        {"day": "Senin", "is_open": true, "hours": [
          {"start": "08:00", "end": "13:00"},
          {"start": "13:00", "end": "22:00"}
        ]},
        {"day": "Selasa", "is_open": true, "hours": [
          {"start": "09:00", "end": "16:00"}
        ]},
        {"day": "Rabu", "is_open": false},
        {"day": "Kamis", "is_open": false},
        {"day": "Jum'at", "is_open": false},
        {"day": "Sabtu", "is_open": false},
        {"day": "Minggu", "is_open": false}
      ]
    }
  ]
}
```

- Satu entri `holiday_price_data` = **satu harga**. Banyak rentang jam per hari
  tetap boleh (array `hours[]`).
- Jika harga berbeda antar hari, buat **beberapa entri**
  `holiday_price_data` dengan `title` sama, masing-masing `time_slots` hanya
  memuat hari dengan harga itu (lihat §2a).
- `check-unique-name` bukan syarat simpan; tidak perlu dipanggil untuk menulis
  harga libur.

## 2a. Harga per hari → kelompokkan jadi beberapa skema (KEPUTUSAN)

**Pilih opsi 3.** Bentuk AVM hanya punya **satu** `price`, `strike_price`, dan
`duration` per objek skema. Wireframe mengumpulkan harga per hari dan durasi
per rentang. Kelompokkan hari/rentang berdasarkan kombinasi
`(price, strike_price, duration)` yang sama, lalu keluarkan **satu objek per
kelompok** dengan `title` sama.

- **Opsi 1 ditolak**: contoh request AVM yang terkonfirmasi **tidak** memuat
  `price` di dalam `special_price_slots[]`/`time_slots[]`; kunci ekstra akan
  diabaikan.
- **Opsi 2 ditolak**: memakai harga hari pertama menghilangkan data.
- **Opsi 3 dipakai**: aman dan seluruh data terkirim.

Contoh `specific_prices`: Senin Rp135.000 (08:00–12:00), Selasa Rp150.000
(13:00–17:00) → dua objek `title` sama:

```json
[
  {
    "title": "Promo pagi", "price": 135000, "strike_price": 0,
    "duration_per_session": 60, "type": "day",
    "days": [ ...7 hari... ],
    "special_price_slots": [
      {"day": "Senin", "is_open": true,
       "hours": [{"start": "08:00", "end": "12:00"}]},
      {"day": "Selasa", "is_open": false, "hours": []},
      ...5 hari lain...
    ]
  },
  {
    "title": "Promo pagi", "price": 150000, "strike_price": 0,
    "duration_per_session": 60, "type": "day",
    "days": [ ...7 hari... ],
    "special_price_slots": [
      {"day": "Senin", "is_open": false, "hours": []},
      {"day": "Selasa", "is_open": true,
       "hours": [{"start": "13:00", "end": "17:00"}]},
      ...5 hari lain...
    ]
  }
]
```

Contoh `holiday_prices`: jika Senin Rp150.000 dan Selasa Rp175.000, buat dua
entri `holiday_price_data` dengan `title` sama; `time_slots[]` masing-masing
hanya hari terkait. Jika `times[]` punya durasi berbeda per rentang dalam hari
yang sama, isi beberapa entri `times[]` dalam satu `holiday_price_data`.
- Contoh `specific_prices`: jika Senin Rp135.000 dan Selasa Rp150.000, buat
  dua objek `Promo pagi`; objek pertama `special_price_slots` hanya Senin,
  objek kedua hanya Selasa.
- Contoh `holiday_prices`: jika Senin dan Selasa berbeda harga, buat dua entri
  `holiday_price_data` dengan `title` sama; `time_slots[]` masing-masing hanya
  memuat hari terkait. Bila durasi rentang berbeda, pisahkan juga per durasi.

Bila ragu, kirim contoh request AVM untuk satu skema dengan dua harga harian
berbeda; dari situ bisa dipastikan apakah AVM memakai pola kelompok ini atau
menerima harga per slot.

## 3. Contoh request

### JSON

```bash
curl -s -X POST "https://api.fitcitypadel.com/fields" \
  -H "X-API-Key: <kunci server>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Lapangan Uji",
    "base_price": 150000,
    "strike_price": 200000,
    "image_ids": [2440],
    "specific_prices": [ ...bentuk di atas... ],
    "holiday_prices": [ ...bentuk di atas... ]
  }'
```

### Multipart (ada file foto)

`specific_prices` dan `holiday_prices` dikirim sebagai **string JSON** pada
satu field:

```bash
-F "specific_prices=[{\"title\":\"Promo pagi\",\"price\":135000,...}]"
-F "holiday_prices=[{\"field_id\":0,\"venue_id\":0,\"is_deleted_all\":false,...}]"
-F "images[0]=@foto-1.png"
```

### PATCH harga saja (tanpa mengubah nama)

```bash
curl -s -X PATCH "https://api.fitcitypadel.com/fields/1686" \
  -H "X-API-Key: <kunci server>" \
  -H "Content-Type: application/json" \
  -d '{"specific_prices":[ ... ], "holiday_prices":[ ... ]}'
```

Field lain yang tidak dikirim dipertahankan dari baris lokal.

## 4. Membaca hasil

```bash
curl -s -H "X-API-Key: <kunci server>" \
  "https://api.fitcitypadel.com/fields/1686"
```

- `specific_prices` dan `holiday_prices` kembali dalam bentuk yang dikirim.
- `GET /fields?detail=true` juga memuat keduanya.
- Bila cache belum memuat, panggil `POST /fields/sync?detail=true` atau
  `GET /fields/1686?refresh=true`.

## 5. Bukti yang diminta

1. Create lapangan dengan 1 harga spesial dan 1 harga libur.
2. Lampirkan JSON `specific_prices` dan `holiday_prices` yang dikirim.
3. Baca balik `GET /fields/{field_id}`; lampirkan JSON pendek hasilnya.
4. Edit nama saja; buktikan kedua harga tidak berubah.
5. Test unit yang membuktikan payload terbentuk sesuai bentuk di atas.

## 6. Yang dilarang

- Jangan memanggil AVM langsung.
- Jangan mengarang endpoint harga baru.
- Jangan menaruh kunci/token di browser, log, atau test.
- Jangan mengubah layanan di VPS-API.
