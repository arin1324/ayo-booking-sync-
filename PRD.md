# PRD: AYO Booking Sync

Versi: 1.6 (6 Desember 2026) — payment link: sandbox; timestamp WITA; 409 terverifikasi; expiry link `FAILED`, reservasi tetap aktif.
Pemilik produk: pemilik venue (pengguna proyek ini)
Dokumen terkait: `AGENTS.md` (aturan kerja agen), `SPECS.md` (spesifikasi teknis)

---

## 1. Latar belakang

Pemilik mengelola venue padel (6 lapangan) yang terdaftar di AYO. Pemesanan masuk dari dua jalur: pelanggan lewat aplikasi AYO (`order`) dan input manual oleh pengelola venue (`reservation`). Pemilik juga punya aplikasi sendiri dengan formulir sesi (tanggal, jam, lapangan, coach). Pada formulir itu, daftar lapangan harus menampilkan mana yang **tersedia** untuk tanggal dan jam yang dipilih, dan informasi itu harus sama dengan kalender di AYO.

Kalender booking AYO tersedia lewat endpoint internal aplikasi AYO (dipakai dengan `mobile_token` milik pemilik; AYO sudah mengonfirmasi bahwa ini boleh dipakai hanya untuk venue milik sendiri). Endpoint itu tidak menyediakan notifikasi perubahan dan tidak cocok dipanggil langsung dari aplikasi pelanggan setiap kali ada pengecekan. Karena itu dibutuhkan satu layanan perantara di VPS pemilik.

## 2. Tujuan

1. Menyediakan salinan kalender booking 30 hari ke depan (rolling) yang selalu diperbarui.
2. Mendeteksi dan mencatat setiap perubahan booking (baru, berubah, hilang, muncul lagi).
3. Menyimpan data dalam tabel database yang rapi dan bisa dikueri.
4. Menyediakan REST API agar aplikasi pemilik di server lain dapat membaca jadwal dan mengecek ketersediaan lapangan per tanggal dan jam.
5. Menyediakan REST API agar dashboard pemilik dapat menambah dan mengubah **data lapangan** (nama, harga, status, gambar) yang diteruskan ke AYO, dengan salinan lokal di tabel `fields`.
6. Menyediakan REST API agar dashboard pemilik dapat membuat, mengubah (**replace**: batal lalu buat ulang), dan membatalkan **booking** lewat **AYO Open API resmi** (`create-reservation`/`cancel-reservation`), dengan pengaman berlapis, pencatatan anti-dobel, dan jejak audit di tabel `booking_writes`. Sandbox lebih dulu; production bergerbang.
7. Menyediakan REST API agar dashboard pemilik dapat membuat **single payment link** untuk reservasi yang sudah ada, diteruskan ke AYO. **Dashboard tidak boleh terhubung langsung ke AYO**; semua akses lewat layanan ini. Multiple link belum termasuk.

## 3. Non-tujuan (di luar cakupan saat ini)

- Menulis booking lewat endpoint internal AYO atau hasil sadapan. Penulisan booking **hanya** lewat **AYO Open API resmi** (`create-reservation`/`cancel-reservation`), **dimatikan secara bawaan** (`AYO_WRITE_ENABLED=false`), dan production menuntut konfirmasi ganda. Open API **tidak** dapat membuat `order` (pesanan aplikasi AYO), hanya `reservation`.
- Mengelola hal di luar venue milik pemilik sendiri. Layanan hanya menyentuh venue ID di konfigurasi.
- Antarmuka pengguna (web atau mobile). Layanan ini hanya API.
- Rekonsiliasi pembayaran, pengingat, dan laporan keuangan. **Multiple payment link** disetujui pemilik 7 Des 2026 untuk pelanggan yang memesan beberapa sesi sekaligus; implementasi menyusul setelah sumber `reservation_id` ditemukan dan diuji di sandbox.
- Banyak venue sekaligus. Rancangan boleh memudahkan perluasan nanti, tetapi tidak dikerjakan sekarang.
- Menjamin 100% mencegah bentrok jadwal. Layanan memberi status "tersedia" menurut kondisi AYO pada saat dicek, bukan penguncian slot.

