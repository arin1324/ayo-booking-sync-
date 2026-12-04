# Prompt Lanjutan untuk Agen Dashboard — Atur Sesi (4 Des 2026)

Tempelkan isi dokumen ini setelah laporan “gerbang + jam”. Dokumen ini
melengkapi `PROMPT_AGEN_DASHBOARD_2026-12-04_ATUR_SESI.md`, bukan menggantinya.

## Status

Laporan terakhir (gerbang `gerbangLapanganAyo()`, warisan `ayo_field_id` untuk
jam tambahan, teks legacy, 365 pytest / 652 npm) **diterima sebagai perbaikan
pengaman**, tetapi **belum menjawab keluhan utama pemilik**:

- saat memindahkan jadwal, pilihan lapangan masih **A–F (master lokal)**;
- beberapa halaman menampilkan **nama lapangan kosong**;
- halaman Atur Sesi belum bisa dipakai.

Gerbang yang memeriksa `/fields` tidak membuktikan dropdown dan view sudah
memakai `/fields`.

## Yang harus dikerjakan dan dibuktikan

Jawab dulu satu pertanyaan ini dengan jelas:

> Apakah halaman Atur Sesi (termasuk dialog Pindah jadwal) sekarang memanggil
> `GET /fields`? Sebutkan nama file dan fungsi yang dipakai, dan test halaman
> yang membuktikannya.

Lalu kirim bukti untuk:

1. **Dropdown Atur Sesi** menampilkan 9 lapangan sandbox (ID `1664+`/`1686+`),
   bukan A–F. Screenshot halaman, bukan hanya unit test.
2. **Nama lapangan tidak kosong** di daftar/agenda coaching. Sertakan
   `SHOW CREATE VIEW ayo.v_coaching_live;` dan `SHOW CREATE VIEW ayo.v_coaching_sheet;`
   setelah diperbaiki. View harus memakai mirror env aktif, bukan
   `coaching_lapangan`, dan menampilkan `Lapangan #<id>` bila nama belum ada.
3. **Reschedule lewat `POST /bookings/{order_detail_id}/replace`**, bukan
   cancel+create terpisah. Sertakan body request dan respons yang memuat
   `cancelled` dan `created`, dengan `order_detail_id` dari baris slot.
4. **`SHOW CREATE TABLE ayo.coaching_sesi_slot;` + 3 baris terakhir.** Pastikan
   `ayo_field_id`, `order_detail_id`, `booking_id`, `source_ref` tersimpan per
   slot, dengan `UNIQUE (sesi_id, slot_index)` dan `UNIQUE (env, source_ref)`.
5. **`grep -rn "coaching_lapangan" backend/ dashboard/`** — tidak boleh ada
   query aktif untuk halaman coaching.
6. **Test yang belum disebut:**
   - `/fields` 503/timeout → tombol simpan dan reschedule tertutup, tanpa
     fallback dan tanpa `field_id` tebakan;
   - reschedule dua slot → hanya baris slot yang dipilih berubah;
   - `409 slot_taken` → slot lama tidak berubah;
   - fallback nama `Lapangan #<id>` saat nama belum ada di mirror.

## Batasan

- Jangan deploy production. Semua uji di `AYO_ENV=sandbox`.
- Jangan mengubah kontrak layanan. `422 field_unknown`/`field_inactive` adalah
  validasi Dashboard; layanan tetap memakai `404 not_found`.
- Jangan menyentuh menu Dashboard dan Analisis.
- Jangan menaruh token, `X-API-Key`, atau data pelanggan di log/test.

## Cara menjawab

Pilih salah satu, jangan mencampur:

- **“Sudah”** → sertakan keenam bukti di atas.
- **“Belum”** → sebutkan item mana yang belum, dan jangan menyatakan Atur Sesi
  selesai.
