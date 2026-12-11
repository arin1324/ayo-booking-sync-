# AGENTS.md

Panduan kerja untuk agen AI yang membangun dan merawat **AYO Booking Sync** di VPS milik pemilik.

Urutan baca: `AGENTS.md` (file ini) → `PRD.md` (apa dan kenapa) → `SPECS.md` (bagaimana).
Jika isi tiga file bertentangan, yang berlaku: AGENTS.md (aturan keselamatan) > SPECS.md > PRD.md.
Jika ragu, tanya pemilik. Jangan menebak, terutama untuk hal yang menyangkut data pelanggan, rahasia, atau server.

Versi: 1.8 (12 Desember 2026) — layanan pindah ke VPS baru (`191.222.33.85`, 4 vCPU / 5,8 GB RAM, dipakai bersama aplikasi lain); tuning mesin (uvloop + httptools, cache SQLite, threadpool API 24) dengan **satu worker** dan batas 3 request ke AYO tetap; sisanya seperti 1.7: jam ketersediaan dari `operation-times`, payment link mock + sandbox, timestamp WIB→WITA, expiry link `FAILED` tetapi reservasi tetap aktif.

---

## 1. Ringkasan proyek

Layanan kecil di VPS yang:

1. mengambil kalender booking venue milik pemilik dari AYO untuk 30 hari ke depan (rolling),
2. menyimpannya di database dan mencatat setiap perubahan booking,
3. menyediakan REST API agar aplikasi pemilik (di server lain) dapat membaca jadwal dan mengecek ketersediaan lapangan berdasarkan tanggal dan jam,
4. mengelola (menambah dan mengubah) **data lapangan** milik venue sendiri lewat dashboard pemilik, yang diteruskan ke AYO (lihat §4.2a),
5. membuat, mengubah (replace: batal lalu buat ulang), dan membatalkan **booking** lewat **AYO Open API resmi** (`create-reservation`/`cancel-reservation`) atas perintah pemilik dari dashboard; sandbox lebih dulu, production bergerbang (lihat §4.2b),
6. membuat **single payment link** dan **multiple payment link** (beberapa slot, disetujui pemilik 7 Des 2026) untuk reservasi yang sudah ada, atas perintah pemilik dari dashboard, lewat endpoint internal AYO (lihat §4.2c). **Dashboard wajib memanggil API layanan ini dan tidak boleh terhubung langsung ke AYO.**

Di luar **data lapangan** (§4.2a), **booking** lewat **Open API resmi** (§4.2b), dan **payment link** (§4.2c) di atas, layanan tidak menulis apa pun ke AYO. Penulisan booking **dimatikan secara bawaan** (`AYO_WRITE_ENABLED=false`); penulisan payment link juga **dimatikan secara bawaan** (`AYO_PAYMENT_WRITE_ENABLED=false`) dan keduanya selalu bergerbang ganda (lihat aturan keselamatan di bawah). Sumber baca kalender tetap hanya dibaca.

Data venue (bukan rahasia, tetapi jangan dipakai di luar proyek ini):

- Venue ID: `3749` (production). Sandbox AVM memakai venue `1330`.
- API produksi: `https://api.fitcitypadel.com` (Caddy, HTTPS)
- Lapangan: `10479` sampai `10484` (Lapangan A sampai F), olahraga Padel, sesi 60 menit. **Jam buka/tutup mengikuti jadwal operasional venue (`operation-times`, per hari)** — mis. Minggu bisa berbeda dari Senin–Sabtu. Jam efektif dihitung dari cache `operation_times` di jalur ketersediaan (tanpa request AYO); `fields.open_time`/`close_time` (dari kalender) hanya **fallback** bila cache kosong. Jangan di-hardcode.
- Sumber data: endpoint internal aplikasi AYO yang memakai `mobile_token` milik pemilik:
  - kalender booking: `reservations-calendar` (baca),
  - data lapangan: `venue-owner/venue-field` (baca/tulis) dan `field-list` (baca).
  - Pemilik sudah mengonfirmasi ke AYO bahwa pemakaian ini diizinkan hanya untuk venue miliknya sendiri.