## 4. Pengguna dan kasus penggunaan

| Pengguna | Kebutuhan |
|---|---|
| Aplikasi pemilik (server ke server) | Mengecek ketersediaan lapangan saat pengguna memilih tanggal dan jam; menampilkan jadwal; mengikuti perubahan. |
| Pemilik / operator | Melihat apakah sinkronisasi sehat; mengganti token yang kedaluwarsa tanpa bongkar kode; memperoleh riwayat perubahan booking. |
| Agen AI | Membangun dan merawat layanan sesuai dokumen ini (AGENTS.md). |

User stories utama:

- US-1: Sebagai aplikasi pemilik, saat pengguna memilih "Sen, 23 Nov 2026" dan "08:00", saya memanggil API dan mendapat status tiap lapangan (tersedia, terisi, tutup, lewat, tidak diketahui) supaya dropdown "Lapangan" menampilkan "Lapangan A · Tersedia" dengan benar.
- US-2: Sebagai aplikasi pemilik, saya dapat mengambil seluruh jadwal 30 hari ke depan sekali, lalu hanya mengambil perubahan sesudahnya.
- US-3: Sebagai pemilik, saya tahu dalam hitungan menit jika sinkronisasi berhenti karena token kedaluwarsa, dan saya bisa memperbaikinya dengan mengganti satu file.
- US-4: Sebagai pemilik, saya dapat menelusuri kapan sebuah booking dibuat, diubah, atau hilang.
- US-5: Sebagai aplikasi pemilik, saya dapat mengambil daftar pelanggan yang pernah melakukan booking di venue (nama dan ringkasan jumlah slot; bila sinkronisasi pelanggan aktif, juga profil dari AYO) lewat `GET /customer`.
- US-6: Sebagai pemilik lewat dashboard, saya dapat menambah lapangan baru dan mengubah data lapangan (nama, harga, status, gambar) yang langsung tersimpan di AYO; data lapangan juga bisa disegarkan dari AYO dengan satu tombol.
- US-7: Sebagai pemilik lewat dashboard, saya dapat membuat booking manual dan mengubah/membatalkannya lewat layanan ini; slot yang sudah terisi ditolak (`409 slot_taken`), permintaan yang sama tidak terkirim dua kali (`source_ref`), dan setiap penulisan tercatat untuk diaudit.

## 5. Kebutuhan fungsional

Prioritas: **P0** wajib, **P1** penting, **P2** opsional.

