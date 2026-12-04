# Instruksi: Harga Lapangan di Dashboard (4 Des 2026)

Dokumen ini untuk agen Dashboard di VPS-DASH. Dokumen lama
(`docs/INSTRUKSI_AGEN_DASHBOARD.md`, `docs/PROMPT_PERBAIKAN_DASHBOARD.md`)
**dibekukan**; jangan menambah isi ke sana.

**Status layanan:** perubahan harga di layanan `ayo-sync` sudah ada di kode
dan lulus test, tetapi **belum di-deploy**. Form Dashboard boleh dikerjakan
sekarang; verifikasi terhadap layanan sandbox asli dilakukan setelah pemilik
menyetujui deploy dan restart `ayo-sync`.

## Temuan

Layanan `ayo-sync` **sudah** menyimpan dan mengirim harga lapangan:

- `fields.base_price` dan `fields.strike_price` diisi dari `field-list` AVM
  dan dikirim kembali ke AVM saat create/update.
- `fields.specific_prices`, `fields.holiday_prices`, dan
  `fields.special_notes` kini juga disimpan lokal supaya update parsial tidak
  mengosongkan harga.
- `GET /fields?detail=true` mengembalikan semua kolom harga.
- `GET /fields/{field_id}` mengambil detail **segar** dari AVM, termasuk
  `specific_prices` yang tidak ada di `field-list`.
- `GET /fields` **tanpa** `detail=true` sengaja tidak memuat harga (bentuk lama
  dipertahankan). Dashboard yang menampilkan/mengedit harga wajib memakai
  `?detail=true` atau `GET /fields/{field_id}`.

Masalah yang dilaporkan pemilik — “tambah lapangan baru tidak ada informasi
harga” — berada di **form Dashboard**, bukan di penyimpanan layanan. Form
create saat ini tidak mengirim `base_price`/`strike_price`, sehingga layanan
memakai nilai bawaan `0`.

## Kontrak layanan

`GET /fields?detail=true` (cache lokal, untuk daftar):

```json
{
  "env": "sandbox",
  "fields": [
    {
      "field_id": 1664,
      "name": "Padel #1",
      "base_price": 150000,
      "strike_price": 200000,
      "specific_prices": [
        {"title": "Special Price", "price": 135000, "type": "day"}
      ],
      "holiday_prices": null,
      "special_notes": "harga akhir pekan",
      "is_active": 1,
      "is_web": 1,
      "is_duplicate": 0,
      "image_id": 2440,
      "images": [
        {"id": 2440, "priority": 1},
        {"id": 2441, "priority": 2}
      ],
      "image_ids": [2440, 2441]
    }
  ]
}
```

`GET /fields/{field_id}` (detail segar dari AVM, untuk form edit):

```json
{
  "env": "sandbox",
  "fresh": true,
  "field": {
    "field_id": 1686,
    "name": "Test-0",
    "base_price": 200000,
    "strike_price": 0,
    "specific_prices": [
      {"title": "Special Price 2", "price": 135000, "type": "day"}
    ],
    "special_notes": null,
    "image_id": 2440,
    "images": [
      {"id": 2440, "priority": 1},
      {"id": 2441, "priority": 2}
    ],
    "image_ids": [2440, 2441]
  }
}
```

`POST /fields/sync?detail=true` menyegarkan daftar sekaligus mengambil
`specific_prices` tiap lapangan. Respons menambahkan
`"details": {"ok": 9, "failed": 0}`.

`POST /fields` dan `PATCH /fields/{field_id}` menerima:

| Field | Tipe | Catatan |
|---|---|---|
| `base_price` | int | Rupiah, tanpa titik/koma. Contoh `150000` |
| `strike_price` | int | `0` bila tidak ada harga coret |
| `specific_prices` | array | JSON array; kirim sebagai string JSON pada multipart |
| `holiday_prices` | array | Opsional; hanya kirim bila benar-benar diisi |
| `special_notes` | string | Catatan harga |
| `is_web` | bool | Bawaan `true` |
| `is_duplicate` | int | Bawaan `0` |
| `image_ids` | int[] | Urutan semua gambar lama; JSON array |
| `images[0]`, `images[1]`, ... | file | Gambar baru; maksimal 10 file |

`field_id` di body/URL harus **angka**, bukan string.

### Gambar lapangan (multi-gambar)

AVM menyimpan beberapa gambar dengan urutan. Dashboard **wajib** memakai
`image_ids` (bukan hanya `image_id`) agar semua foto tidak terhapus saat update:

- Baca `images`/`image_ids` dari `GET /fields/{field_id}`.
- Tampilkan semua gambar sesuai urutan `image_ids`.
- Saat menyimpan urutan baru, kirim `image_ids` sebagai JSON array, mis.
  `[2441, 2440]`.
- Saat menambah foto, kirim file pada part `images[0]`, `images[1]`, ...
  bersama `image_ids` foto lama. Request menjadi `multipart/form-data`.
