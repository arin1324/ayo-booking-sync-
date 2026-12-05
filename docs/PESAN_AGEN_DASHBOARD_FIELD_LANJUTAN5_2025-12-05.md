# Lanjutan 5 — Editor Ubah kosong: perbaikan parser & refresh

Gejala: dialog Ubah menampilkan Harga spesial dan Harga libur kosong, padahal
AVM punya data. Ini masalah **di Dashboard**, bukan API. Bukti respons layanan
`GET /fields/1686?refresh=true` sudah memuat:

- `specific_prices[]` dengan `special_price_slots[]` + `days[]`;
- `holiday_prices` hanya stub
  `[{"field_id":1686,"venue_id":1330,"is_deleted_all":false}]` (tanpa
  `holiday_price_data`).

## Yang harus diperbaiki

1. **Dialog Ubah wajib memanggil `GET /fields/{id}?refresh=true`** saat dibuka,
   bukan cache. Setelah itu baru render editor.
2. **Parser `specific_prices`**:
   - gunakan `special_price_slots[]` (sudah dinormalkan layanan);
   - jangan memakai `day_slot_test`;
   - `day_slot` boleh berupa array atau string; hanya fallback bila
     `special_price_slots` tidak ada;
   - `hours` boleh tidak ada pada hari tutup.
3. **Parser `holiday_prices`**:
   - `holiday_prices` bisa hanya stub tanpa `holiday_price_data`;
   - stub/array kosong harus dianggap **tidak ada skema**, bukan error;
   - jangan biarkan satu stub membuat seluruh dialog kosong.
4. **Jangan menampilkan JSON mentah**; editor tetap terstruktur.

## Bukti yang diminta

1. Buat **lapangan baru** dari Dashboard (jangan pakai 1686 yang penuh data
   probe).
2. Isi 1 harga spesial + 1 harga libur, simpan.
3. Tutup dialog, buka lagi dialog Ubah:
   - kedua harga tampil;
   - ubah satu harga, simpan, baca balik `GET /fields/{id}?refresh=true`;
   - ubah nama saja → kedua harga tetap.
4. Kirim screenshot dialog Ubah yang terisi + JSON `GET /fields/{id}`.

## Catatan

- AVM **tidak** mengembalikan `holiday_prices` di detail lapangan. Harga libur
  hanya bisa dibaca dari nilai yang pernah disimpan lewat layanan (Dashboard).
  Data lama yang diisi langsung di AVM tidak bisa diimpor lewat endpoint ini.
- Lapangan seed `1664–1669` tidak bisa diubah; gunakan lapangan baru.
- Jangan mengubah VPS-API, jangan memanggil AVM langsung, jangan menaruh kunci.