| ID | Kebutuhan | Prioritas |
|---|---|---|
| FR-1 | Mengambil kalender booking untuk jendela rolling: dari kemarin sampai 29 hari ke depan (30 hari mulai hari ini), memakai zona waktu venue. | P0 |
| FR-2 | Frekuensi ambil ulang berjenjang: tanggal dekat lebih sering, tanggal jauh lebih jarang (SPECS §5.2). | P0 |
| FR-3 | Menyimpan setiap booking di tabel `bookings`; tanggal berasal dari parameter request. | P0 |
| FR-4 | Mendeteksi perubahan dan mencatatnya di `booking_events` dengan jenis `created`, `updated`, `removed`, `restored`. | P0 |
| FR-5 | Booking yang tidak muncul lagi ditandai `removed_at`, tidak dihapus. Respons AYO yang tidak valid tidak boleh menyebabkan penandaan ini. | P0 |
| FR-6 | Pengambilan awal (baseline) tidak menghasilkan event. Event baru muncul setelah seluruh jendela berhasil diambil sekali. | P1 |
| FR-7 | Endpoint `GET /schedule/availability` mengembalikan status tiap lapangan untuk tanggal, jam, dan durasi tertentu. | P0 |
| FR-8 | `GET /schedule/availability` mengambil ulang tanggal terkait dari AYO bila data lebih tua dari 30 detik, dengan satu pengambilan dibagi bersama untuk semua pemanggil dan batas waktu tunggu pendek. | P0 |
| FR-9 | Endpoint `GET /schedule/availability/day` mengembalikan seluruh slot satu hari per lapangan. | P1 |
| FR-10 | Endpoint `GET /schedule` (jadwal per rentang tanggal) dan `GET /fields`. | P0 |
| FR-11 | Endpoint `GET /changes?since=` untuk sinkronisasi inkremental memakai nomor urut event. | P1 |
| FR-12 | Endpoint `GET /health` menampilkan status sinkronisasi: `ok`, `stale`, `auth_failed`. | P0 |
| FR-13 | Seluruh endpoint selain `/health` memerlukan kunci API. | P0 |
| FR-14 | Token AYO dibaca dari file setiap kali dipakai, sehingga bisa diganti tanpa restart. Saat token ditolak, polling berhenti agresif dan status menjadi `auth_failed`. | P0 |
| FR-15 | Backup database harian dengan retensi 7 hari. | P1 |
| FR-16 | Ekspor jadwal ke Excel untuk pemilik. | P2 |
| FR-17 | Endpoint `GET /customer` mengembalikan daftar pelanggan: akun AYO dan tamu (reservasi manual). Tanpa sinkronisasi pelanggan, daftar diturunkan dari data booking (SPECS §7.7). | P1 |
| FR-18 | Sinkronisasi daftar pelanggan dari AYO (`customer-lists`): penuh tiap 6 jam dan ringan tiap 15 menit, terpisah dari sinkronisasi kalender, **dimatikan secara bawaan**. OD-9 dan OD-10 sudah dijawab pemilik (2026-11-28); aktivasi production menunggu validasi terkontrol (SPECS §3.6, §5.7). | P1 |
| FR-19 | Telepon dan email pelanggan tidak tampil di API kecuali `AYO_EXPOSE_CUSTOMER_CONTACT=true`; tidak pernah masuk log, `/health`, atau log perubahan. | P0 |
| FR-20 | Dashboard pemilik dapat **menambah** lapangan (`POST /fields`) dan **mengubah** lapangan (`PATCH /fields/{field_id}`) lewat layanan ini, diteruskan ke AYO. Wajib gambar untuk lapangan baru. Dimatikan secara bawaan (`AVM_WRITE_ENABLED=false`); production juga menuntut `AVM_ALLOW_PRODUCTION=true`. | P1 |
| FR-21 | `POST /fields/sync` menyegarkan salinan lokal tabel `fields` dari AYO (`field-list`). `GET /fields?detail=true` menampilkan kolom manajemen. Sesudah create/update, baris lokal disegarkan; bila penyegaran gagal, penulisan tetap dilaporkan berhasil (`synced:false`). | P1 |
| FR-22 | Data lapangan yang tidak lagi muncul di AYO **tidak dihapus** dan tidak dinonaktifkan otomatis; hanya tidak diperbarui. | P0 |
| FR-23 | Dashboard pemilik dapat **membuat** (`POST /bookings`), **membatalkan** (`POST /bookings/{order_detail_id}/cancel`), **membatalkan beberapa slot satu order** (`POST /bookings/cancel-order`), dan **mengubah/replace** (`POST /bookings/{order_detail_id}/replace`) booking lewat layanan ini, diteruskan ke **AYO Open API resmi**. Satu booking = satu sesi (durasi = `session_duration`); `order_ref` mengelompokkan beberapa sesi. Cancel mengembalikan `refund_amount` per slot. Dimatikan secara bawaan (`AYO_WRITE_ENABLED=false`); production juga menuntut `confirm_production`. Slot bentrok ditolak dan `source_ref` mencegah dobel kirim (SPECS §3.7, §7.10). | P1 |
| FR-24 | Dashboard pemilik dapat membuat **single payment link** (satu slot) dan **multiple payment link** (beberapa slot dalam satu link, disetujui 7 Des 2026) untuk reservasi yang sudah ada lewat layanan ini. Nominal **wajib eksplisit**: single `amount`, multiple `amounts` per slot (dihitung dashboard); tidak ada fallback ke harga rekomendasi AYO. Dimatikan secara bawaan (`AYO_PAYMENT_WRITE_ENABLED=false`); production juga menuntut `AYO_PAYMENT_ALLOW_PRODUCTION=true` + `confirm_production`. **Dashboard wajib memanggil API layanan ini dan tidak boleh terhubung langsung ke AYO.** | P1 |
| FR-25 | Dashboard dapat membaca daftar payment link (single dan multiple) dan statusnya lewat layanan ini. `mobile_token`, `random_token`, URL pembayaran, dan `phone` pelanggan diperlakukan sebagai data sensitif (tidak masuk log; `phone` hanya bila diizinkan). | P1 |