- Host AVM internal diturunkan dari `AYO_ENV`: sandbox `https://beta-1.ayodev.xyz`, production `https://api-new.ayo.co.id` (bukan Open API resmi).
- Sumber ketiga (opsional, M6): daftar pelanggan di `gateway.ayo.co.id`. Izin dan cara `signature` sudah dikonfirmasi pemilik (2026-11-28, PRD OD-9 dan OD-10); fitur tetap mati sampai validasi terkontrol.

## 2. Lingkungan

- VPS Ubuntu Server. Server produksi saat ini: **4 vCPU, 5,8 GB RAM** (migrasi 12 Des 2026; server lama 1 GB / 1 vCPU). VPS ini **dipakai bersama aplikasi lain**, jadi pemakaian sumber daya layanan ini harus tetap dijaga: pemakaian normal ±100–150 MB dan dibatasi plafon systemd `MemoryMax=512M`. Jangan menaikkan plafon, jumlah worker, atau cache SQLite tanpa persetujuan pemilik.
- Stack (keputusan awal, lihat SPECS §1): Python 3.12, FastAPI, uvicorn (satu proses, satu worker), httpx, SQLite mode WAL, Caddy (HTTPS), systemd. Runtime memakai `uvloop` + `httptools` (kecepatan HTTP), bukan worker tambahan.
- Jangan memasang Docker, PostgreSQL, Redis, atau layanan berat lain tanpa persetujuan pemilik.
- Aplikasi pemilik berjalan di server lain dan hanya berinteraksi lewat REST API layanan ini. Jangan membuka akses database langsung.

## 3. Struktur repositori

```
ayo-booking-sync/
  AGENTS.md  PRD.md  SPECS.md
  app/
    config.py        # baca environment, validasi
    clock.py         # now() yang bisa diganti saat test
    ayo_client.py    # panggil AYO (kalender), validasi respons, deteksi error token
    ayo_openapi.py   # AYO Open API resmi: list-fields, list-bookings, create/cancel-reservation
    ayo_avm.py       # klien AYO AVM internal: venue-field (baca/tulis) & field-list
    fields_sync.py   # upsert tabel fields lokal + save_and_sync (tulis lalu segarkan)
    field_payload.py # normalisasi input dashboard -> payload AVM
    db.py            # koneksi, skema, transaksi
    sync.py          # parser, diff, scheduler, coalescing
    availability.py  # perhitungan ketersediaan
    api.py           # endpoint FastAPI
    main.py          # app + lifespan (scheduler berjalan di sini)
  tests/
    fixtures/        # contoh respons AYO (nama pelanggan dianonimkan)
    mock_ayo.py      # server AYO tiruan
    test_*.py
  deploy/
    ayo-sync.service  Caddyfile  env.example   # setelan lengkap; ganti AYO_ENV = pindah mode
  docs/
    API_SERVICE.md   # rujukan API layanan ini untuk dashboard/agen lain
  requirements.txt
  .gitignore         # wajib memuat: .env, *.db, *.db-wal, *.db-shm, token, __pycache__
```

Lokasi di server (lihat SPECS §9): kode `/opt/ayo-sync`, data `/var/lib/ayo-sync`, konfigurasi dan rahasia `/etc/ayo-sync`.

## 4. Aturan keras

### 4.1 Rahasia

- `mobile_token`, API key layanan ini, dan kredensial lain **tidak boleh** muncul di kode, git, log, output terminal yang kamu tampilkan ke pemilik, laporan, atau pesan commit.
- URL permintaan ke AYO memuat token di query string. **Jangan pernah mencetak atau me-log URL lengkap.** Logger `httpx`, `httpcore`, dan `urllib3` harus diset ke WARNING atau lebih tinggi karena pada level INFO mereka mencetak URL.
- Saat menampilkan konfigurasi, samarkan nilai rahasia (contoh: `abcd…wxyz` atau `***`).
- Token dan API key disimpan di `/etc/ayo-sync/` dengan izin `600`, dimiliki user layanan.
- Jika rahasia terlanjur tercetak atau ter-commit: hentikan pekerjaan, beri tahu pemilik agar memutar (rotate) rahasia itu, dan bersihkan jejaknya. Jangan menyembunyikan kejadiannya.

