# Prompt Agen Dashboard — Link Pembayaran Tidak Muncul Setelah Simpan

Dokumen ini **berdiri sendiri**. Fokus: setelah booking berhasil dan payment
link dibuat, dashboard tidak menampilkan URL link (padahal link sudah ada di
AYO/AVM).

## Aturan wajib (baca sebelum mengubah kode)

1. Cek dulu: `git status --short` dan `git log --oneline -5`. Jika ada
   perubahan belum di-commit yang bukan milik Anda, **berhenti dan laporkan**.
   Jangan `git reset`, `git checkout --`, atau menimpa perubahan orang lain.
2. Tulis daftar file yang akan diubah sebelum mulai. Jangan menyentuh file di
   luar daftar.
3. Satu agen, satu working tree. Jangan mengerjakan dua tugas yang menyentuh
   file sama secara paralel.
4. Kerjakan berurutan; satu commit kecil per tujuan. Jangan mencampur tugas.
5. Jangan mengubah kontrak API, payload, rahasia, `.env`, atau token.
6. Selesai: laporkan file yang berubah, commit hash, perintah test + hasil,
   dan bukti (screenshot/log). Jangan klaim selesai tanpa bukti.
7. Ragu atau menemukan perilaku tak terduga: berhenti dan bertanya; jangan
   menebak.
8. Sebelum commit, jalankan `git diff --cached --name-status`. Commit hanya
   bila isinya persis file tugas. Jika ada file lain ter-stage, **hentikan
   dan laporkan**; jangan commit.

## 0. Checkpoint sebelum mulai (wajib untuk repo dashboard ini)

Repo punya banyak perubahan belum di-commit (ratusan entri), termasuk
penghapusan cek TNC yang sudah selesai. **Jangan** `git add -A`, **jangan**
commit semua, dan **jangan** reset.

1. Backup dulu file tugas:

   ```bash
   FILES="backend/api/internal/ayo_sync.py \
   backend/api/internal/schedule_order.py \
   backend/api/internal/schedule_reservation.py \
   dashboard/app/api/internal/schedule/route.ts \
   dashboard/components/internal/schedule/BookingDetail.tsx \
   dashboard/components/internal/schedule/BuatReservasiForm.tsx \
   dashboard/lib/internal/booking.ts"
   tar -czf /tmp/checkpoint-schedule-$(date +%Y%m%d-%H%M).tar.gz $FILES
   ```

2. Commit **hanya** file tugas sebagai checkpoint:

   ```bash
   git add $FILES
   git commit -m "checkpoint: modul schedule sebelum perbaikan link pembayaran" \
     -m "Termasuk penghapusan cek TNC yang sudah ada di working tree"
   git rev-parse --short HEAD
   ```

3. `models.py`/`routes.py` **tidak** termasuk checkpoint dan **tidak** boleh
   diubah untuk tugas ini. Biarkan perubahan yang ada apa adanya.
4. Jika pre-commit hook gagal, **jangan** `--no-verify`; laporkan errornya.
5. Laporkan commit hash checkpoint sebelum melanjutkan.

## 1. Gejala yang dilaporkan

Data nyata:

- Order `SO-20261207-0001`, 3 sesi, 8 Des 2026, total Rp450.000.
- Semua sesi **Tersimpan**.
- Payment link **sudah ada**: `#1951514`, status `PENDING`
  ("Menunggu bayar"), kedaluwarsa `2026-12-08 23:41:40`.
- Link dibuat **7 Des 2026 23:41 WITA**; sesi dimainkan **8 Des 2026**.
- Dashboard:
  - panel hasil: *"Link pembayaran belum terbentuk."*;
  - blok Pembayaran: *"Belum ada tautan pembayaran untuk order ini."*;
  - tidak ada tombol Salin/WA/QR, padahal link ada di AVM.

## 2. Akar masalah (dua bug terpisah)

### Bug A — `url` dianggap syarat sukses create