## 6. Kebutuhan non-fungsional

| ID | Kebutuhan |
|---|---|
| NFR-1 Sumber daya | Berjalan di VPS (produksi sejak 12 Des 2026: 4 vCPU / 5,8 GB RAM, dipakai bersama aplikasi lain). Total RAM aplikasi + proxy ~200 MB atau kurang pada pemakaian normal, dibatasi plafon systemd `MemoryMax=512M`. Satu proses aplikasi. |
| NFR-2 Kesegaran | Perubahan pada tanggal hari ini dan besok terlihat di API dalam 2 menit (saat token valid). Tanggal jauh paling lama 1 jam. |
| NFR-3 Kinerja | `GET /schedule/availability` p95 ≤ 300 ms (bawaan: jawaban dari cache, tidak menunggu AYO). Pemanggilan dengan `refresh=true` (minta data live) boleh menunggu sampai `AVAIL_FETCH_TIMEOUT` (≤ 6 detik). |
| NFR-4 Ketahanan | Gangguan AYO atau jaringan tidak menghapus data dan tidak menjatuhkan API. Layanan hidup kembali otomatis setelah restart server. |
| NFR-5 Beban ke AYO | Latar belakang ≈ 2 request per menit. Pengambilan ulang saat dicek maksimal satu per tanggal per 30 detik. Maksimal 3 request bersamaan. |
| NFR-6 Keamanan | HTTPS, kunci API acak panjang, rahasia di luar kode dan log, hanya port 22/80/443 terbuka, API bind ke localhost di belakang proxy. |
| NFR-7 Privasi | Nama dan ID pelanggan hanya tampil di `/schedule`, `/changes`, dan `/customer`, dan dapat dimatikan lewat konfigurasi (`AYO_EXPOSE_CUSTOMER`). Telepon dan email dimatikan secara bawaan (`AYO_EXPOSE_CUSTOMER_CONTACT`). `/schedule/availability` tidak memuat data pelanggan. Data pribadi minimal yang disimpan; `credit_balance` dan `avatar` tidak pernah diekspos. |
| NFR-8 Perawatan | Pemilik cukup mengganti file token dan melihat `/health`. Log terbaca di `journalctl`. |

## 7. Fase dan milestone

| Milestone | Isi | Hasil yang dapat diperiksa |
|---|---|---|
| M0 | Persiapan server: user layanan, direktori, virtualenv, Caddy, firewall | Server siap; SSH tetap aman |
| M1 | Klien AYO, parser, skema database, algoritma diff | Test parser dan diff lulus dengan mock |
| M2 | Scheduler rolling, backoff, penanganan token kedaluwarsa | Test scheduler lulus; satu putaran `--once` berhasil |
| M3 | API baca (`/schedule`, `/fields`, `/changes`, `/health`) + kunci API | Test API lulus |
| M4 | `/schedule/availability` dan `/schedule/availability/day` + pembagian pengambilan + cache | Test ketersediaan dan konkurensi lulus |
| M5 | Deploy: systemd, Caddy HTTPS, backup, pengamatan | Layanan hidup sendiri setelah reboot; HTTPS jalan |
| M6 | Sinkronisasi daftar pelanggan dari AYO (`customer-lists`) dan pengayaan `GET /customer` (telepon dan email hanya bila diizinkan) | Test T23 sampai T31 lulus (selesai); sinkronisasi penuh terhadap AYO asli menunggu kunci tanda tangan dan persetujuan pemilik |
| M7 (opsional) | **Migrasi sumber internal → Open API resmi AYO untuk production.** Sandbox Open API sudah teruji untuk booking (2026-11-28); Open API production belum (secret dan key belum diminta ke AYO). Customer belum tersedia di sandbox. Ditambah: penerima notifikasi (Notify Booking), ekspor Excel, migrasi ke PostgreSQL bila perlu. **Create/cancel/replace booking lewat API layanan ini sudah dikerjakan** (FR-23), sandbox lebih dulu | Ditentukan setelah M5 |
| M8 | **Kelola data lapangan dari dashboard** lewat layanan ini (endpoint internal AYO `venue-owner/venue-field` + `field-list`), tabel `fields` lokal, gate tulis `AVM_*`. Diteruskan dari CRM/dashboard pemilik (lihat `docs/API_CRM.md`) | Test endpoint lulus (mock); uji terkontrol di sandbox AYO; production menunggu OD-12 |
| M9 | **Payment link dari dashboard** lewat layanan ini (endpoint internal AYO `venue-owner/payment-*`): single link dan **multiple link** (disetujui & teruji sandbox 7 Des 2026), tabel audit `payment_links` + `payment_link_slots`, gate `AYO_PAYMENT_WRITE_ENABLED=false`. **Dashboard tidak terhubung langsung ke AYO.** Pembatalan saat link kedaluwarsa menunggu keputusan pemilik (OD-13) | Mock lulus; sandbox: single `1951500` (`PENDING`→`FAILED`), multiple `1951501`/`1951502`/`1951509`, dan alur order `UJI-ORDER-154352` (link `1951511` → cancel → `CANCELLED` → link baru `1951512`); `reservation_time_id` + `409` terverifikasi; production menunggu OD-13 |