### 4.2 Interaksi dengan AYO

- Hanya request `GET` ke endpoint kalender, hanya untuk venue ID dan field ID dari konfigurasi. Jangan menjelajah ID lain dan jangan memanggil endpoint lain, kecuali daftar pelanggan (`gateway.ayo.co.id`, `customer-lists`) **setelah** OD-9 dan OD-10 terjawab dan pemilik mengaktifkan fitur itu, dan penulisan lewat **Open API resmi** serta **single payment link** yang diatur di §4.2a/§4.2b/§4.2c.
- Patuhi batas laju di SPECS §5. Jangan menaikkan frekuensi atau paralelisme tanpa persetujuan pemilik. Maksimal 3 request bersamaan ke AYO.
- Pengujian memakai `tests/mock_ayo.py`, bukan AYO asli. Uji ke AYO asli hanya jika pemilik memintanya, dan hanya beberapa request (satu putaran `--once` sudah cukup).
- Jika AYO membalas 401 atau 403, anggap token kedaluwarsa: berhenti polling agresif, tandai `auth_failed`, dan beri tahu pemilik. Jangan mencoba menebak atau mengambil token dengan cara lain.
- Jangan membongkar (reverse engineering atau decompile) aplikasi AYO, menyadap lalu memakai ulang `signature` dari aplikasi, atau menebak algoritma tanda tangan. Jika sebuah endpoint meminta `signature` yang belum didokumentasikan, minta pemilik menanyakan ke AYO.

### 4.2a Interaksi tulis dengan AYO (kelola lapangan)

- Yang boleh ditulis ke AYO **hanya data lapangan** (endpoint internal `venue-owner/venue-field`) dan hanya sebagai terusan perintah pemilik dari dashboard. Booking **tidak** boleh ditulis lewat endpoint AVM ini (booking hanya lewat Open API resmi, §4.2b).
- Hapus lapangan hanya lewat endpoint yang sama dengan `delete_field=true`, atas perintah pemilik, dan hanya bila AVM mengizinkan (tidak ada jadwal aktif). Baris lokal **tidak** dihapus fisik; tandai `deleted_at` setelah AVM sukses.
- Hanya endpoint lapangan berikut yang boleh dipanggil: `venue-owner/venue-field` (simpan/hapus), `field-list` (daftar baca), `venue/{venue_id}/field/{field_id}` (detail baca, untuk `specific_prices`), `venue_booking/path` dengan `url_path=venue/{venue_id}/operation-times` (jadwal operasional baca), dan `venue_booking/path_post` (jadwal operasional tulis). Jangan menjelajah endpoint AVM lain. Endpoint detail dan operation-times disetujui pemilik 4–5 Desember 2026.
- Tulis jadwal operasional **terpisah**: `AVM_SCHEDULE_WRITE_ENABLED=false` (bawaan). Di `AYO_ENV=production` juga menuntut `AVM_ALLOW_PRODUCTION=true`. Perubahan jadwal memengaruhi ketersediaan **semua** lapangan; uji sandbox lebih dulu.
- Penulisan **dimatikan secara bawaan** (`AVM_WRITE_ENABLED=false`). Di `AYO_ENV=production` penulisan juga menuntut `AVM_ALLOW_PRODUCTION=true`, jika tidak aplikasi menolak start.
- Token AVM dibaca dari berkas per lingkungan (`AYO_AVM_TOKEN_FILE`). Sandbox memakai `/etc/ayo-sync/avm_mobile_token.sandbox`; **production memakai token kalender yang sama** (`/etc/ayo-sync/mobile_token`, dikonfirmasi pemilik 2026-12-01). Jangan menaruh token di kode, git, log, atau chat.
- Uji tulis memakai `tests/mock_ayo.py`. Uji ke AVM asli hanya bila pemilik meminta, maksimal beberapa request (satu update no-op dan satu create di sandbox), dan hasilnya dilaporkan.
- Jangan menebak algoritma `signature` AVM. Endpoint lapangan ini tidak memakai `signature` (dikirim kosong); bila AYO menuntutnya, minta pemilik menanyakan ke AYO.

