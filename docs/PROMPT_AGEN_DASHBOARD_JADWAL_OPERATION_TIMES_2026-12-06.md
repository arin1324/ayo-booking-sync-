# Prompt Agen Dashboard — Ganti sumber jam SEMUA tampilan jadwal (6 Des 2026)

Untuk agen yang mengerjakan dashboard. Baca sampai selesai sebelum mengubah kode.
Konteks: layanan AYO Booking Sync baru mengubah **sumber jam**. Tugas Anda **bukan
hanya grid** — **semua yang berbentuk jadwal** di dashboard harus ikut memakai
sumber baru.

---

## 0. Ringkas masalah

Selama ini dashboard mengambil jam buka/tutup dari **satu** pasangan
`open_time`/`close_time` pada `GET /fields`. Itu salah karena jam venue **per hari**
(Minggu bisa beda dari Senin–Sabtu) dan bisa **lebih dari satu rentang** dalam sehari.
Akibatnya: hari Minggu yang tutup 21:00 tampil "sampai 22:00", dan slot
`21:00–22:00` muncul sebagai "Tak diketahui" padahal memang tidak ada sesi di jam itu.

**Sumber yang benar sekarang: `GET /schedule/availability/day`** (jam efektif per
tanggal), bukan `GET /fields`.

Dilarang:
- Menghitung jam dari `fields.open_time`/`fields.close_time` (kecuali sebagai
  fallback yang dijelaskan di §4).
- Hardcode rentang seperti 06–23 atau cadangan 07/22.
- **Opsi "probe per jam"** (memanggil `/schedule/availability` per jam untuk slot yang
  kosong) — jangan. Kalau slot tidak ada di rentang, itu memang tidak ada sesinya.
- Menghubungi AYO langsung. Hanya API layanan dengan header `X-API-Key`.

---

## 1. Kontrak API yang harus dipakai

### 1.1 `GET /schedule/availability/day`

Query: `date=YYYY-MM-DD`, `duration` (opsional, menit), `field_id` (opsional, boleh diulang).

Respons:

```json
{
  "date": "2026-12-06",
  "data_age_seconds": 12,
  "data_source": "cache",
  "schedule_source": "operation_times",
  "schedule_updated_at": "2026-12-06T05:00:00Z",
  "hours": [ { "open": "08:00", "close": "21:00" } ],
  "fields": [
    {
      "field_id": 1664,
      "name": "Padel #1",
      "slots": [
        { "start": "08:00", "end": "09:00", "status": "available" },
        { "start": "09:00", "end": "10:00", "status": "booked" }
      ]
    }
  ]
}
```

Arti field:

| Field | Arti |
|---|---|
| `schedule_source` | `"operation_times"` = jam dari jadwal operasional venue (acuan utama). `"fields"` = cache belum ada, layanan memakai jam lapangan (fallback). |
| `schedule_updated_at` | Waktu cache jadwal AYO disegarkan (bisa dipakai menampilkan "Jadwal per …"). |
| `hours` | Daftar rentang jam efektif **untuk tanggal itu** (venue-level; sama untuk semua lapangan). **Bisa lebih dari satu objek.** Contoh hari dengan istirahat: `[{"open":"08:00","close":"12:00"},{"open":"16:00","close":"22:00"}]`. Bila `schedule_source="fields"`, `hours` tidak ada. |
| `fields[].slots[]` | Slot sesi per lapangan **hanya di dalam** `hours`. `status`: `past`, `closed`, `unknown`, `booked`, `available`. |

Catatan status (jangan diubah artinya):
- `available` = bisa dipesan; `booked` = terisi; `past` = sudah lewat;
  `closed` = di luar jam; `unknown` = lapangan tak dikenal atau data basi.
- Slot yang **tidak ada** di `slots[]` karena di luar `hours` berarti **tidak ada sesi**
  — jangan ditandai "Tak diketahui", jangan dipaksa muncul.

### 1.2 `GET /operation-times` (halaman Atur hari & jam — tetap seperti sekarang)

Sumber editor jadwal: `regular` (per hari) + `specific` (per tanggal). Jangan dipakai
untuk membangun grid booking; grid memakai §1.1.

### 1.3 `GET /meta`

Selalu baca `env` (`sandbox`/`production`) dan cocokkan dengan header `X-AYO-Env`
sebelum menulis mirror lokal. Jangan menebak dari ID lapangan (sandbox `1664+`,
production `10479+`).