`POST /payment-links` **tidak** mengembalikan `url` (AYO juga tidak). Respons
create yang sukses hanya berisi `payment_link_id`, `expired_date`, `status`,
dan `message`.

Dashboard salah menganggap create gagal bila `url` tidak ada, lalu menampilkan
"belum terbentuk" — padahal `payment_link_id` sudah diterima.

**Sukses create = `payment_link_id` ada.** Bukan `url`.

### Bug B — daftar link difilter dengan tanggal main

`GET /payment-links` memfilter `start_date`/`end_date` berdasarkan **tanggal
link dibuat/transaksi**, **bukan** tanggal main.

Link `#1951514` dibuat 7 Des, sesi 8 Des. Dashboard mencari dengan tanggal
**8 Des** → kosong → dianggap tidak ada link.

## 3. Yang harus diubah

### 3.1 Jangan memakai `url` sebagai syarat sukses

- Setelah `POST /payment-links` atau `POST /payment-links/multiple`, periksa
  `payment_link_id`. Bila ada → **sukses**, walau `url` tidak ada.
- Jangan menampilkan "Link pembayaran belum terbentuk" bila
  `payment_link_id` sudah diterima.
- `duplicate: true` juga berarti **sukses** (link sudah pernah dibuat). Lanjut
  ambil URL-nya.

### 3.2 Ambil URL dengan tanggal pembuatan link

Setelah create sukses, panggil:

```
GET /payment-links
  ?start_date=<tanggal link dibuat, WITA>
  &end_date=<tanggal link dibuat, WITA>
  &status=all
  &start_from=0
  &limit=50
```

Lalu cari item dengan `payment_link_id === <hasil create>`.

Aturan tanggal:

- Pakai **tanggal pembuatan link**, bukan tanggal sesi.
- Link yang **baru dibuat pada request ini** dicari dengan tanggal **hari ini
  (WITA) ±1 hari**, bukan tanggal order. Tanggal order hanya untuk link lama
  yang belum punya `link_created_at`/URL tersimpan.
- **Tidak wajib** menyimpan `link_created_at`. Bila order sudah punya kolom
  itu, boleh diisi dari `created_at` item daftar (sudah **WITA**; jangan
  konversi ulang). Pada tugas ini **jangan** membuat kolom/migrasi baru dan
  **jangan** mengubah `models.py`/`routes.py` hanya untuk ini.
- Bila `link_created_at` tidak ada (termasuk order lama), pakai tanggal
  `order.created_at` dalam **WITA**, dengan jendela **±1 hari**:

  ```
  start_date = tanggal(order.created_at WITA) - 1 hari
  end_date   = tanggal(order.created_at WITA) + 1 hari
  ```

  Jendela ini menutup kasus order dibuat 23:59 lalu link dibuat 00:01.
- Jangan memakai `session.date`, `booking_date`, atau tanggal main.

Contoh query untuk kasus nyata:

```
GET /payment-links?start_date=2026-12-07&end_date=2026-12-07&status=all&limit=50
```

### 3.3 Retry satu kali

Daftar AYO bisa terlambat sesaat setelah create.

- Bila item belum ditemukan, tunggu ±1,5 detik, panggil **sekali** lagi.
- Bila request daftar **gagal** (bukan kosong), tampilkan `error.message` dari
  layanan; jangan menyimpulkan "belum ada link".
- Bila tetap tidak ditemukan: **jangan** menyimpulkan "belum terbentuk".
  Tampilkan: *"Link #1951514 tercatat. Daftar link belum memuat URL. Coba
  Muat ulang."* + tombol **Muat ulang**.
- Jangan membuat link baru hanya karena URL belum ketemu; create ulang bisa
  ditolak/duplikat.

### 3.4 Panel hasil setelah Simpan

Tampilkan satu status yang konsisten:

| Kondisi | Tampilan |
|---|---|
| Create sukses + URL ketemu | `Link #1951514` + status + **Salin / WA / QR** |
| Create sukses + URL kosong | `Link #1951514` + status + *"URL belum tersedia"* + **Muat ulang** |
| Create sukses + belum ketemu di daftar | `Link #1951514` + *"Daftar link belum memuat"* + **Muat ulang** |
| Create gagal | `error.message` dari layanan, apa adanya |

- Jangan menampilkan dua pesan bertentangan ("satu link dibuat" **dan**
  "belum terbentuk").
- Jangan menampilkan `url` kosong sebagai tombol aktif.
- Jangan menampilkan `random_token` sama sekali.

### 3.5 Halaman detail / daftar order (sumber utama, bukan panel sementara)

Panel **"Order tersimpan"** hanya tampil sekali setelah Simpan. Setelah panel
itu ditutup, link **wajib** tetap bisa dibuka dari **detail/accordion order**
di tab Booking.

Saat detail order dibuka:

- Bila order punya `payment_link_id`, **selalu** ambil URL lewat langkah 3.2
  (sekali otomatis; tombol **Muat ulang** untuk manual).
- Blok Pembayaran menampilkan link yang sama seperti panel hasil.
- Teks *"Belum ada tautan pembayaran untuk order ini"* **hanya** boleh muncul
  bila `payment_link_id` benar-benar tidak ada.

#### Tabel keadaan blok Pembayaran

| Keadaan | Yang ditampilkan | Tombol |
|---|---|---|
| Belum pernah ada link | "Belum ada link pembayaran" | **Buat Link Pembayaran** |
| `PENDING` + URL ada | `Link #1951514`, status **Menunggu bayar**, kedaluwarsa, URL | **Salin / WA / QR**, **Muat ulang** (sekunder) |
| `PENDING` + URL belum termuat | `Link #1951514`, status, "URL belum tersedia" | **Muat ulang** |
| `FAILED` / `CANCELLED` (termasuk kedaluwarsa) | `Link #1951514`, status **Kedaluwarsa** / **Dibatalkan** | **Buat Link Baru** (utama) |
| Order semua sesinya dibatalkan | "Order dibatalkan" | **Tidak ada** tombol link |
| Gagal memuat daftar link | `Link #1951514`, "Gagal memuat link" | **Muat ulang** |

Aturan label dan tombol:

- **`Buat Link Baru` hanya boleh muncul bila sudah ada link lama yang
  `FAILED`/`CANCELLED` DAN masih ada sesi aktif.** Jangan tampilkan saat
  `PENDING`, saat URL belum termuat, saat daftar gagal dimuat, atau saat
  seluruh sesi order sudah dibatalkan.
- Bila belum pernah ada link sama sekali, labelnya **"Buat Link Pembayaran"**,
  bukan "Buat Link Baru".
- Jangan memakai create sebagai cara mengambil link. Create hanya untuk
  membuat link baru setelah link lama tidak bisa dipakai.
- Tombol **Buat Link Baru** wajib meminta konfirmasi dan menyebut link lama
  (mis. *"Link #1951514 sudah kedaluwarsa. Buat link baru untuk 3 sesi?"*).
- Sebelum create, cek daftar dengan tanggal pembuatan link (3.2), bukan
  tanggal main.
- Setelah create dari tombol ini, terapkan 3.1–3.4.

### 3.6 Jangan menebak URL

- Jangan menyusun URL dari `random_token`, `transaction_number`, atau pola
  apa pun.
- Satu-satunya sumber URL adalah field `url` dari `GET /payment-links`.
- Bila `url` kosong: tampilkan status "URL belum tersedia" dan minta operator
  membuka AVM. Jangan mengarang link.

### 3.7 Keamanan

- `url` **boleh** disimpan di kolom server-side yang sudah ada
  (`schedule_order.payment_url`) karena endpoint QR membacanya. Jangan
  mengubah `routes.py`/endpoint QR pada tugas ini.