### 4.2b Interaksi tulis dengan AYO (booking lewat Open API resmi)

- Penulisan booking hanya lewat **AYO Open API resmi**: `create-reservation` dan `cancel-reservation` (`docs/AYO_API_DOC.md`), dengan `api_token` + `private_key` dan tanda tangan HMAC-SHA512. Jangan memakai endpoint internal atau hasil sadapan untuk menulis booking.
- Yang boleh dibuat lewat Open API **hanya `reservation`** (booking manual). **Tidak** ada endpoint untuk membuat `order` (pesanan aplikasi AYO).
- "Ubah" booking = **replace**: batalkan (`cancel-reservation`) lalu buat ulang (`create-reservation`). Bila pembatalan ditolak AYO, booking baru **tidak** dibuat.
- Pengaman berlapis, semuanya wajib:
  - `AYO_WRITE_ENABLED=true` (bawaan `false`) — bila tidak, jawab `403 write_disabled` tanpa memanggil AYO;
  - `"confirm": true` di body — bila tidak, `400 confirm_required`;
  - di `AYO_ENV=production` juga `"confirm_production": true` — bila tidak, `403 confirm_production_required`;
  - kredensial terisi — bila tidak, `503 ayo_not_configured`.
- **Anti-dobel**: `source_ref` (id pesanan dari dashboard) unik per tenant. Bila sudah pernah ditulis, layanan **tidak** memanggil AYO lagi dan mengembalikan hasil tersimpan dengan `"duplicate": true`.
- **Cek bentrok slot**: sebelum membuat, layanan menolak bila ada booking aktif yang tumpang tindih (`409 slot_taken`). Saat replace, booking yang sedang diganti dikecualikan.
- **Satu booking = satu sesi**: durasi request harus sama dengan `session_duration` lapangan; rentang lebih panjang (mis. 15:00–20:00) ditolak `422`. Untuk 5 sesi, kirim 5 request satu jam.
- **`order_ref`** (opsional) mengelompokkan beberapa slot sebagai satu order; disimpan lokal, tidak dikirim ke AYO. `POST /bookings/cancel-order` membatalkan slot satu order (`order_detail_ids` atau `order_ref`) dan mengembalikan `refund_amount` per slot (dari `payment_link_slots`) sebagai acuan refund manual.
- Uji tulis memakai `tests/mock_ayo.py`. Uji ke Open API asli hanya bila pemilik meminta, mulai dari **sandbox**, dengan jumlah request minimal, dan hasilnya dilaporkan.
- Jangan mencetak/menyimpan rahasia: URL/body yang memuat `token`/`signature` tidak pernah di-log, dan `token`/`signature` dari respons dibuang sebelum disimpan ke tabel audit `booking_writes`.

### 4.2c Interaksi tulis dengan AYO (payment link)