Setiap milestone berakhir dengan laporan ke pemilik dan persetujuan sebelum lanjut.

## 8. Asumsi, ketergantungan, risiko

Asumsi:

- Enam lapangan tetap (ID 10479 sampai 10484). Penambahan lapangan dilakukan lewat konfigurasi.
- Zona waktu venue: **Asia/Makassar (WITA)** untuk menentukan "hari ini". Perlu dikonfirmasi (OD-2).
- Endpoint kalender AYO menerima satu tanggal per request dan beberapa `field_ids[]` sekaligus.

Ketergantungan:

- Endpoint internal AYO (kalender dan daftar pelanggan) yang tidak terdokumentasi resmi; rencananya digantikan Open API resmi untuk production (M7).
- `mobile_token` pemilik. Token ini dipakai bersama oleh kalender dan daftar pelanggan.
- (Opsional, M6) Endpoint daftar pelanggan di `gateway.ayo.co.id`. `signature` memakai pola Open API resmi; endpoint ini **tidak punya sandbox**.
- Open API resmi: **sandbox sudah teruji untuk booking (2026-11-28)**; production belum (secret dan key belum diminta ke AYO). Customer belum tersedia di sandbox.
- Payment link memakai host/token AVM internal; sandbox memakai venue `1330`, production memakai venue `3749`. Production belum diuji; sandbox menunjukkan link `FAILED` setelah kedaluwarsa tetapi reservasi tetap aktif, keputusan bisnis menunggu (OD-13).
- Domain `api.fitcitypadel.com` untuk HTTPS. A record harus mengarah ke IP VPS sebelum Caddy dijalankan.

Risiko:

| Risiko | Dampak | Mitigasi |
|---|---|---|
| Token kedaluwarsa | Data berhenti diperbarui | Status `auth_failed`, status `unknown` pada ketersediaan bila data terlalu tua, token dibaca dari file; tanyakan AYO soal token tahan lama |
| Endpoint internal berubah tanpa pemberitahuan | Parser gagal | Validasi ketat respons, data tidak pernah dihapus karena respons tidak valid, alarm lewat `/health`; rencanakan peralihan ke API resmi |
| Pemesanan di AYO terjadi di antara pengecekan dan konfirmasi | Bentrok jadwal | Pengecekan ulang saat konfirmasi; jangka panjang: kirim pesanan ke AYO lewat API resmi (M7) |
| Status booking batal belum diketahui | Slot batal terhitung terisi | Konfigurasi `AYO_FREE_STATUSES`, catat status yang terlihat, validasi dengan data nyata |
| Link pembayaran kedaluwarsa tetapi reservasi tidak otomatis batal | Slot tetap terkunci; admin mengira slot sudah lepas | Jangan auto-cancel; tampilkan status link; tunggu alur bisnis pemilik (OD-13) |
| VPS kecil kehabisan memori | Layanan mati | Satu proses, tanpa dependency berat, systemd `Restart=always`, pantau RAM |
| `signature` `customer-lists` belum divalidasi terhadap production (polanya sama dengan Open API, tetapi belum diuji) | Fitur pelanggan sementara gagal (401/403) | Klien gagal tertutup dan tidak menulis data; uji satu request terkontrol dengan izin pemilik; fallback: `/customer` diturunkan dari booking |
| Menyimpan telepon dan email pelanggan | Tanggung jawab atas data pribadi (di Indonesia diatur UU PDP; ini bukan nasihat hukum) | Simpan seperlunya, jangan di log atau fixture, ekspos hanya dengan flag, batasi dengan kunci API, izin file dan backup ketat |

