# Lanjutan 4 — Editor Ubah harga & bukti live

Laporan “Selesai” untuk harga lanjutan diterima. Pemetaan opsi 3 dan payload
sudah benar. Ada satu pekerjaan lanjutan dan satu bukti live.

## Pekerjaan lanjutan: dialog Ubah jangan textarea JSON

Dialog **Ubah** masih memakai textarea JSON. Pemilik minta disamakan dengan
halaman Tambah:

- Pakai editor terstruktur yang sama (`HargaEditor`) untuk Harga spesial dan
  Harga libur.
- Hapus textarea JSON dari dialog Ubah agar pengguna tidak pernah menempel JSON.
- Endpoint tetap `PATCH /fields/{field_id}`; tidak ada endpoint baru.
- Bentuk kirim tetap sama: `specific_prices` string JSON, `holiday_prices`
  kunci berindeks (dibangun server Dashboard), hari tutup tanpa `hours`.

Bentuk baca yang diterima dari layanan sekarang **sudah dinormalkan**:

- `specific_prices[]` memuat `special_price_slots[]` + `days[]` (bukan
  `day_slot`), plus `id`/`field_specific_price_history_id`/`is_priority` bila
  ada.
- `holiday_prices[]` memakai bentuk tulis (`holiday_price_data[]`, `times[]`,
  `time_slots[]`).

Jadi editor Ubah bisa langsung memetakan data itu tanpa mem-parsing `day_slot`.

Uji yang diminta:

1. Buka lapangan yang sudah punya harga spesial + libur lewat dialog Ubah;
   pastikan nilainya tampil di editor terstruktur (bukan JSON).
2. Ubah satu harga, simpan, baca balik `GET /fields/{id}` → nilainya berubah.
3. Ubah nama saja → kedua harga tidak berubah.

## Bukti live yang belum

Mock sudah membuktikan rantai Dashboard. Tinggal satu create/read-back ke
layanan asli:

- Gunakan lapangan **baru** hasil create (jangan seed `1664–1669`; seed
  menolak update).
- Isi 1 harga spesial + 1 harga libur, simpan.
- Baca balik `GET /fields/{field_id}`; lampirkan JSON keduanya.
- Tampilkan lapangan itu di AVM sandbox (screenshot) bila memungkinkan.

## Deploy

```bash
sudo ops/deploy.sh
sudo ops/deploy-dashboard.sh
sudo ops/verify_deploy.sh
sudo ops/verify_dashboard.sh
```

## Catatan

- Pemilik akan restart VPS-API agar normalisasi bentuk baca aktif.
- Jangan mengubah kontrak API; jangan memanggil AVM langsung; jangan menaruh
  kunci di browser/log/test.