- **Aturan wajib:** dashboard/aplikasi pemilik **tidak boleh** terhubung langsung ke AYO, termasuk endpoint payment link. Dashboard hanya boleh memanggil REST API layanan ini dengan `X-API-Key`. `mobile_token` AYO **tidak boleh** diberikan, disimpan, atau dipakai di dashboard/browser.
- Yang boleh dibuat: **single payment link** (satu slot) dan **multiple payment link** (beberapa slot dalam satu link). Multiple diizinkan dan **sudah teruji sandbox** 7 Des 2026: langsung ke AYO (`1951501` 5 slot satu `reservation_id`, `1951502` 5 slot `reservation_id` berbeda) dan lewat layanan (`1951509`, 2 slot). Keduanya bergerbang sama.
- Endpoint AYO yang boleh dipanggil hanya: `GET venue-owner/payment-links`, `GET venue-owner/reservation-payment/get-recommended-price`, `GET venue-owner/payment-expiry-time`, `GET venue-owner/venue-payment-link/check-tnc`, `POST venue-owner/reservation-payment/single-payment-link?signature=`, dan `POST venue-owner/reservation-payment/multiple-payment-link?signature=`. Jangan menjelajah endpoint payment lain. `signature` dikirim kosong sampai AYO menyatakan lain (jangan menebak).
- Baca `GET venue_booking/path` dengan `url_path=venue/{venue_id}/reservations-calendar/{id}&type=reservation` **diizinkan hanya** untuk mengambil `order_or_reservation_id` (nilai `reservation_id` untuk multiple link). Responsnya memuat nama/telepon/email pelanggan: jangan di-log, jangan disimpan ke audit, jangan diteruskan; ambil hanya ID dan nominal.
- Multiple link butuh `reservation_id` per slot; nilainya = `order_or_reservation_id` dari detail reservasi (lihat §9). Jangan menebak; uji sandbox dulu dengan jumlah slot minimal.
- Multiple link **wajib** menerima nominal per slot (`amounts`); single link wajib `amount`. Tidak ada `total_amount` dan tidak ada fallback ke harga rekomendasi AYO. AYO menerima nominal eksplisit (sandbox 7 Des 2026: `1951513`, 2×50.000 vs rekomendasi 2×200.000). Komponen biaya dihitung dashboard.
- Payment link **bukan booking**: tidak membuat atau membatalkan reservasi dan tidak mengubah okupansi. Reservasi sudah menempati slot sejak dibuat, terlepas dari status pembayaran.
- Nominal default **wajib** dari `get-recommended-price` AYO, bukan `total_price` lokal yang sering berisi placeholder.
- Tulis payment link **dimatikan secara bawaan** (`AYO_PAYMENT_WRITE_ENABLED=false`). Di `AYO_ENV=production` juga menuntut `AYO_PAYMENT_ALLOW_PRODUCTION=true` dan `"confirm_production": true` per request; jangan aktifkan production sebelum sandbox terbukti.
- Status implementasi (6 Des 2026): klien `app/ayo_payment.py`, endpoint baca + `POST /payment-links`, dan tabel `payment_links` sudah ada; **teruji mock** (`tests/test_payment_links.py`) dan **teruji sandbox terbatas** (satu reservasi `1295913` + satu single link `1951500`, status `PENDING`; penolakan slot pending `409 payment_link_pending` terverifikasi). Production belum; menunggu OD-13.
- **Pemetaan terverifikasi (sandbox 6 Des 2026):** `reservation_time_id` = `order_detail_id`/`id` reservasi. Reservasi uji `1295913` (dibuat lewat Open API sandbox) berhasil dibuatkan payment link. Untuk production tetap jangan menebak; verifikasi ulang bila perlu.
- **Anti-dobel** wajib: satu reservasi tidak boleh punya dua link aktif. Simpan jejak `payment_link_id` per `reservation_time_id`/`source_ref`; daftar AYO tidak memuat `reservation_time_id`, jadi pra-cek PENDING per slot belum bisa dan penolakan AYO saat create dipetakan ke `409 payment_link_pending`.
- `GET /payment-links` memfilter `start_date`/`end_date` berdasarkan **tanggal link dibuat/transaksi**, bukan tanggal main. Cari link sebuah reservasi dengan rentang tanggal pembuatan link (mis. hari ini), bukan tanggal booking.
- Jangan mencetak/menyimpan `mobile_token`, `random_token`, atau URL pembayaran di log. Respons yang disimpan ke tabel audit harus dibersihkan dari rahasia; data `phone` pelanggan mengikuti §4.3.
- **Pembatalan reservasi saat link kedaluwarsa:** sandbox 6 Des 2026
  menunjukkan link berubah menjadi `FAILED` setelah `expired_date`, tetapi
  reservasi **tetap aktif** (`removed_at` NULL, status `MANUAL`). Jadi jangan
  mengasumsikan AYO membatalkan reservasi otomatis. Alur bisnis (batalkan
  manual, buat link baru, atau biarkan) tetap menunggu keputusan pemilik
  (OD-13). Jangan mengotomatiskan pembatalan.
- Uji dengan `tests/mock_ayo.py`. Uji ke AYO asli hanya bila pemilik meminta, mulai dari sandbox, jumlah request minimal, dan hasilnya dilaporkan.