## 9. Pertanyaan terbuka (perlu keputusan pemilik)

| ID | Pertanyaan | Default sementara | Menghalangi |
|---|---|---|---|
| OD-1 | Stack: Python/FastAPI + SQLite, atau Node/Express? | Python + SQLite | M1 |
| OD-2 | Zona waktu venue | Asia/Makassar | M2 |
| OD-3 | Domain untuk HTTPS | **Ditetapkan: `api.fitcitypadel.com`.** Tinggal memastikan DNS (A record) mengarah ke IP VPS | M5 |
| OD-4 | Nilai status booking batal di AYO yang sebenarnya | `CANCELLED,CANCELED,EXPIRED` (ditebak) | Akurasi M4 |
| OD-5 | Masa berlaku `mobile_token` dan apakah ada cara memperbarui otomatis atau token khusus server | Tidak diketahui; tanyakan ke AYO | Keandalan jangka panjang |
| OD-6 | Apakah pesanan dari aplikasi pemilik nanti dikirim ke AYO lewat API resmi (butuh secret dan key dari AYO) | Belum. Sandbox Open API sudah teruji untuk booking; production belum | M7 |
| OD-7 | Contoh respons nyata dengan variasi status (batal, tertunda, dsb.) | Hanya `MANUAL` dan `FINISHED` yang terlihat | Akurasi M4 |
| OD-8 | Data kontak pelanggan (telepon, email) yang boleh dilihat aplikasi pemilik lewat `/customer` | Tidak diekspos (`AYO_EXPOSE_CUSTOMER_CONTACT=false`) sampai pemilik memutuskan | M6 |
| OD-9 | Izin AYO memakai endpoint `customer-lists` (memuat data pribadi pelanggan) dari server venue sendiri | **Dikonfirmasi pemilik (2026-11-28): izin ada.** Cakupan (1 Des 2026): hanya user yang mendaftar di aplikasi AYO (`order`); reservasi manual tidak ikut. Fitur tetap mati sampai validasi terkontrol | Selesai |
| OD-10 | Cara menghitung `signature` pada request `customer-lists`, hubungan `token`-nya dengan `mobile_token`, dan masa berlakunya | **Dijawab pemilik (2026-11-28): pola sama Open API resmi (HMAC-SHA512, dihitung ulang per halaman), token = `mobile_token` kalender, `limit` selalu 10.** Uji sandbox 2026-12-01: token valid, kunci dikonfirmasi sama dengan private key Open API sandbox, tetapi semua variasi urutan dan subset parameter ditolak `401`. Uji dihentikan; formula internal belum terkonfirmasi | M6 (validasi) |
| OD-11 | Batas maksimum `limit`, dan arti `venue_id` | `venue_id` = **ID venue nyata (`3749`)**; `limit` **selalu 10** (observasi 2026-11-28) | M6 |
| OD-12 | Bolehkah layanan ini **menulis data lapangan** ke AYO production (bukan sekadar sandbox), dan sejak kapan? | Sandbox diizinkan untuk uji terkontrol; production **belum** diaktifkan (`AVM_ALLOW_PRODUCTION=false`) sampai pemilik menyetujui | M8 production |
| OD-13 | Alur bisnis payment link saat kedaluwarsa: apakah reservasi dibatalkan otomatis oleh AYO, siapa yang membatalkan, dan apakah link bisa dibatalkan/diperbarui? | **Sebagian terjawab (sandbox 6 Des 2026):** link berubah `PENDING` → `FAILED` setelah `expired_date`, tetapi reservasi **tetap aktif** (`removed_at` NULL, status `MANUAL`). Jadi AYO tidak otomatis membatalkan reservasi. Keputusan bisnis (batalkan manual, buat link baru, atau biarkan) masih menunggu pemilik. Multiple link **disetujui 7 Des 2026**; implementasi menunggu sumber `reservation_id` | M9 production |