- Create wajib punya minimal satu gambar (file atau `image_ids`).
- `image_id` hanya gambar utama (kompatibilitas); jangan dipakai untuk
  mengelola galeri.

> Upload gambar baru saat **update** memakai multipart dan belum diuji ke AVM
> asli. Uji di sandbox dengan satu lapangan sebelum dipakai di production.

### Bentuk `specific_prices` yang dipakai AVM

Harga khusus **bukan** objek sederhana. AVM memakai struktur berikut (contoh
satu entri; nilai `field_id`/`venue_id` disesuaikan layanan):

```json
[
  {
    "id": 0,
    "field_id": 1688,
    "venue_id": 1330,
    "duration_per_session": 60,
    "is_priority": 0,
    "title": "Special Price 2",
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
      {"day": "Senin",  "is_open": true,  "hours": [{"start": "18:00", "end": "19:00"}]},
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

Nama hari memakai bahasa Indonesia persis seperti di atas (`Jum'at` memakai
apostrof). `id` = `0` untuk entri baru. **Jangan mengarang bentuk lain**; bila
Dashboard belum bisa menyusun struktur ini, sediakan textarea JSON dan
validasi bahwa hasilnya array objek.

> **Belum terkonfirmasi:** dokumen AYO menulis nama parameter form sebagai
> `specific_pric` (terpotong). Layanan ini mengirim **`specific_prices`** dan
> sudah lolos uji tulis sandbox, tetapi apakah harga khusus benar-benar
> tersimpan baru bisa dipastikan lewat `GET /fields/{field_id}` setelah update.
> Verifikasi ini wajib sebelum menandai fitur selesai.

## Yang harus diubah di Dashboard

1. **Form tambah lapangan** wajib punya input:
   - Harga dasar (`base_price`) — wajib diisi, bilangan bulat rupiah.
   - Harga coret (`strike_price`) — opsional, default `0`.
   - Harga khusus (`specific_prices`) — opsional; minimal textarea JSON atau
     baris hari/harga.
   - Catatan (`special_notes`) — opsional.
   - Gambar (`images[0]`, `images[1]`, ...) — minimal satu; mendukung banyak
     gambar.
2. **Form edit** mengambil nilai awal dari `GET /fields/{field_id}` (detail
   segar dari AVM, termasuk `specific_prices`), bukan `GET /fields` biasa.
   Jangan menampilkan harga kosong hanya karena memakai endpoint tanpa `detail`.
3. **Daftar/detail lapangan** menampilkan harga dengan format rupiah
   (`Rp150.000`). Sumbernya tetap `GET /fields?detail=true`.
4. **Kirim angka**: `base_price`/`strike_price` sebagai integer. Jangan
   mengirim `"Rp150.000"` atau `"150.000"`.
5. **Jangan mengirim `specific_prices: []` atau `holiday_prices: []` saat
   PATCH** kecuali pengguna memang mengosongkannya. Layanan mempertahankan
   nilai lokal bila kunci tidak dikirim.
6. **Form edit gambar** memakai `images`/`image_ids` dari
   `GET /fields/{field_id}`; kirim `image_ids` agar urutan/foto lama tidak
   hilang. Jangan hanya mengandalkan `image_id`.
7. **Jangan memakai `coaching_lapangan`/A–F** sebagai sumber daftar lapangan;
   tetap `GET /fields`.

## Verifikasi wajib (sandbox)

1. Tambah lapangan uji dari Dashboard dengan
   `base_price=150000`, `strike_price=200000`, dan satu `specific_prices`.
2. Buktikan body permintaan memuat harga (redaksi `X-API-Key`/token).
3. Buka AVM sandbox dan tunjukkan harga tersebut tersimpan.
4. Panggil `GET /fields/{field_id}` dan `GET /fields?detail=true`; tunjukkan
   harga dan `specific_prices` yang sama.
5. Ubah **nama saja** lewat Dashboard, lalu buktikan harga **dan galeri
   gambar** tidak berubah di AVM maupun di `GET /fields/{field_id}` dan
   `GET /fields?detail=true`.
6. Susun ulang urutan gambar (kirim `image_ids` terbalik) dan buktikan urutan
   berubah tanpa kehilangan foto.
7. Kirim screenshot form tambah/edit, respons layanan, dan tampilan AVM.

## Kriteria terima

- Form tambah lapangan tidak lagi mengirim harga `0` tanpa sepengetahuan
  pengguna.
- Harga dasar/coret/khusus tampil dan bisa diedit.
- Update nama saja tidak mengosongkan harga.
- Galeri gambar bisa ditambah, dilihat, dan diurutkan; update nama saja tidak
  menghapus foto selain gambar utama.
- Semua bukti memakai layanan sandbox asli (`api.fitcitypadel.com`), bukan
  mock.
