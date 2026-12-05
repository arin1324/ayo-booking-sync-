# Lanjutan 3 — Menu Lapangan `/internal/field`

Ini lanjutan, bukan tugas dari awal. Jangan membangun ulang. Laporan “Selesai”
Anda untuk halaman Tambah diterima; berikut keputusan dan pekerjaan tersisa.

## Keputusan pemilik

1. **Olahraga:** hanya **Padel (12)** untuk sekarang. Tetap kirim
   `sport_ids: [12]`.
2. **Harga lanjutan:** **dinyalakan**. Ubah `HARGA_LANJUTAN_AKTIF = true` dan
   kirim `specific_prices`/`holiday_prices` dengan bentuk di bawah.
3. **Jenis permukaan:** tetap **teks bebas** dulu (sesuai prompt). Jangan
   mengarang daftar; pemilik akan memberi daftar resmi bila ada.
4. **Foto:** klien tetap **2 MB per foto, 4 slot** (permintaan prompt).
   Layanan menerima maksimal 5 MB/10 sebagai batas pengaman; klien lebih ketat.
5. **Pemetaan teks:** “Catatan khusus” (wireframe) → `description`;
   “Catatan harga” → `special_notes`. Dipertahankan.

## Bentuk `specific_prices` yang disetujui

Kirim array objek. Layanan mengisi/menimpa `field_id`/`venue_id`; Dashboard
boleh mengirim `0`.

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

- Nama hari Indonesia (`Jum'at` apostrof).
- `days[]` lengkap 7 hari; `special_price_slots[]` lengkap 7 hari.
- `type`: `"day"`.

## Bentuk `holiday_prices` yang disetujui

Layanan meratakan struktur ini menjadi kunci form AVM bertingkat.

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

- `price`/`strike_price` di tingkat skema: string apa adanya (`"150.000"`).
- `times[].price`/`strike_price`: angka.
- `time_slots[]` 7 hari; `hours[]` berisi `start`/`end`.

## Yang perlu Anda kerjakan

1. Nyalakan `HARGA_LANJUTAN_AKTIF = true` dan kirim kedua struktur di atas.
2. Tambah uji payload: `specific_prices` dan `holiday_prices` terbentuk sesuai
   contoh; edit nama saja tidak mengosongkannya.
3. Pastikan foto tetap 2 MB/4 slot di klien.
4. Deploy Dashboard: `sudo ops/deploy-dashboard.sh` lalu
   `sudo ops/verify_dashboard.sh` (tidak perlu `backend/setup.sql` dan
   `ops/deploy.sh` untuk pekerjaan ini).
5. Kirim bukti: create dengan harga spesial + harga libur, lalu baca balik
   `GET /fields/{field_id}`; lampirkan JSON pendek `specific_prices` dan
   `holiday_prices` hasil baca.

## Catatan

- Layanan VPS-API perlu restart oleh pemilik agar dukungan `holiday_prices`
  bertingkat aktif.
- Jangan mengubah VPS-API, jangan memanggil AVM langsung, jangan menempel kunci.