### 4.3 Data

- Jangan menghapus data booking. Booking yang tidak muncul lagi hanya ditandai `removed_at`.
- Jangan menjalankan `DROP`, `DELETE`, atau `UPDATE` massal pada database produksi tanpa konfirmasi eksplisit dan tanpa backup terbaru.
- Nama pelanggan adalah data pribadi (termasuk daftar dari `GET /customer`). Jangan mengirimkannya ke layanan pihak ketiga, jangan menaruhnya di fixture tanpa anonimisasi, dan jangan menampilkannya di laporan kecuali perlu.
- Nomor telepon dan email pelanggan: jangan ditampilkan di log, laporan, atau respons API kecuali `AYO_EXPOSE_CUSTOMER_CONTACT=true`. Jangan menyalin contoh respons asli dari pemilik ke repositori; anonimkan dahulu. Backup database yang memuat data ini wajib berizin ketat.

### 4.4 Server

Tindakan berikut **memerlukan konfirmasi pemilik** sebelum dijalankan. Jelaskan perintahnya dan alasannya terlebih dahulu:

- `apt install/remove`, `pip install` di luar virtualenv proyek
- mengubah firewall (`ufw`), konfigurasi SSH, atau user sistem
- `systemctl stop/restart/disable` untuk layanan selain `ayo-sync`
- mengubah izin atau isi `/etc` di luar `/etc/ayo-sync`
- menghapus file di luar direktori proyek
- reboot

Aturan keselamatan tambahan:

- Sebelum `ufw enable`, pastikan SSH sudah diizinkan (`ufw allow OpenSSH`) dan biarkan sesi SSH aktif tetap terbuka sampai aturan terbukti aman.
- Hanya port 22, 80, dan 443 yang terbuka. Aplikasi mendengarkan di `127.0.0.1`, bukan `0.0.0.0`.
- Jangan mematikan firewall atau TLS untuk "mempermudah" pengujian.
- Tambahkan dependency baru hanya jika perlu, dan kunci versinya di `requirements.txt` (pin versi yang benar-benar terpasang).

### 4.5 Kejujuran hasil

- Jangan menyatakan sesuatu "sudah berjalan" atau "sudah teruji" tanpa bukti (output test, log, atau respons nyata).
- Bedakan secara tegas: **teruji dengan mock**, **teruji terhadap AYO asli**, dan **belum teruji**.
- Jika menemukan perilaku AYO yang tidak sesuai dugaan di dokumen ini (misalnya status batal yang berbeda), laporkan, jangan menyesuaikan diam-diam.

## 5. Cara kerja

1. Baca ketiga dokumen. Catat pertanyaan terbuka (PRD §9) yang menghalangi pekerjaanmu.
2. Kerjakan berurutan per milestone (lihat PRD §7). M6 (pelanggan) hanya setelah OD-9 dan OD-10 terjawab; M7 (Open API) dan M8 (kelola lapangan) sesuai kesepakatan pemilik; M9 tahap baca + single payment link teruji mock dan sandbox terbatas (satu reservasi + satu link); production menunggu OD-13 serta persetujuan pemilik. Jangan melompat.
3. Untuk tiap milestone: tulis rencana singkat → implementasi dalam langkah kecil → jalankan test → tulis laporan → tunggu persetujuan pemilik sebelum lanjut atau sebelum deploy ke produksi.
4. Commit kecil dengan pesan jelas. Satu commit, satu tujuan.
5. Setelah deploy, verifikasi dengan `systemctl status`, `journalctl`, dan `GET /health`, lalu laporkan hasilnya.

## 6. Standar kode

- Python 3.12, type hints pada fungsi publik, fungsi kecil dan satu tanggung jawab.
- Seluruh waktu "sekarang" diambil dari `clock.now()` agar bisa disimulasikan di test.
- Tanggal dan jam booking disimpan sebagai waktu lokal venue (`YYYY-MM-DD`, `HH:MM`). Timestamp sistem disimpan dalam UTC format ISO 8601 berakhiran `Z`.
- Kode error di API memakai `snake_case` bahasa Inggris. Pesan untuk manusia dalam bahasa Indonesia.
- Log: satu baris per kejadian, tanpa data rahasia, tanpa nama pelanggan.
- Tangani kegagalan secara eksplisit. Respons AYO yang tidak valid tidak boleh pernah menyebabkan data dihapus atau ditandai hilang.

