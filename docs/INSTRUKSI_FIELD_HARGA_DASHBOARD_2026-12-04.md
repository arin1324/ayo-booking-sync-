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
      "is_duplicate": 0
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
    "special_notes": null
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

`field_id` di body/URL harus **angka**, bukan string.

## Yang harus diubah di Dashboard

1. **Form tambah lapangan** wajib punya input:
   - Harga dasar (`base_price`) — wajib diisi, bilangan bulat rupiah.
   - Harga coret (`strike_price`) — opsional, default `0`.
   - Harga khusus (`specific_prices`) — opsional; minimal textarea JSON atau
     baris hari/harga.
   - Catatan (`special_notes`) — opsional.
2. **Form edit** mengambil nilai awal dari `GET /fields?detail=true`, bukan
   `GET /fields` biasa. Jangan menampilkan harga kosong hanya karena memakai
   endpoint tanpa `detail`.
3. **Daftar/detail lapangan** menampilkan harga dengan format rupiah
   (`Rp150.000`). Sumbernya tetap `GET /fields?detail=true`.
4. **Kirim angka**: `base_price`/`strike_price` sebagai integer. Jangan
   mengirim `"Rp150.000"` atau `"150.000"`.
5. **Jangan mengirim `specific_prices: []` atau `holiday_prices: []` saat
   PATCH** kecuali pengguna memang mengosongkannya. Layanan mempertahankan
   nilai lokal bila kunci tidak dikirim.
6. **Jangan memakai `coaching_lapangan`/A–F** sebagai sumber daftar lapangan;
   tetap `GET /fields`.

## Verifikasi wajib (sandbox)

1. Tambah lapangan uji dari Dashboard dengan
   `base_price=150000`, `strike_price=200000`, dan satu `specific_prices`.
2. Buktikan body permintaan memuat harga (redaksi `X-API-Key`/token).
3. Buka AVM sandbox dan tunjukkan harga tersebut tersimpan.
4. Panggil `GET /fields?detail=true` dan tunjukkan harga yang sama.
5. Ubah **nama saja** lewat Dashboard, lalu buktikan harga tidak berubah di
   AVM maupun di `GET /fields?detail=true`.
6. Kirim screenshot form tambah/edit, respons layanan, dan tampilan AVM.

## Kriteria terima

- Form tambah lapangan tidak lagi mengirim harga `0` tanpa sepengetahuan
  pengguna.
- Harga dasar/coret/khusus tampil dan bisa diedit.
- Update nama saja tidak mengosongkan harga.
- Semua bukti memakai layanan sandbox asli (`api.fitcitypadel.com`), bukan
  mock.
