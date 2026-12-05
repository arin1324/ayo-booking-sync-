# Lanjutan 6 — Perbaiki gambar di skrip live

Penyebab `502 ayo_unavailable` sudah ditemukan: **PNG 1×1 di skrip live tidak
bisa didekode AVM**. AVM membalas HTML:

```text
Failed to decode data from file "...probe.png" as image format "image/png"
```

Create lewat layanan **berhasil** dengan PNG 16×16 valid. Jadi API create
sudah benar; yang salah hanya file gambar uji.

## Yang perlu diubah

Ganti PNG 1×1 di `tools/ayo_field_harga_live.sh` dengan PNG 16×16 valid.
Base64 berikut bisa dipakai:

```text
iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAF0lEQVR4nGP4z8BAEiJN9aiGUQ1DSgMAkPn/Afnh+ngAAAAASUVORK5CYII=
```

Atau gunakan file PNG asli. Jangan memakai PNG 1×1/minimal.

## Uji ulang

1. Jalankan `sudo tools/ayo_field_harga_live.sh`.
2. Pastikan create → baca balik harga spesial/libur → PATCH nama saja.
3. Kirim seluruh keluaran skrip.

## Catatan

- Layanan kini membalas `422 ayo_rejected` dengan pesan gambar tidak valid
  untuk kasus ini, bukan lagi 502.
- Lapangan baru hasil uji boleh dipakai; lapangan seed `1664–1669` tidak bisa
  diubah.
- Jangan mengubah VPS-API dan jangan memakai Open API untuk field.