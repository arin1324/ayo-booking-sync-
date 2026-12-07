# Prompt Agen Dashboard — Tampilkan gambar lapangan dari `image_url` (7 Des 2026)

Untuk agen dashboard. Layanan kini menyertakan URL gambar penuh; dashboard
tinggal memakainya.

## 0. Kontrak baru dari layanan

`GET /fields?detail=true` dan `GET /fields/{field_id}` menambahkan:

```json
{
  "field_id": 1686,
  "image_id": 2440,
  "image_url": "https://asset.ayo.co.id/image/venue-field/179603346785731.programming1.jpg.jpg",
  "images": [
    { "id": 2440, "image": "image/venue-field/179603346785731.programming1.jpg.jpg",
      "url": "https://asset.ayo.co.id/image/venue-field/179603346785731.programming1.jpg.jpg" }
  ],
  "image_ids": [2440]
}
```

- `images[].url` = URL penuh tiap gambar (basis `AYO_IMAGE_BASE_URL`, bawaan
  `https://asset.ayo.co.id`). Bisa `null`/tidak ada.
- `image_url` = URL gambar utama (padanan `image_id`), bisa `null`.
- `image` tetap path relatif dari AYO; jangan dipakai langsung sebagai `src`.

## 1. Aturan tampilan

1. **Gunakan `images[].url`** untuk galeri, urut sesuai `image_ids`. Jangan
   menyusun URL sendiri dan jangan hardcode `asset.ayo.co.id` — pakai yang
   dikirim layanan.
2. **Gambar utama**: `image_url`, atau gambar pertama yang punya `url`.
3. **Fallback**: bila `url` null (mis. path `assets/img/field-default.jpg` yang
   merupakan aset bawaan aplikasi AYO, bukan file server), tampilkan **gambar
   default milik dashboard**. Jangan membuat URL ke `asset.ayo.co.id/assets/...`
   (404).
4. **Gambar rusak** (`onError`): tampilkan placeholder default, jangan layout
   pecah.
5. Jangan mengubah logika unggah/urut gambar yang sudah ada (`images[n]` untuk
   file baru, `image_ids` untuk urutan). Ini hanya soal menampilkan.

## 2. Cermin (mirror) dashboard

Halaman field memakai `"sumber":"cermin"`. Pastikan sinkronisasi cermin
menyimpan `image_url` dan `images[].url` (atau minimal `images[].url`) dari
`GET /fields?detail=true`, agar halaman list/detail tidak perlu memanggil
layanan berulang.

## 3. Verifikasi

- Lapangan **1686** → gambar tampil dari `https://asset.ayo.co.id/image/venue-field/…`.
- **Padel #1–#6** (aset default) → tampil gambar default dashboard, tanpa request
  ke URL 404.
- `image_ids` multi-gambar → urutan tampil sesuai `image_ids`.
- Tidak ada `X-API-Key` di URL gambar; gambar bersifat publik (bukan rahasia).

## 4. Catatan

- Layanan sudah di-restart 7 Des 2026 21:45 WITA, jadi `GET /fields?detail=true`
  sudah memuat `image_url`. Bila sebuah lapangan belum punya URL, cek
  `POST /fields/sync` atau `GET /fields/{id}?refresh=true` lebih dulu.
- Bila host aset production berbeda, layanan bisa diatur lewat
  `AYO_IMAGE_BASE_URL`; dashboard tidak perlu berubah.
- Laporkan bukti (field dengan URL gambar + field default) tanpa mencetak
  rahasia.
- Uji cepat read-only: `sudo -u ayo bash /tmp/opencode/check-live-contract.sh`
  (jalankan di VPS, bukan di server dashboard).