## 7. Pengujian

- `pytest`, dengan `tests/mock_ayo.py` sebagai AYO tiruan (server lokal yang responsnya bisa diubah per test).
- Daftar kasus uji wajib ada di SPECS §11. Fungsi diff, perhitungan ketersediaan, penanganan token kedaluwarsa, dan "token tidak bocor ke log" **wajib** punya test.
- Fixture dibuat dari contoh respons AYO yang diberikan pemilik. Nama pelanggan diganti nama samaran. Contoh minimal ada di SPECS Lampiran A.

## 8. Definition of done (per milestone)

- Semua test milestone lulus, dan tidak ada test lama yang rusak.
- Tidak ada rahasia di diff, log, atau output (periksa dengan `grep` terhadap token uji).
- Perilaku sesuai SPECS, atau penyimpangan dicatat dan disetujui pemilik.
- Dokumentasi yang terpengaruh (SPECS atau README) diperbarui.
- Laporan ke pemilik sudah dikirim (format di §10).

## 9. Hal yang sudah diketahui (jebakan)

- Respons AYO **tidak memuat tanggal** di tiap booking. Tanggal berasal dari parameter `date` pada request.
- Satu booking = satu slot jam. Booking dua jam muncul sebagai dua baris.
- Kunci unik booking adalah gabungan `source_table` (`order` atau `reservation`) dan `id`. ID bisa sama di dua tabel sumber.
- Untuk `reservation`, field `status` bernilai `null`. Pakai `final_status` (nilai yang terlihat: `MANUAL`, `FINISHED`). Nilai status untuk booking batal **belum pernah terlihat**; jangan berasumsi (lihat SPECS §6.3).
- `total_price` bernilai `0` atau `1` pada reservasi manual kemungkinan placeholder, bukan harga sebenarnya.
- `created_at` dalam UTC. `signature` pada respons bernilai `null` (tidak ada tanda tangan di endpoint ini).
- Parameter lapangan dikirim berulang: `field_ids[]=10479&field_ids[]=10480&...`.
- `mobile_token` adalah token sesi aplikasi dan bisa kedaluwarsa kapan saja. Masa berlakunya belum diketahui.
- Daftar pelanggan (M6): `id` pelanggan sama dengan `user_id` pada booking kalender, dan `customer_id = 0` pada booking berarti reservasi manual atau tamu tanpa akun. Telepon berformat `62…` tanpa tanda `+`. `signature` pada respons bernilai `null`, tetapi **request**-nya memerlukan `signature` yang algoritmanya belum diketahui. Paginasi berbasis offset dan bisa bergeser saat data berubah; `total` dipakai untuk menentukan akhir. `credit_balance` dan `avatar` tidak boleh diekspos.
- Lapangan AVM (`venue-owner/venue-field`, teruji **sandbox** 2026-11-30): autentikasi cukup `mobile_token` (param `signature=` dikirim kosong). Update = `application/x-www-form-urlencoded` dengan `field_id`; create = `multipart/form-data` dengan file gambar pada part `images[0]` (tanpa file → `"Wajib Upload Gambar"`). `sport_ids`/`specific_prices` dikirim sebagai **string JSON**, bukan array berindeks.
- Respons AVM memakai `error:false` + `status_code:201` untuk penolakan (mis. `"Wajib Upload Gambar"`), jadi sukses **hanya** bila `error` bukan `true` dan status 200. Token kosong/salah → `403 "Invalid Credential"`; token sah tanpa akses venue → `201 "Anda Tidak Memiliki Hak Akses..."`.
- Respons create AVM **tidak** mengembalikan `field_id` baru; layanan menebak ID baru dengan membandingkan `field-list` sebelum dan sesudah simpan.
- Payment link AYO (`docs/ayo-venue-owner-payment-link-api.md`): create **single** tidak mengembalikan URL/`random_token`; daftar link harus dibaca ulang. `expired_in` dalam jam (kirim `value`, bukan `id`). `payment_link_type` single `"Hanya jadwal ini"` dan multiple `"Hanya Jadwal Ini"` — jangan dinormalisasi. Slot dengan link `PENDING` ditolak `403`. `reservation_time_id` = `order_detail_id`/`id` reservasi (**terverifikasi sandbox 6 Des 2026**, reservasi uji `1295913`); untuk production tetap verifikasi ulang. Daftar link **tidak** memuat `reservation_time_id`, jadi anti-dobel per slot mengandalkan penolakan AYO saat create + jejak lokal `payment_links`. Daftar memfilter `start_date`/`end_date` per **tanggal link dibuat**, bukan tanggal main. Pesan penolakan slot pending bisa berbeda: dokumen memakai “Masih terdapat payment link yang belum dilunasi!”, sandbox (6 Des 2026) memakai “Terdapat pembayaran jadwal reservasi yang masih pending.” — keduanya dipetakan ke `409 payment_link_pending`. Timestamp lokal AYO (`created_at`, `transaction_date`, `expired_date`) adalah **WIB**; respons API mengonversinya ke **WITA** (`AYO_TZ`), sedangkan `updated_at` tetap UTC dan audit menyimpan nilai mentah AYO. Status link dapat berubah menjadi `FAILED` setelah `expired_date` terlewati (sandbox 6 Des 2026); jangan menganggap `PENDING` satu-satunya status. **Sandbox 7 Des 2026:** membatalkan **satu** slot dari multiple link membuat **seluruh** link menjadi `CANCELLED` (bukan berkurang sebagian); link baru untuk sesi tersisa boleh langsung dibuat. Uji end-to-end: order `UJI-ORDER-154352` (2 slot) → link `1951511` → cancel slot `1295936` (`refund_amount 200000`) → link `CANCELLED` → link baru `1951512` untuk slot `1295935`.
- Nominal payment link reservasi manual **jangan** diambil dari `total_price` kalender (sering placeholder `1`); pakai `get-recommended-price` AYO.
- `reservation_id` untuk **multiple link** = **`order_or_reservation_id`** dari detail reservasi (`GET venue_booking/path` dengan `url_path=venue/{venue_id}/reservations-calendar/{id}&type=reservation`), ditemukan di sandbox 7 Des 2026 (contoh: slot `1295914` → `order_or_reservation_id` `47048`). Harga/`field_id` tetap dari `get-recommended-price`. Respons detail memuat **nama, telepon, email pelanggan** — jangan disimpan, di-log, atau diteruskan; ambil hanya ID dan nominal. Endpoint detail ini harus ditambahkan ke daftar izin (§4.2c) sebelum dipakai layanan.