---

## 2. Cakupan: SEMUA permukaan berbentuk jadwal

Ganti sumber jam di **setiap** tempat berikut (cari, jangan hanya yang terlihat):

1. **Halaman Schedule** (`/internal/schedule`): grid jam × lapangan **dan** KPI
   kapasitas. KPI kapasitas = jumlah sesi (`slots`) di dalam `hours`, bukan
   `(max(close) − min(open)) × jumlah lapangan`.
2. **Form Tambah/Edit reservasi**: daftar pilihan jam main (dropdown/chip/slot).
   Hanya tawarkan jam yang berada di dalam `hours` untuk **tanggal yang dipilih**.
   Saat tanggal berubah, `hours` **dan** status slot ikut berubah (panggil ulang §1.1
   untuk tanggal baru).
3. **Detail/edit booking** yang menampilkan atau mengubah jam.
4. **Kalender/agenda** (mingguan/bulanan) yang menyusun baris per jam.
5. **Widget "jam tersedia"/"ketersediaan hari ini"** dan sejenisnya.
6. **Laporan/CRM** yang menampilkan pita jam, okupansi per jam, atau "kapasitas hari".
7. **Validasi formulir**: cek `start`/`end` berada di **dalam satu** rentang `hours`
   yang sama sebelum mengirim; jangan mengizinkan slot melintasi jeda antar rentang.
8. **Fungsi bantu** seperti `listSlot()`, `jamTutup()`, `jamBuka()`, `bangunHari()`,
   `daftarSlot()` — ganti agar menerima `hours`/`slots` dari §1.1.

Aturan implementasi:
- Satu panggilan `/schedule/availability/day?date=…` per tanggal yang ditampilkan
  (satu per hari, bukan per jam, bukan per lapangan).
- Bangun grid/label dari `hours`/`slots[]` respons itu.
- Bila `schedule_source="fields"` (fallback), baru pakai `open_time`/`close_time`
  dari `GET /fields` seperti perilaku lama — tetapi tetap tampilkan penanda bahwa
  jadwal venue belum tersinkron.
- Jangan menandai slot di luar `hours` sebagai "Tak diketahui"; sembunyikan atau
  tandai "Tutup".

---

## 3. Contoh yang benar (sandbox)

Untuk tanggal **Minggu 2026-12-06** → `hours = [{open:08:00, close:21:00}]`:
- Grid jam = `08:00` s/d `20:00` (slot terakhir `20:00–21:00`). **Tidak ada** baris
  `21:00`. Titik.

Untuk hari kerja (mis. Senin) → `hours = [{open:08:00, close:22:00}]`:
- Grid jam = `08:00` s/d `21:00` (slot terakhir `21:00–22:00`).

Jadi perbedaan per hari itu **wajar**, bukan bug. Jangan "menyeragamkan" dengan
mengambil nilai maksimum dari `/fields`.

---

## 4. Verifikasi (bukti sebelum lapor)

1. `GET /fields` dan `GET /schedule/availability/day` **pada saat yang sama**; tempel
   `env`, `open_time`, `close_time`, `schedule_source`, `hours`, slot pertama/terakhir.
2. Halaman Schedule untuk:
   - hari Minggu → baris terakhir `20:00` (tutup `21:00`),
   - hari kerja → baris terakhir `21:00` (tutup `22:00`).
3. Form reservasi: memilih tanggal Minggu hanya menawarkan slot sampai `20:00`;
   memilih hari kerja sampai `21:00`. Tidak ada "Tak diketahui".
4. KPI kapasitas: jumlah sesi Minggu = 13 × jumlah lapangan (bukan 14).
5. Tidak ada panggilan `/schedule/availability` per jam (cek log/network).

---

## 5. Yang harus dilaporkan kembali

- Daftar berkas/fungsi yang diubah (termasuk yang Anda temukan lewat pencarian, bukan
  hanya yang disebut di §2).
- Bukti §4 (tanpa rahasia; jangan tempel `X-API-Key` atau URL lengkap).
- Sisa tempat yang **belum** bisa diganti dan alasannya.
- Pertanyaan bila ada kontrak yang kurang jelas — jangan menebak.

Aturan tetap: nama/telepon pelanggan tidak masuk log atau laporan; `mobile_token`
AYO tidak boleh ada di dashboard/browser; semua akses ke AYO lewat API layanan ini.