Catatan observasi (2026-11-23, sinkronisasi nyata pertama):

- Jam operasional venue dari respons AYO: **08:00–23:00**, sesi 60 menit (catatan lama 07:00–22:00 tidak dipakai lagi).
- Status booking yang terlihat pada `/schedule`: `MANUAL`. Status batal belum terlihat; OD-4 dan OD-7 tetap terbuka.

Catatan observasi (2026-11-28, klarifikasi pemilik soal sumber data):

- **Open API resmi**: sandbox (`sandbox.ayodev.xyz`) sudah diuji untuk booking dan berjalan; production (`api.ayo.co.id`) **belum** — secret dan key belum diminta ke AYO. **Customer belum tersedia di sandbox.**
- **Internal app AYO**: kalender (`reservations-calendar`, `mobile_token`) dan daftar pelanggan (`customer-lists`). Keduanya production, tanpa sandbox.
- Rencana: sumber internal **digantikan Open API resmi untuk production** setelah secret dan key dari AYO tersedia (M7). Pemilih sumber (`AYO_CALENDAR_SOURCE` / `AYO_CUSTOMER_SOURCE`) sudah disiapkan.
- Daftar pelanggan `customer-lists`: `signature` memakai pola Open API resmi, **token sama dengan `mobile_token` kalender**, `limit` selalu `10`, `venue_id` = ID venue nyata (`3749`).

Catatan keputusan (6 Des 2026, payment link):

- **Wajib:** dashboard/aplikasi pemilik tidak boleh terhubung langsung ke AYO; semua akses payment link lewat REST API layanan ini. Token AYO tidak boleh ada di dashboard/browser.
- Tahap awal hanya **single payment link** untuk reservasi yang sudah ada. Multiple link ditunda.
- Reservasi sudah menempati slot sejak dibuat; payment link tidak mengubah okupansi. Sandbox 6 Des 2026: link `FAILED` setelah kedaluwarsa, reservasi tetap aktif; keputusan bisnis menunggu penjelasan pemilik (OD-13).

## 10. Kriteria keberhasilan

- Pada pengecekan sampel, tidak ada kasus "tersedia" untuk slot yang sudah terlihat terisi di AYO lebih dari 1 menit sebelumnya (hari ini dan besok).
- Perubahan booking hari ini dan besok muncul di `/changes` dalam 2 menit (p95).
- `/schedule/availability` memenuhi NFR-3 pada uji 20 pemanggil bersamaan, dan hanya menghasilkan 1 request ke AYO per tanggal (koalesensi). Data basi dijawab seketika dari cache dan disegarkan di belakang; kesegaran dijaga polling latar (hari ini/besok 60 detik).
- Layanan pulih otomatis setelah reboot dan setelah penggantian token, tanpa intervensi kode.
- RAM total layanan ≤ sekitar 200 MB pada pemakaian normal (plafon `MemoryMax=512M`; VPS dipakai bersama aplikasi lain).

## 11. Glosarium

- **Order**: booking yang dibuat pelanggan lewat aplikasi AYO (`source_table = order`).
- **Reservation**: booking yang dibuat manual oleh pengelola venue (`source_table = reservation`).
- **Payment link**: tautan pembayaran AYO untuk satu reservasi (single) atau beberapa reservasi (multiple). Pada tahap ini hanya single yang termasuk cakupan.
- **Slot**: satu sesi 60 menit pada satu lapangan.
- **Baseline**: pengambilan penuh pertama; tidak menghasilkan event.
- **Rolling**: jendela tanggal yang bergeser mengikuti hari ini.
- **Stale**: data lebih tua dari batas kesegaran.
- **Coalescing**: banyak pemanggil berbagi satu pengambilan ke AYO yang sama.