## 10. Format laporan ke pemilik

Bahasa Indonesia, ringkas, dengan urutan:

1. **Dikerjakan**: apa yang selesai.
2. **Bukti**: perintah dan hasil test/log yang relevan (tanpa rahasia).
3. **Status pengujian**: mock / AYO asli / belum.
4. **Risiko atau temuan**: hal tak terduga.
5. **Butuh keputusan**: pertanyaan yang menghalangi langkah berikutnya (maksimal 3).
6. **Langkah berikutnya**.

## 11. Yang harus ditanyakan ke pemilik (jangan diputuskan sendiri)

Lihat PRD §9. Ringkasnya: zona waktu venue, status booking batal yang sebenarnya, masa berlaku token, izin dan cara `signature` untuk daftar pelanggan (OD-9, OD-10), data kontak yang boleh diekspos (OD-8), arti `venue_id=0` dan batas `limit` (OD-11), apakah pesanan dari aplikasi pemilik nanti dikirim ke AYO lewat API resmi, **persetujuan menulis data lapangan ke AYO production** (OD-12), serta **alur bisnis payment link saat kedaluwarsa dan persetujuan menulis payment link ke production** (OD-13). Domain sudah ditetapkan (`api.fitcitypadel.com`); pastikan DNS mengarah ke VPS sebelum menjalankan Caddy.