- Yang **dilarang**: menyimpan URL di browser (`localStorage`/`sessionStorage`),
  log, report, atau menyimpan `random_token`.
- Jangan log `random_token`, `phone`, atau header `X-API-Key`.
- Jangan memanggil AYO langsung; semua lewat layanan.

## 4. Pseudocode

```ts
// 1. create
const created = await postPaymentLink(payload); // single atau multiple
if (!created?.payment_link_id) {
  throw new Error(created?.error?.message ?? "Link tidak bisa dibuat.");
}

// 2. cari URL berdasarkan tanggal pembuatan link
async function cariLink(id: number, tanggalWita: string) {
  const qs = new URLSearchParams({
    start_date: tanggalWita,
    end_date: tanggalWita,
    status: "all",
    start_from: "0",
    limit: "50",
  });
  const res = await apiGet(`/payment-links?${qs}`);
  return res.links.find((l) => l.payment_link_id === id) ?? null;
}

let link = await cariLink(created.payment_link_id, tanggalLinkWita);
if (!link) {
  await sleep(1500);
  link = await cariLink(created.payment_link_id, tanggalLinkWita);
}

// 3. state hasil
setHasil({
  total: order.total_price,
  linkId: created.payment_link_id,
  status: link?.status ?? "PENDING",
  url: link?.url || null,       // null = belum tersedia
  linkCreatedAt: link?.created_at ?? null,
});
```

`tanggalLinkWita` diambil dari `created_at` daftar (sudah WITA). Bila belum
ada, pakai tanggal `order.created_at` WITA ±1 hari (lihat 3.2).

## 5. Yang tidak boleh diubah

- Jangan mengubah payload create (`amount`/`amounts`, `expired_in`, `confirm`,
  `source_ref`, `order_ref`).
- Jangan mengubah endpoint layanan.
- Jangan mengubah `models.py`/`routes.py` atau skema database pada tugas ini;
  `link_created_at` tidak wajib disimpan.
- Jangan menambah input harga atau mengubah total order.
- Jangan menyentuh alur cancel/rekonsiliasi pada tugas ini.
- Jangan menghapus/mereset perubahan yang belum di-commit milik orang lain.

## 6. Bukti yang diminta

1. Reproduksi dengan data uji setara: order 3 sesi, link dibuat 7 Des, sesi
   8 Des. Jika `#1951514` masih ada, gunakan itu; jika sudah dibatalkan,
   gunakan fixture E2E. **Jangan membuat booking baru hanya untuk uji ini.**
2. Tunjukkan request yang dikirim dashboard (tanpa `X-API-Key`/token):

   ```
   GET /payment-links?start_date=2026-12-07&end_date=2026-12-07&status=all&limit=50
   ```

   dan bahwa `#1951514` ditemukan.
3. Screenshot blok Pembayaran di **detail/accordion order** setelah panel
   "Order tersimpan" ditutup: `#1951514`, status, kedaluwarsa, tombol
   **Salin / WA / QR**, dan **tidak ada** tombol **Buat Link Baru**.
4. Screenshot panel hasil setelah Simpan: tidak ada lagi pesan "belum
   terbentuk" bila link sukses.
5. Bukti keadaan `FAILED`/`CANCELLED` (boleh dengan data uji/simulasi):
   tombol **Buat Link Baru** muncul dengan konfirmasi yang menyebut link lama.
   Saat `PENDING`, tombol itu **tidak muncul**.
6. `grep` membuktikan tidak ada `url`/`random_token` yang di-log atau
   disimpan.
7. Test suite lulus.

## 7. Yang harus dilaporkan bila URL kosong

Bila `GET /payment-links` mengembalikan `#1951514` tetapi `url` bernilai
kosong, **berhenti dan laporkan**:

- ID link, status, `created_at`, `url` kosong (jangan cetak `random_token`);
- jangan menebak URL;
- pemilik akan menanyakan ke AYO cara memperoleh URL link yang benar.
