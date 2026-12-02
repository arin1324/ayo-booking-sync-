# Instruksi untuk Agen Dashboard — Selaraskan Cek Ketersediaan dengan Mode Sandbox

Dokumen ini untuk agen yang memelihara **aplikasi dashboard** (server terpisah),
bukan layanan `ayo-sync`. Tujuannya: memperbaiki fitur "cek ketersediaan
lapangan" agar memakai daftar lapangan dari API layanan sesuai mode aktif.

## 1. Konteks (jangan diubah tanpa persetujuan pemilik)

- Layanan `ayo-sync` di VPS sedang berjalan dengan `AYO_ENV=sandbox`.
- Artinya `GET /fields`, `GET /schedule`, dan `GET /schedule/availability*`
  menyajikan **data sandbox** (venue uji `1330`), bukan produksi.
- Sinkron kalender **produksi tetap berjalan di latar** (untuk data saat
  kembali ke mode production), tetapi **tidak ditampilkan** di dashboard saat
  mode sandbox.
- Jangan menyentuh server layanan, database, atau `/etc/ayo-sync`.

## 2. Gejala yang dilaporkan

- Fitur cek ketersediaan lapangan di dashboard menampilkan **error/aneh**.
- Penyebab terverifikasi: dashboard mengirim **`field_id` produksi**
  (`10479`–`10484`) atau daftar lapangan lama/cache, padahal mode sandbox hanya
  mengenal `1664`–`1669` dan `1686`–`1688`.
- Endpoint membalas `"status": "unknown"` untuk `field_id` yang tidak ada di
  `GET /fields`. Contoh nyata:
  - `field_id=1664` → `{"status":"available", ...}` (benar)
  - `field_id=10479` → `{"field_id":10479,"name":"","status":"unknown"}` (salah konteks)

## 3. Kontrak API (satu-satunya sumber kebenaran)

Semua request memakai header `X-API-Key: <kunci layanan>`.

| Endpoint | Kegunaan |
|---|---|
| `GET /fields` | **Daftar lapangan lingkungan aktif.** Ini sumber `field_id` yang sah. |
| `GET /schedule?from=YYYY-MM-DD&to=YYYY-MM-DD` | Booking pada rentang tanggal. |
| `GET /schedule/availability?date=YYYY-MM-DD&time=HH:MM[&duration=..][&field_id=..]` | Status satu slot per lapangan. |
| `GET /schedule/availability/day?date=YYYY-MM-DD[&duration=..][&field_id=..]` | Slot per jam sepanjang hari. |

Contoh `GET /fields` (mode sandbox):
```json
{"fields":[
  {"field_id":1664,"name":"Padel #1","sport":"Padel","session_duration":60,"open_time":"00:00","close_time":"23:59"},
  {"field_id":1665,"name":"Padel #2","sport":"Padel","session_duration":60,"open_time":"00:00","close_time":"23:59"}
]}
```

Contoh `GET /schedule/availability?date=2026-12-02&time=18:00&field_id=1664`:
```json
{"date":"2026-12-02","time":"18:00","duration_minutes":60,
 "data_age_seconds":3,"data_source":"live",
 "fields":[{"field_id":1664,"name":"Padel #1","status":"available"}]}
```

Nilai `status`: `available`, `booked`, `past`, `unknown`.
`unknown` berarti `field_id` tidak dikenal pada mode aktif → **jangan dianggap
tersedia**; muat ulang daftar lapangan.

## 4. Perbaikan yang harus dilakukan di dashboard

1. **Hapus hardcode** `10479`–`10484` dan label "Lapangan A–F" dari halaman cek
   ketersediaan, form booking, filter, maupun seed data.
2. **Selalu ambil daftar lapangan dari `GET /fields`** sebelum cek ketersediaan
   atau membuat booking. Gunakan `field_id` persis dari respons.
3. **Jangan cache daftar lapangan lintas mode.** Simpan cache bersama penanda
   mode/`build` (atau cukup refetch setiap halaman dibuka). Jika mode berubah di
   server (sandbox ↔ production), dashboard harus ikut memuat ulang.
4. **Tangani `status: "unknown"`**: tampilkan pesan "Lapangan tidak dikenal;
   muat ulang daftar lapangan", lalu panggil ulang `GET /fields` dan ulangi.
   Jangan tampilkan "tersedia" untuk `unknown`.
5. **Dropdown lapangan** di semua form harus diisi dari `GET /fields`, bukan
   konstanta. Simpan `field_id` (angka), bukan nama.
6. **Jangan mencampur** data produksi dan sandbox di satu tampilan. Jika mode
   sandbox, semua daftar/jadwal/booking berasal dari endpoint yang sama (yang
   otomatis sandbox).
7. **Kosongkan cache klien** (localStorage/sessionStorage/service worker) untuk
   data lapangan agar daftar lama tidak dipakai lagi.

Contoh alur yang benar (pseudocode):
```js
const { fields } = await api.get('/fields');        // selalu segar per mode
const first = fields[0].field_id;                    // mis. 1664 (sandbox)
const res = await api.get('/schedule/availability', {
  params: { date: '2026-12-02', time: '18:00', field_id: first },
});
if (res.fields.some(f => f.status === 'unknown')) {
  // daftar lapangan basi -> refetch /fields dan ulangi
}
```

## 5. Verifikasi (wajib, laporkan bukti)

1. `GET /fields` → hanya id lingkungan aktif (sandbox `1664`+).
2. `GET /schedule/availability?...&field_id=<id dari /fields>` → `available`
   atau `booked`/`past`, **bukan** `unknown`.
3. `GET /schedule/availability?...&field_id=10479` → `unknown` (bukti id
   produksi memang ditolak saat sandbox).
4. Di DevTools → Network, pastikan request dari dashboard membawa `field_id`
   sandbox dan tidak ada `10479`.
5. Ulangi di mode production (bila diminta pemilik): `GET /fields` otomatis
   mengembalikan `10479`+; dashboard tidak perlu diubah kode.

## 6. Larangan

- Jangan hardcode `venue_id`, `field_id`, atau host AYO di dashboard.
- Jangan memanggil endpoint internal AYO langsung dari browser.
- Jangan menulis/mengubah data produksi.
- Jangan menampilkan atau menyimpan rahasia (`mobile_token`, `api_token`,
  `private_key`, `X-API-Key`) di frontend, log, atau commit.
- Jangan mengubah kode/database layanan `ayo-sync` dari sisi dashboard.

## 7. Catatan mode

- `AYO_ENV=sandbox` → `/fields` = `1664`–`1669`, `1686`–`1688`.
- `AYO_ENV=production` → `/fields` = `10479`–`10484`.
- Karena dashboard selalu membaca `/fields`, perpindahan mode **tidak** perlu
  perubahan kode dashboard; cukup pastikan cache daftar lapangan tidak menahan
  nilai lama.