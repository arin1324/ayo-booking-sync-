# Kontrak API CRM — Fit City

| | |
|---|---|
| Status | **P1 + P2 berjalan (baca + tulis lokal).** P1: `/crm/meta`, `/crm/summary`, `/crm/customers`, profil, bookings, activity, transactions, `/crm/habits`, `/crm/retention`. P2: `/crm/segments`, `/crm/follow-ups`, interaksi, kampanye, saran gabung, `merge`/`unmerge` tamu. Fitur tulis lokal dijaga `CRM_WRITE_ENABLED` (bawaan `false`). CRUD pelanggan (§17) tetap dibatalkan |
| Versi kontrak | `crm-6` |
| Tanggal | 30 November 2026 (status implementasi diperbarui 1 Desember 2026) |
| Riwayat data | Sejak 16 Agustus 2026 (`history_days` = 106) |
| Basis | `docs/crm.md` (Rancangan Fitur CRM Pelanggan — Fit City) + `docs/design/wireframe-crm-desktop.html` |
| Konsumen | Dashboard pemilik (aplikasi di server lain) |
| Prasyarat | Baca §3 dan §8 sebelum memakai kontrak ini |

> **Dibekukan 11 Desember 2026.** Pemilik memutuskan CRM dihitung di **DB dashboard**, bukan di API ini. Dokumen ini dipertahankan sebagai referensi P1/P2 yang sudah ada dan **bukan kontrak untuk fitur CRM baru**. Kontrak kerja dashboard ada di `docs/DASHBOARD_CRM.md`; keputusan ada di `docs/RANCANGAN_CRM.md` §18. Jangan menambah endpoint CRM baru di `ayo-sync` tanpa keputusan pemilik.

Dokumen ini mendefinisikan bentuk request/response agar dashboard bisa dibangun paralel dengan backend. Angka pada contoh adalah **ilustrasi**, bukan data aktual.

---

## 1. Ruang lingkup

Kontrak ini mencakup pembacaan data CRM dan (fase P2) pencatatan tindak lanjut. Layanan tetap **hanya membaca dari AYO**; catatan, kampanye, dan status tindak lanjut disimpan di database layanan ini, bukan dikirim ke AYO.

Di luar ruang lingkup:

- pengiriman WhatsApp otomatis (dashboard membuka tautan `wa.me`, pengelola yang mengirim),
- pembuatan/ubah/batal booking lewat CRM,
- data coaching terstruktur (milik dashboard, bukan layanan ini — lihat §8),
- data pemain selain pemesan (belum tersedia — lihat §8).

---

## 2. Status implementasi

Jangan menganggap endpoint di dokumen ini sudah ada.

| Bagian | Endpoint | Status |
|---|---|---|
| Meta | `GET /crm/meta` | **Selesai (P1)** |
| P1 | `GET /crm/summary` | **Selesai (P1)** |
| P1 | `GET /crm/customers` | **Selesai (P1)** |
| P1 | `GET /crm/customers/{customer_key}` | **Selesai (P1)** |
| P1 | `GET /crm/customers/{customer_key}/bookings` | **Selesai (P1)** |
| P1 | `GET /crm/customers/{customer_key}/activity` | **Selesai (P1)** |
| P1 | `GET /crm/customers/{customer_key}/transactions` | **Selesai (P1)** |
| P1 | `GET /crm/habits` | **Selesai (P1)** |
| P1 | `GET /crm/retention` | **Selesai (P1)** |
| P2 | `GET /crm/segments` | **Selesai (P2)** |
| P2 | `GET /crm/segments/{segment}` | **Selesai (P2)** |
| P2 | `GET /crm/follow-ups` | **Selesai (P2)** |
| P2 | `GET/POST /crm/campaigns`, `GET/PATCH /crm/campaigns/{id}` | **Selesai (P2)** |
| P2 | `GET /crm/campaigns/{id}/targets` | **Selesai (P2)** |
| P2 | `GET/POST /crm/customers/{customer_key}/interactions` | **Selesai (P2)** |
| P2 | `GET /crm/customers/duplicate-suggestions` | **Selesai (P2)** |
| — | `POST` / `PATCH` / `DELETE /crm/customers` | **Dibatalkan** — pelanggan milik dashboard (§17, §18) |
| P2 | `POST /crm/customers/{customer_key}/merge` | **Selesai (P2)** |
| P2 | `POST /crm/customers/{customer_key}/unmerge` | **Selesai (P2)** |
| P3 | Analisis AI | Memakai endpoint P1/P2; tidak ada endpoint khusus |

Endpoint lama yang sudah berjalan dan tetap dipakai dashboard: `GET /health`, `GET /fields`, `GET /schedule`, `GET /schedule/availability`, `GET /customer`.

---

## 3. Prinsip data (wajib dipahami dashboard)

Bagian ini menentukan label yang boleh ditampilkan. Melanggar bagian ini membuat dashboard menampilkan angka yang menyesatkan.

### 3.1 Yang dihitung adalah aktivitas pemesanan, bukan pemain terverifikasi

Data AYO hanya memuat **pemesan** (`user_id` → `customer_id`), bukan daftar pemain. Satu booking bisa dipakai beberapa orang.

- Semua metrik kunjungan adalah **kunjungan pemesan**.
- Dashboard **tidak boleh** menulis "jumlah pemain" atau "kunjungan individu terverifikasi".
- Setiap respons analitik memuat `metric_basis: "booking_owner"`.

### 3.2 Durasi adalah durasi terjadwal

Tidak ada waktu mulai/selesai aktual.

- Semua durasi berlabel **terjadwal**.
- Setiap respons memuat `duration_basis: "scheduled"`.
- Jangan menulis "durasi aktual" atau "waktu bermain sebenarnya".

### 3.3 Satu booking = satu slot; satu kunjungan bisa beberapa slot

Booking 2 jam muncul sebagai dua baris. Karena itu:

- `slots` = jumlah baris booking (slot 60 menit),
- `visits` = jumlah blok waktu bersambung pada tanggal yang sama,
- `play_minutes` = panjang blok (waktu dinding, tidak dihitung dua kali bila memesan dua lapangan bersamaan),
- `court_minutes` = jumlah slot × durasi sesi (penggunaan lapangan).

Contoh: 20:00–21:00 dan 21:00–22:00 pada lapangan yang sama → `visits=1`, `slots=2`, `play_minutes=120`, `court_minutes=120`.

Contoh: dua lapangan bersamaan 20:00–21:00 → `visits=1`, `slots=2`, `play_minutes=60`, `court_minutes=120`.

### 3.4 Kunjungan hanya yang sudah terjadi

Booking bertanggal setelah hari ini (zona waktu venue) **bukan kunjungan**. Booking tersebut masuk `upcoming` dan tidak dihitung pada kunjungan, jam bermain, retensi, maupun transaksi.

### 3.5 Booking batal bukan kunjungan

Slot dianggap kunjungan bila `removed_at IS NULL` **dan** status tidak termasuk `AYO_FREE_STATUSES` (default `CANCELLED,CANCELED,EXPIRED`). Pembatalan dihitung terpisah di `cancelled_slots`.

Arti status batal di AYO masih menunggu konfirmasi (OD-4). Bila nanti terbukti berbeda, angka historis dapat berubah. Karena itu angka dihitung ulang saat dibaca, bukan disimpan sebagai snapshot.

### 3.6 Nilai transaksi hanya sebagian yang dapat dipercaya

`total_price` pada reservasi manual bernilai `0` atau `1` (placeholder). Kontrak ini memakai aturan sementara:

```
price_known = price > 1
```

- `revenue_total` hanya menjumlahkan harga yang `price_known`.
- Pelanggan dengan seluruh slot tanpa harga tetap tampil, tetapi `revenue_complete=false`.
- Dashboard **wajib** menampilkan cakupan (`revenue.coverage.pct`) di samping total transaksi.
- Jangan memakai total transaksi untuk klaim pendapatan resmi.

**Terkonfirmasi dari data AYO asli (venue 3749, 2026-11-30).** Untuk tanggal 29 Nov 2026, kalender memuat 12 baris `source_table=order` dengan harga asli (150.000–250.000, jumlah **2.080.000**) dan 37 baris `reservation` berharga `0`/`1`. Endpoint `home/3749/statistics?type=income` untuk hari yang sama bernilai **2.080.002**, yaitu tepat jumlah seluruh `total_price` (2.080.000 + dua baris berharga `1`). Artinya:

- `statistics` **bukan** sumber pendapatan independen — ia menjumlahkan `total_price` apa adanya, termasuk placeholder.
- Endpoint pembayaran pun tidak menolong: `reservation-payment/detail/20062634` mengembalikan `amount=1` (`payment_status=SUCCESS`, `notes="Promo court"`).
- Karena itu tidak ada sumber nilai transaksi manual/tamu di AYO, dan aturan `price_known = price > 1` berlaku. Harga asli hanya ada pada baris `order`.

### 3.7 Identitas pelanggan

`docs/crm.md` §7.5 mewajibkan identitas konsisten: satu pelanggan tidak boleh terpecah karena beda penulisan nama. Karena itu identitas dipetakan **dua lapis**:

1. **Akun** (`customer_id > 0`): kunci `"c:<customer_id>"`, `identity_verified = true`.
2. **Tamu/manual** (`customer_id = 0`): hanya `user_name` teks bebas. Dikelompokkan menurut nama yang dinormalkan menjadi kunci `"g:<nama-ternormalisasi>"`, `identity_verified = false`, label **"belum terverifikasi"**.

**Aturan normalisasi nama (disetujui pemilik, 30 November 2026).** Dua booking tamu dianggap orang yang sama bila nama setelah dirapikan **identik**. Perapian dilakukan dengan urutan:

1. buang spasi di awal/akhir, dan rapatkan spasi berlebih menjadi satu;
2. samakan huruf besar/kecil (kunci disimpan huruf kecil);
3. buang tanda baca.

Contoh: `Budi Santoso`, `BUDI SANTOSO`, ` Budi  Santoso `, dan `Budi Santoso.` semuanya menjadi `g:budi-santoso` → **1 orang**. Sebaliknya, `Budi S.` menghasilkan `g:budi s` dan **tidak** otomatis digabung dengan `Budi Santoso`; penggabungan nama yang beda kata dilakukan lewat alias (fase P2).

Contoh akibatnya: 30 baris booking tamu bernama `Budi Santoso` (tanpa `customer_id`) dihitung sebagai **1 kontak dengan 30 kunjungan**, bertanda "belum terverifikasi". Bila kenyataannya ada beberapa orang berbeda, pengelola memisahkannya lewat alias.

Aturan:

- Booking manual **tetap masuk** aktivitas, kunjungan, jam bermain, status, dan segmen perilaku. Mengabaikannya akan menghapus mayoritas aktivitas venue (data 29 Nov 2026: 37 dari 49 booking adalah manual).
- Pengelompokan nama bersifat **best-effort**: dua orang berbeda bernama sama bisa tergabung; satu orang dengan penulisan berbeda bisa terpecah. Karena itu disediakan **tabel alias** (`crm_customer_alias`, fase P2) agar pengelola dapat **menggabung** dan **memisah**, dan setiap kontak tamu wajib diberi penanda "identitas belum terverifikasi".
- Angka yang sensitif terhadap identitas (mis. "jumlah pelanggan berakun") dihitung hanya dari akun. Laporan aktivitas menampilkan keduanya dengan keterangan, mis. "12 dari akun + 37 tamu belum terverifikasi".
- Setiap respons pelanggan memuat `identity_verified` dan `identity` (`account` atau `guest`).
- `include_guests` (default `true`, lihat §7.3) mengatur apakah kontak tamu ikut ditampilkan.
- **Cakupan `customer-lists` (dikonfirmasi pemilik 1 Des 2026):** hanya user yang mendaftar di aplikasi AYO (`order`); reservasi manual tidak masuk. Karena itu CRM tetap dihitung dari `bookings` lokal; `customer-lists` hanya pelengkap profil akun, bukan sumber utama.

### 3.8 Riwayat data

Backfill sudah dilakukan. Riwayat analitik dimulai dari booking paling awal, **16 Agustus 2026**. Saat kontrak ini ditulis, `history_start_date` = `2026-08-16`.

Sinkronisasi rutin tetap mengambil `hari ini − 1` sampai `hari ini + 29`. Artinya:

- Data baru bertambah ke depan secara normal.
- Booking bertanggal lama **tidak disegarkan ulang** setelah keluar dari jendela. Bila booking lama batal di AYO setelah itu, statusnya di sini tetap seperti saat terakhir dibaca. Ini keterbatasan yang diketahui, bukan bug.

Aturan untuk dashboard:

- Setiap respons memuat `data_window.history_start_date` dan `history_days`.
- Bila `period.from < history_start_date` (misalnya rentang khusus sebelum 16 Agustus 2026), `data_window.partial=true`.
- Selama periode berada di dalam 16 Agustus 2026 ke atas, `partial=false` dan perbandingan "bulan lalu"/"3 bulan terakhir" boleh ditampilkan normal.

---

## 4. Konvensi umum

### 4.1 Basis dan autentikasi

- Basis: `https://api.fitcitypadel.com`
- Header wajib: `X-API-Key: <kunci>` untuk semua endpoint `/crm/*`.
- `GET /health` tidak memakai kunci.
- Tidak ada CORS. Dashboard memanggil dari server (BFF), bukan langsung dari browser.
- Rate limit: 600 request / 60 detik per kunci (default `API_RATE_LIMIT`, `API_RATE_WINDOW`). Dashboard sebaiknya menyimpan hasil `GET /crm/meta` dan tidak melakukan polling lebih cepat dari 60 detik. Batas dapat diubah lewat konfigurasi bila perlu.

### 4.2 Format

| Tipe | Format | Contoh |
|---|---|---|
| Tanggal | `YYYY-MM-DD` (lokal venue) | `2026-11-29` |
| Jam | `HH:MM` 24 jam | `20:00` |
| Timestamp | ISO 8601 UTC, akhiran `Z`, detik | `2026-11-29T15:04:05Z` |
| Uang | integer rupiah, tanpa desimal | `150000` |
| Durasi | integer menit | `120` |
| Bulan | `YYYY-MM` | `2026-11` |

Zona waktu venue dari `AYO_TZ` (default `Asia/Makassar`). Semua "hari ini" memakai zona waktu venue.

### 4.3 Error

Bentuk seragam:

```json
{"error": {"code": "invalid_parameter", "message": "Parameter 'period' tidak dikenal."}}
```

| HTTP | `code` | Kapan |
|---|---|---|
| 401 | `unauthorized` | Kunci API tidak ada/salah |
| 403 | `feature_disabled` | CRM atau data kontak dimatikan konfigurasi |
| 404 | `not_found` | `customer_key`/`campaign_id` tidak ada |
| 422 | `invalid_parameter` | Tipe/nilai parameter salah |
| 422 | `invalid_period` | Periode tidak valid atau > 366 hari |
| 429 | `rate_limited` | Melebihi batas; pesan memuat detik tunggu |
| 501 | `not_implemented` | Endpoint fase berikutnya belum aktif |
| 503 | `service_unavailable` | Database tidak dapat diakses |

Pesan untuk manusia berbahasa Indonesia; `code` bahasa Inggris `snake_case`.

### 4.4 Paginasi dan pengurutan

Semua daftar memakai:

```json
{"total": 1250, "count": 50, "limit": 50, "offset": 0, "items": []}
```

- `limit` default 50, maksimum 200 (kecuali dinyatakan lain).
- `offset` ≥ 0.
- `total` adalah jumlah setelah filter, bukan jumlah seluruh pelanggan.
- Nama array mengikuti konteks: `customers`, `visits`, `transactions`, `segments`, `items`. Field paginasi (`total`, `count`, `limit`, `offset`) selalu sama.
- Pengurutan selalu deterministik: bila nilai sama, diurutkan `customer_id` naik.

### 4.5 Envelope analitik

Semua endpoint analitik (summary, habits, segments, follow-ups, profil) memakai envelope yang sama:

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d",
    "from": "2026-10-31",
    "to": "2026-11-29",
    "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16",
    "today": "2026-11-29",
    "history_days": 106,
    "partial": false
  }
}
```

`data_window.partial` bernilai `true` bila periode analisis dimulai sebelum data tersedia. Contoh: `history_start_date=2026-08-16` dan `period=custom` dari `2026-01-01` → `partial=true`, `history_days=106`. Pada kondisi itu dashboard wajib menampilkan "Data sejak 16 Agu 2026". Rentang 30/90 hari yang berakhir hari ini sudah tercakup penuh, sehingga `partial=false`.

### 4.6 Parameter periode

`period` yang diterima:

| Nilai | Arti |
|---|---|
| `7d` | 7 hari terakhir termasuk hari ini |
| `30d` | 30 hari terakhir termasuk hari ini (default) |
| `this_month` | Tanggal 1 bulan ini sampai hari ini |
| `last_month` | Bulan lalu penuh |
| `90d` | 90 hari terakhir termasuk hari ini |
| `custom` | Memakai `from` dan `to` |

Aturan:

- `custom` wajib menyertakan `from` dan `to`; selain `custom`, `from`/`to` diabaikan.
- `from ≤ to`, maksimum 366 hari.
- `to` setelah hari ini dipotong ke hari ini; `period.clamped=true`.
- `period.compare` adalah rentang sebelumnya dengan panjang sama. Untuk `this_month`, pembanding adalah bulan kalender sebelumnya; untuk `last_month`, bulan sebelumnya lagi. Karena panjang bulan berbeda, `compare.days` bisa berbeda dari `period.days`.

---

## 5. Definisi metrik

Didefinisikan sekali di sini agar dashboard dan backend memakai arti yang sama. Nilai ambang dapat berubah; nilai aktif selalu tersedia di `GET /crm/meta`.

### 5.1 Aktivitas

| Field | Definisi |
|---|---|
| `visits` | Jumlah blok waktu bersambung pada tanggal yang sama, sudah terjadi, tidak batal |
| `slots` | Jumlah baris booking pada kunjungan tersebut |
| `play_minutes` | Panjang blok waktu (menit) |
| `court_minutes` | Jumlah slot × durasi sesi lapangan |
| `avg_session_minutes` | `play_minutes / visits`, dibulatkan |
| `avg_gap_days` | Rata-rata jarak hari antar kunjungan |
| `last_visit_date` | Tanggal kunjungan terakhir yang sudah terjadi |
| `days_since_last_visit` | `today − last_visit_date` |
| `upcoming_visits` | Blok kunjungan bertanggal setelah hari ini |
| `cancelled_slots` | Slot batal/kedaluwarsa/dihapus |

### 5.2 Status pelanggan

Satu pelanggan hanya punya satu `status` (prioritas dari atas):

| `status` | `label` (dipakai dashboard) | Syarat |
|---|---|---|
| `new` | Pelanggan Baru | Kunjungan pertama tercatat di dalam periode, tidak ada kunjungan sebelum periode |
| `declining` | Mulai Jarang Bermain | Kunjungan periode sebelumnya ≥ 2, kunjungan periode ini ≥ 1, dan ≤ 50% periode sebelumnya |
| `inactive` | Tidak Aktif | Tidak ada kunjungan di periode dan `days_since_last_visit ≥ 30` |
| `active` | Pelanggan Aktif | Punya ≥ 1 kunjungan di periode (bukan `new`/`declining`) |
| `dormant` | Pasif | Tidak ada kunjungan di periode dan `days_since_last_visit < 30` (muncul pada periode pendek) |

Setiap item pelanggan mengembalikan `status` (kunci) dan `status_label` (teks di atas) agar dashboard tidak perlu memetakan sendiri. Tag "Rutin" pada wireframe berasal dari segmen `regular` (§5.3), bukan dari `status`; dashboard menampilkannya sebagai lencana kedua bila perlu.

`status` bersifat saling eksklusif dan totalnya sama dengan jumlah pelanggan. Segmen (`segments`) boleh tumpang tindih. Pelanggan yang turun frekuensinya sampai nol masuk `inactive`/`dormant`, tetapi tetap muncul di `follow-ups` lewat alasan `frequency_declined`.

KPI `active` pada ringkasan adalah jumlah pelanggan dengan ≥ 1 kunjungan, sehingga sama dengan `status_counts.new + status_counts.declining + status_counts.active`.

### 5.3 Segmen

Satu pelanggan boleh masuk beberapa segmen.

| `key` | Label | Definisi v1 |
|---|---|---|
| `new` | Pelanggan Baru | Kunjungan pertama di periode |
| `regular` | Pelanggan Rutin | ≥ 4 kunjungan di periode |
| `high_value` | Bernilai Tinggi | Total transaksi tercatat ≥ persentil 90 di antara pelanggan yang punya harga diketahui |
| `often` | Sering Bermain | Kunjungan ≥ ambang frekuensi (`habit_visit_threshold`) |
| `long_session` | Sesi Bermain Panjang | Rata-rata durasi ≥ ambang durasi (`habit_duration_threshold`) |
| `declining` | Mulai Jarang Bermain | Sesuai §5.2 |
| `inactive` | Tidak Aktif | Sesuai §5.2 |
| `coaching` | Pelanggan Coaching | **Tidak tersedia di `ayo-sync`**; detail coaching milik dashboard (§18) |

### 5.4 Kuadran kebiasaan

Dua dimensi: frekuensi kunjungan per bulan dan rata-rata durasi sesi.

| `key` | Label |
|---|---|
| `often_long` | Sering datang, sesi panjang |
| `often_short` | Sering datang, sesi singkat |
| `rare_long` | Jarang datang, sesi panjang |
| `rare_short` | Jarang datang, sesi singkat |

Ambang default dihitung dari **median pelanggan aktif pada periode itu** (`method: "median"`), bukan angka tetap. Alternatif konfigurasi: `method: "config"` memakai nilai `CRM_HABIT_VISIT_THRESHOLD` dan `CRM_HABIT_DURATION_THRESHOLD`. Nilai yang dipakai selalu dikembalikan di respons.

### 5.5 Retensi

| Field | Definisi |
|---|---|
| `repeat_customers` | Pelanggan dengan ≥ 2 kunjungan di periode |
| `reactivated_customers` | 0 kunjungan di periode pembanding, ≥ 1 di periode ini, dan punya riwayat sebelum periode pembanding |
| `retention_pct` | Pelanggan aktif periode pembanding yang juga aktif periode ini ÷ pelanggan aktif periode pembanding × 100 |
| `repeat_rate_pct` | `repeat_customers ÷ active_customers × 100` |
| `reactivation_pct` | `reactivated_customers ÷ pelanggan tidak aktif di periode pembanding × 100` |

### 5.6 Alasan tindak lanjut

| `code` | Label | Syarat |
|---|---|---|
| `frequency_declined` | Frekuensi bermain menurun | Kunjungan turun ≥ 25% dibanding periode pembanding, pembanding ≥ 2 |
| `play_minutes_declined` | Total jam bermain menurun | `play_minutes` turun ≥ 25%, pembanding ≥ 120 menit |
| `session_shorter` | Durasi sesi memendek | Rata-rata durasi turun ≥ 20%, pembanding ≥ 60 menit |
| `new_not_returned` | Pelanggan baru belum kembali | Kunjungan pertama 7–60 hari lalu dan belum ada kunjungan kedua |
| `inactive` | Sudah lama tidak bermain | `days_since_last_visit ≥ 30` |
| `high_value_declining` | Pelanggan bernilai tinggi menurun | Masuk `high_value` dan `frequency_declined` |

### 5.7 Skor prioritas

`priority_score` 0–100, dihitung server:

```
decline   = min(1, max(0, (prev_visits - curr_visits) / max(1, prev_visits)))
inactivity= min(1, days_since_last_visit / 90)
value     = min(1, revenue_180d / max(1, p90_revenue_180d))
score     = round(100 * (0.50*decline + 0.30*inactivity + 0.20*value))
```

`priority_band`: `high` (≥ 70), `medium` (40–69), `low` (< 40). Rumus sengaja sederhana dan dapat dijelaskan ke pengelola.

---

## 6. Ringkasan endpoint

| Menu CRM | Endpoint | Fase |
|---|---|---|
| — | `GET /crm/meta` | P1 |
| A. Ringkasan Pelanggan | `GET /crm/summary` | P1 |
| B. Daftar Pelanggan | `GET /crm/customers` | P1 |
| C. Profil Pelanggan | `GET /crm/customers/{key}` | P1 |
| C. Riwayat pemesanan | `GET /crm/customers/{key}/bookings` | P1 |
| C. Grafik aktivitas | `GET /crm/customers/{key}/activity` | P1 |
| C. Riwayat transaksi | `GET /crm/customers/{key}/transactions` | P1 |
| D. Analisis Kebiasaan | `GET /crm/habits` | P1 |
| Tab Retensi (wireframe) | `GET /crm/retention`, `GET /crm/follow-ups` | P1 (retention) / P2 (daftar) |
| E. Kelompok Pelanggan | `GET /crm/segments`, `GET /crm/segments/{segment}` | P2 |
| F. Perlu Dihubungi | `GET /crm/follow-ups` | P2 |
| G. Aktivitas & Kampanye | `GET/POST /crm/campaigns`, `GET/PATCH /crm/campaigns/{id}` | P2 |
| G. Daftar sasaran | `GET /crm/campaigns/{id}/targets` | P2 |
| C/G. Catatan & komunikasi | `GET/POST /crm/customers/{key}/interactions` | P2 |
| C. Gabung/pisah pelanggan | `GET /crm/customers/duplicate-suggestions`, `POST /crm/customers/{key}/merge`, `POST /crm/customers/{key}/unmerge` | P2 |
| C. Kelola pelanggan | — (dibatalkan; pelanggan milik database dashboard, §17/§18) | — |

---

## 7. Detail endpoint

Contoh JSON di bawah memakai riwayat sejak 16 Agustus 2026. Field yang belum dapat dihitung dikembalikan `null`, dan `data_window.partial` bernilai `true` hanya bila rentang yang diminta mulai sebelum tanggal itu.

### 7.1 `GET /crm/meta`

Sumber kebenaran untuk label, ambang, dan ketersediaan data. Dashboard **wajib** memanggil ini sekali saat memuat halaman CRM, lalu menyembunyikan fitur yang `available=false`.

Request: tanpa parameter.

```json
{
  "definitions_version": "crm-6",
  "generated_at": "2026-11-29T15:04:05Z",
  "timezone": "Asia/Makassar",
  "currency": "IDR",
  "periods": [
    {"key": "7d", "label": "7 hari terakhir"},
    {"key": "30d", "label": "30 hari terakhir"},
    {"key": "this_month", "label": "Bulan ini"},
    {"key": "last_month", "label": "Bulan sebelumnya"},
    {"key": "90d", "label": "3 bulan terakhir"},
    {"key": "custom", "label": "Rentang tanggal sendiri"}
  ],
  "capabilities": {
    "customer_profiles": true,
    "customer_contact": false,
    "customer_write": false,
    "revenue": "partial",
    "actual_duration": false,
    "player_identity": false,
    "coaching": false,
    "guests_as_customers": true,
    "interactions": false,
    "campaigns": false,
    "write_enabled": false
  },
  "thresholds": {
    "active_days": 30,
    "inactive_days": 30,
    "decline_ratio": 0.5,
    "decline_min_previous_visits": 2,
    "change_pct": 25,
    "regular_min_visits": 4,
    "high_value_percentile": 90,
    "habit_method": "median",
    "habit_visit_threshold": 4.0,
    "habit_duration_threshold": 120,
    "new_not_returned_min_days": 7,
    "new_not_returned_max_days": 60
  },
  "segments": [
    {"key": "new", "label": "Pelanggan Baru", "available": true},
    {"key": "regular", "label": "Pelanggan Rutin", "available": true},
    {"key": "high_value", "label": "Bernilai Tinggi", "available": true},
    {"key": "often", "label": "Sering Bermain", "available": true},
    {"key": "long_session", "label": "Sesi Bermain Panjang", "available": true},
    {"key": "declining", "label": "Mulai Jarang Bermain", "available": true},
    {"key": "inactive", "label": "Tidak Aktif", "available": true},
    {"key": "coaching", "label": "Pelanggan Coaching", "available": false}
  ],
  "follow_up_reasons": [
    {"code": "frequency_declined", "label": "Frekuensi bermain menurun"},
    {"code": "play_minutes_declined", "label": "Total jam bermain menurun"},
    {"code": "session_shorter", "label": "Durasi sesi memendek"},
    {"code": "new_not_returned", "label": "Pelanggan baru belum kembali"},
    {"code": "inactive", "label": "Sudah lama tidak bermain"},
    {"code": "high_value_declining", "label": "Pelanggan bernilai tinggi menurun"}
  ],
  "follow_up_statuses": [
    {"key": "not_contacted", "label": "Belum dihubungi"},
    {"key": "contacted", "label": "Sudah dihubungi"},
    {"key": "responded", "label": "Merespons"},
    {"key": "interested", "label": "Berminat kembali"},
    {"key": "booked", "label": "Sudah booking"},
    {"key": "not_interested", "label": "Tidak berminat"},
    {"key": "follow_up_later", "label": "Perlu dihubungi kembali"}
  ],
  "data_window": {
    "history_start_date": "2026-08-16",
    "today": "2026-11-29",
    "history_days": 106,
    "partial": false
  },
  "warnings": [
    "Durasi bermain adalah durasi terjadwal, bukan durasi aktual.",
    "Nilai transaksi hanya mencakup booking dengan harga yang diketahui.",
    "Data coaching belum tersedia."
  ]
}
```

Catatan:

- `capabilities.customer_contact` mengikuti `AYO_EXPOSE_CUSTOMER_CONTACT`; `true` berarti nomor (dari AYO **atau** yang diisi manual) boleh tampil.
- `capabilities.customer_write` mengikuti `CRM_WRITE_ENABLED`; `true` membuka tambah/ubah/hapus pelanggan (§17).
- `capabilities.revenue` bernilai `full` bila semua slot punya harga diketahui, `partial` bila sebagian, `none` bila tidak ada.
- `capabilities.write_enabled` mengikuti `CRM_WRITE_ENABLED`; bila `false`, semua `POST`/`PATCH` mengembalikan `403 feature_disabled`.
- `warnings` boleh ditampilkan apa adanya di dashboard.

### 7.2 `GET /crm/summary`

Kartu ringkasan, tren, dan temuan.

Parameter:

| Nama | Tipe | Default | Keterangan |
|---|---|---|---|
| `period` | enum | `30d` | §4.6 |
| `from`, `to` | tanggal | — | Wajib bila `period=custom` |

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "customers": {
    "total": 1250,
    "new": 86,
    "active": 320,
    "repeat": 180,
    "reactivated": 24,
    "declining": 74,
    "inactive": 930,
    "status_counts": {
      "new": 86,
      "active": 160,
      "declining": 74,
      "inactive": 930,
      "dormant": 0
    }
  },
  "activity": {
    "visits": 1450,
    "slots": 1620,
    "play_minutes": 208800,
    "court_minutes": 216000,
    "avg_session_minutes": 144,
    "avg_gap_days": 9.4,
    "cancelled_slots": 12,
    "upcoming_visits": 310,
    "metric_basis": "booking_owner",
    "duration_basis": "scheduled"
  },
  "revenue": {
    "total": 125000000,
    "currency": "IDR",
    "avg_per_visit": 86207,
    "coverage": {
      "visits_with_known_price": 900,
      "visits_total": 1450,
      "pct": 62.1
    },
    "basis": "booking_price",
    "complete": false
  },
  "retention": {
    "retention_pct": 78.4,
    "repeat_rate_pct": 56.3,
    "reactivation_pct": 2.5
  },
  "comparison": {
    "total_customers": {"current": 1250, "previous": 1190, "change_pct": 5.0},
    "active_customers": {"current": 320, "previous": 300, "change_pct": 6.7},
    "new_customers": {"current": 86, "previous": 95, "change_pct": -9.5},
    "repeat_customers": {"current": 180, "previous": 164, "change_pct": 9.8},
    "reactivated_customers": {"current": 24, "previous": 22, "change_pct": 9.1},
    "visits": {"current": 1450, "previous": 1520, "change_pct": -4.6},
    "play_minutes": {"current": 208800, "previous": 201600, "change_pct": 3.6},
    "revenue_total": {"current": 125000000, "previous": 131000000, "change_pct": -4.6}
  },
  "trend": {
    "granularity": "day",
    "points": [
      {"date": "2026-10-31", "total_customers": 1230, "new_customers": 3, "active_customers": 40,
       "visits": 48, "play_minutes": 6900, "revenue_total": 4100000}
    ]
  },
  "findings": [
    {"code": "active_up", "tone": "positive",
     "message": "Jumlah pelanggan aktif naik 6,7% dibanding periode sebelumnya.",
     "value": 6.7, "unit": "pct"},
    {"code": "revenue_coverage_low", "tone": "warning",
     "message": "Hanya 62,1% kunjungan memiliki nilai transaksi. Total transaksi belum lengkap.",
     "value": 62.1, "unit": "pct"},
    {"code": "declining_count", "tone": "warning",
     "message": "74 pelanggan mulai jarang bermain dan perlu ditindaklanjuti.",
     "value": 74, "unit": "customers"}
  ],
  "guests": {
    "distinct_names": 42,
    "slots": 180,
    "visits": 165
  }
}
```

Aturan tambahan:

- `trend.granularity`: `day` bila periode ≤ 62 hari, `week` bila 63–180 hari, `month` bila > 180 hari. Titik memakai `date` (hari pertama bucket).
- `findings` maksimal 8 item, hanya dari kode yang didokumentasikan: `active_up`, `active_down`, `new_up`, `new_down`, `visits_up`, `visits_down`, `play_minutes_up`, `play_minutes_down`, `revenue_up`, `revenue_down`, `revenue_coverage_low`, `declining_count`, `history_partial`. `tone`: `positive`, `neutral`, `warning`.
- `guests` merangkum kontak tamu/manual "belum terverifikasi" (§3.7); `distinct_names` adalah perkiraan, dan kontak ini sudah termasuk dalam `total` pelanggan bila `include_guests=true`.
- `trend.points[].total_customers` adalah jumlah pelanggan kumulatif sampai tanggal itu (menaik), dipakai untuk grafik "Tren Pelanggan" (wireframe: kurva Total Pelanggan). `new_customers` per titik adalah pelanggan baru pada bucket itu.

### 7.3 `GET /crm/customers`

Daftar pelanggan dengan filter dan pencarian.

Parameter:

| Nama | Tipe | Default | Keterangan |
|---|---|---|---|
| `q` | string | — | Minimal 2 karakter. Nama/username; telepon/email hanya bila kontak diaktifkan |
| `period` | enum | `30d` | Periode metrik |
| `from`, `to` | tanggal | — | Untuk `period=custom` |
| `status` | enum | — | `new`, `active`, `declining`, `inactive`, `dormant` |
| `segment` | enum | — | Salah satu kunci §5.3 |
| `min_visits`, `max_visits` | int | — | Batas kunjungan |
| `min_play_minutes`, `max_play_minutes` | int | — | Batas jam bermain |
| `min_revenue`, `max_revenue` | int | — | Batas transaksi tercatat |
| `sort` | enum | `last_visit` | `last_visit`, `visits`, `play_minutes`, `revenue`, `name`, `avg_session_minutes`, `first_seen` |
| `order` | enum | `desc` | `asc`/`desc`; `name` default `asc` |
| `limit` | int | 50 | 1–200 |
| `offset` | int | 0 | |
| `include_guests` | bool | `true` | Tamu/manual tampil dengan `customer_key="g:<nama>"` dan `identity_verified=false` |
| `include_deleted` | bool | `false` | Akun yang dihapus di AYO |

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "total": 1250,
  "count": 1,
  "limit": 50,
  "offset": 0,
  "customers": [
    {
      "customer_key": "c:555",
      "customer_id": 555,
      "identity": "account",
      "name": "Pelanggan A",
      "phone": null,
      "wa_link": null,
      "first_seen_date": "2026-08-16",
      "last_visit_date": "2026-11-27",
      "days_since_last_visit": 3,
      "visits": 5,
      "slots": 6,
      "play_minutes": 300,
      "avg_session_minutes": 60,
      "revenue_total": 750000,
      "revenue_complete": true,
      "status": "active",
      "status_label": "Pelanggan Aktif",
      "segments": ["regular", "often"],
      "habit": {
        "quadrant": "often_short",
        "visits_per_month": 5.0,
        "avg_session_minutes": 60
      }
    }
  ]
}
```

Aturan:

- `phone` dan `wa_link` hanya terisi bila `capabilities.customer_contact=true`; selain itu `null`.
- `wa_link` = `https://wa.me/<digit>`; nomor dinormalisasi: buang non-digit, `0…` → `62…`, `8…` → `628…`. Bila < 10 digit → `null`.
- `revenue_complete=true` bila semua slot pada periode punya `price_known`.
- Tamu/manual (`identity="guest"`): `customer_key="g:<nama-ternormalisasi>"`, `customer_id=0`, `identity_verified=false`, dan `segments` serta `status` **tetap dihitung** seperti akun (agar identitas konsisten, `docs/crm.md` §7.5); `name` berasal dari teks bebas. Dashboard wajib memberi label "belum terverifikasi".
- Bila `q` diisi dan kontak dimatikan, pencarian hanya pada nama/username. Dashboard tidak boleh menampilkan kolom telepon dalam kondisi ini.

### 7.4 `GET /crm/customers/{customer_key}`

Profil lengkap. `customer_key` berformat `c:<id>` (akun) atau `g:<nama-ternormalisasi>` (tamu/manual, lihat §3.7).

Parameter: `period` (default `30d`), `from`, `to`.

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "customer": {
    "customer_key": "c:555",
    "customer_id": 555,
    "name": "Pelanggan A",
    "first_name": "Pelanggan",
    "username": "pelanggan_a",
    "phone": null,
    "wa_link": null,
    "email": null,
    "first_seen_date": "2026-08-16",
    "deleted_in_ayo": false,
    "ayo_lifetime": {
      "total_booking_success": 18,
      "total_booking_cancelled": 1,
      "latest_booking_date": "2026-11-25",
      "note": "Seluruh riwayat menurut AYO, bukan periode analisis."
    }
  },
  "activity": {
    "visits": 18,
    "slots": 22,
    "play_minutes": 2520,
    "court_minutes": 2640,
    "avg_session_minutes": 140,
    "avg_gap_days": 7.2,
    "visits_per_month": 4.5,
    "last_visit_date": "2026-11-25",
    "days_since_last_visit": 4,
    "upcoming_visits": 2,
    "cancelled_slots": 1,
    "metric_basis": "booking_owner",
    "duration_basis": "scheduled"
  },
  "change": {
    "visits": {"current": 2, "previous": 4, "change_pct": -50.0},
    "play_minutes": {"current": 180, "previous": 360, "change_pct": -50.0},
    "avg_session_minutes": {"current": 90, "previous": 90, "change_pct": 0.0}
  },
  "habit": {
    "quadrant": "often_short",
    "quadrant_label": "Sering datang, sesi singkat",
    "pattern_note": "Sering datang dengan durasi sesi yang relatif singkat.",
    "visits_per_month": 4.5,
    "avg_session_minutes": 90,
    "thresholds": {"visits_per_month": 4.0, "avg_session_minutes": 120},
    "method": "median"
  },
  "revenue": {
    "total": 4500000,
    "avg_per_visit": 250000,
    "coverage": {"visits_with_known_price": 16, "visits_total": 18, "pct": 88.9},
    "basis": "booking_price",
    "complete": false
  },
  "status": "active",
  "status_label": "Pelanggan Aktif",
  "segments": ["regular", "high_value", "often"],
  "follow_up": {
    "recommended": true,
    "priority_score": 72,
    "priority_band": "high",
    "reasons": [
      {
        "code": "frequency_declined",
        "label": "Frekuensi bermain menurun",
        "evidence": {"previous_visits": 4, "current_visits": 2}
      }
    ],
    "status": "contacted",
    "last_contacted_at": "2026-11-20T10:00:00Z",
    "next_follow_up_date": "2026-12-05"
  },
  "coaching": {
    "available": false,
    "reason": "data_coaching_not_available"
  },
  "monthly": [
    {"month": "2026-10", "visits": 4, "play_minutes": 480, "revenue_total": 600000,
     "cancelled_slots": 0},
    {"month": "2026-11", "visits": 2, "play_minutes": 180, "revenue_total": 300000,
     "cancelled_slots": 1}
  ],
  "recent_bookings": [],
  "recent_interactions": []
}
```

Aturan:

- `monthly` memuat maksimum 12 bulan terakhir yang ada datanya.
- `habit.pattern_note` adalah kalimat siap tampil untuk kartu "Pola bermain" (wireframe Profil); `quadrant_label` berasal dari §5.4.
- `activity.visits_per_month` adalah rata-rata sejak `first_seen_date`. Pada daftar pelanggan (§7.3), `habit.visits_per_month` adalah rata-rata pada periode terpilih.
- `recent_bookings` maksimum 5 kunjungan terakhir; bentuk sama dengan §7.5.
- `recent_interactions` maksimum 5; bentuk sama dengan §7.12.
- `follow_up.recommended=false` bila tidak ada alasan yang terpenuhi; `priority_score=0`.
- `coaching.available` bernilai `true` setelah data coaching mulai mengalir (§18); sebelum itu `false`.
- 404 `not_found` bila `customer_id` tidak ada di `customers` maupun `bookings`.

### 7.5 `GET /crm/customers/{customer_key}/bookings`

Riwayat kunjungan, dikelompokkan per blok waktu.

Parameter:

| Nama | Tipe | Default | Keterangan |
|---|---|---|---|
| `from`, `to` | tanggal | seluruh riwayat | Maksimum 366 hari |
| `include_cancelled` | bool | `true` | Sertakan slot batal |
| `limit` | int | 50 | 1–200 |
| `offset` | int | 0 | |

```json
{
  "total": 18,
  "count": 2,
  "limit": 50,
  "offset": 0,
  "grouping": "contiguous_slots",
  "visits": [
    {
      "visit_id": "2026-11-25T20:00",
      "date": "2026-11-25",
      "start_time": "20:00",
      "end_time": "22:00",
      "play_minutes": 120,
      "slots": 2,
      "court_count": 1,
      "field_names": ["Lapangan A"],
      "status": "FINISHED",
      "counts_as_visit": true,
      "price_total": 300000,
      "price_known": true,
      "payment_method": "Transfer",
      "addons": ["Sewa Raket"],
      "booking_refs": [
        {"source": "order", "booking_id": 2001},
        {"source": "order", "booking_id": 2002}
      ],
      "created_at": "2026-11-21T14:16:02Z"
    }
  ]
}
```

Aturan:

- `status` = status slot terakhir pada blok; `statuses` (array) ditambahkan bila slot dalam satu blok punya status berbeda.
- `counts_as_visit=false` untuk blok yang batal/kedaluwarsa/dihapus.
- `visit_id` stabil dan unik per pelanggan (`tanggal` + `jam mulai`).
- `price_total` hanya menjumlahkan harga `price_known`; `price_known=false` bila tidak ada slot berharga diketahui.

### 7.6 `GET /crm/customers/{customer_key}/activity`

Seri bulanan untuk grafik.

Parameter: `months` (1–24, default 12).

```json
{
  "months": 12,
  "points": [
    {"month": "2026-11", "visits": 2, "slots": 3, "play_minutes": 180,
     "court_minutes": 180, "revenue_total": 300000, "cancelled_slots": 0,
     "upcoming_visits": 2}
  ]
}
```

Bulan tanpa data tetap muncul dengan nilai `0` agar grafik tidak bolong. Bulan sebelum `history_start_date` tidak ditampilkan.

### 7.7 `GET /crm/customers/{customer_key}/transactions`

Riwayat transaksi berbasis harga booking.

Parameter: `from`, `to`, `limit`, `offset`, `include_unknown` (default `true`).

```json
{
  "summary": {
    "total": 4500000,
    "avg_per_visit": 250000,
    "coverage": {"visits_with_known_price": 16, "visits_total": 18, "pct": 88.9},
    "basis": "booking_price",
    "complete": false
  },
  "total": 18,
  "count": 2,
  "limit": 50,
  "offset": 0,
  "transactions": [
    {
      "date": "2026-11-25",
      "visit_id": "2026-11-25T20:00",
      "amount": 300000,
      "price_known": true,
      "payment_method": "Transfer",
      "payment_rule": "BAYAR LUNAS",
      "addons": ["Sewa Raket"],
      "booking_refs": [{"source": "order", "booking_id": 2001}]
    }
  ]
}
```

Catatan: tidak ada ID transaksi/pembayaran di AYO. `amount` adalah harga booking, bukan bukti pembayaran. Dashboard wajib menampilkan label "nilai tercatat".

### 7.8 `GET /crm/habits`

Analisis kebiasaan bermain.

Parameter:

| Nama | Tipe | Default | Keterangan |
|---|---|---|---|
| `period` | enum | `30d` | |
| `from`, `to` | tanggal | — | |
| `quadrant` | enum | — | `often_long`, `often_short`, `rare_long`, `rare_short` |
| `sort` | enum | `play_minutes` | `visits`, `play_minutes`, `avg_session_minutes`, `name` |
| `order` | enum | `desc` | |
| `limit` | int | 50 | 1–200 |
| `offset` | int | 0 | |

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "summary": {
    "customers_analyzed": 320,
    "avg_visits": 4.5,
    "avg_session_minutes": 144,
    "avg_play_minutes_per_customer": 653,
    "total_play_minutes": 208800,
    "total_court_minutes": 216000,
    "thresholds": {"visits_per_month": 4.0, "avg_session_minutes": 120},
    "method": "median",
    "metric_basis": "booking_owner",
    "duration_basis": "scheduled"
  },
  "trend": {
    "granularity": "month",
    "points": [
      {"month": "2026-10", "avg_visits": 4.2, "avg_session_minutes": 140,
       "play_minutes": 201600, "customers_analyzed": 300},
      {"month": "2026-11", "avg_visits": 4.5, "avg_session_minutes": 144,
       "play_minutes": 208800, "customers_analyzed": 320}
    ]
  },
  "quadrants": [
    {"key": "often_long", "label": "Sering datang, sesi panjang",
     "customers": 40, "share_pct": 12.5, "play_minutes": 36000},
    {"key": "often_short", "label": "Sering datang, sesi singkat",
     "customers": 120, "share_pct": 37.5, "play_minutes": 57600},
    {"key": "rare_long", "label": "Jarang datang, sesi panjang",
     "customers": 60, "share_pct": 18.8, "play_minutes": 43200},
    {"key": "rare_short", "label": "Jarang datang, sesi singkat",
     "customers": 100, "share_pct": 31.3, "play_minutes": 72000}
  ],
  "changes": {
    "thresholds": {"change_pct": 25, "min_previous_visits": 2},
    "frequency_down": 74,
    "frequency_up": 40,
    "duration_down": 30,
    "duration_up": 22,
    "top_frequency_down": [
      {"customer_key": "c:555", "name": "Pelanggan A",
       "previous": 12, "current": 4, "change_pct": -66.7}
    ],
    "top_duration_down": [
      {"customer_key": "c:556", "name": "Pelanggan B",
       "previous": 120, "current": 60, "change_pct": -50.0}
    ]
  },
  "total": 320,
  "count": 1,
  "limit": 50,
  "offset": 0,
  "customers": [
    {"customer_key": "c:555", "name": "Pelanggan A", "visits": 5,
     "play_minutes": 300, "avg_session_minutes": 60,
     "habit": {"quadrant": "often_short", "visits_per_month": 5.0}}
  ]
}
```

Aturan:

- `customers` memakai bentuk item §7.3, ditambah `habit` (contoh di atas dipersingkat).
- `summary.avg_play_minutes_per_customer` = `total_play_minutes / customers_analyzed` (rata-rata jam bermain per pelanggan pada periode), dipakai kartu "Total Jam Bermain" wireframe halaman Analisis yang berlabel per bulan.
- `trend.points` adalah seri bulanan (maksimum 12 bulan) untuk grafik "Tren Perubahan" (frekuensi & durasi). Bulan tanpa data bernilai 0 dan tidak ditampilkan sebelum `history_start_date`.
- `share_pct` dihitung terhadap `customers_analyzed`.
- `changes` membandingkan periode ini dengan `period.compare`; hanya pelanggan dengan pembanding ≥ 2 kunjungan yang dihitung.
- Bila `customers_analyzed < 30`, `method` tetap dilaporkan tetapi dashboard menampilkan peringatan "sampel kecil".

### 7.9 `GET /crm/segments`

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "segments": [
    {"key": "new", "label": "Pelanggan Baru", "customers": 86,
     "visits": 86, "play_minutes": 10320, "revenue_total": 4300000,
     "available": true,
     "definition": "Kunjungan pertama tercatat di dalam periode."},
    {"key": "high_value", "label": "Bernilai Tinggi", "customers": 45,
     "visits": 540, "play_minutes": 64800, "revenue_total": 38500000,
     "available": true,
     "definition": "Total transaksi tercatat pada persentil 90."},
    {"key": "coaching", "label": "Pelanggan Coaching", "customers": null,
     "visits": null, "play_minutes": null, "revenue_total": null,
     "available": false, "reason": "data_coaching_not_available"}
  ]
}
```

Parameter: `period`, `from`, `to`.

Aturan:

- Angka agregat (`visits`, `play_minutes`, `revenue_total`) hanya menjumlahkan anggota segmen pada periode terpilih.
- `revenue_total` mengikuti aturan §3.6 dan tetap berlabel "tercatat". Segmen dengan data tidak tersedia mengembalikan `null`.
- Segmen boleh tumpang tindih, sehingga jumlah `customers` antar segmen tidak harus sama dengan total pelanggan.

### 7.10 `GET /crm/segments/{segment}`

Daftar anggota segmen. Parameter, bentuk respons, dan aturan sama dengan §7.3, dengan `segment` pada path (filter `segment` query diabaikan). `total` adalah jumlah anggota segmen setelah filter tambahan.

404 `not_found` bila `segment` tidak dikenal.

### 7.11 `GET /crm/follow-ups`

Daftar pelanggan yang perlu dihubungi, berurutan prioritas.

Parameter:

| Nama | Tipe | Default | Keterangan |
|---|---|---|---|
| `period` | enum | `30d` | Jendela perbandingan |
| `from`, `to` | tanggal | — | |
| `reason` | enum | — | Salah satu kode §5.6 |
| `status` | enum | — | Status tindak lanjut |
| `priority_band` | enum | — | `high`, `medium`, `low` |
| `sort` | enum | `priority` | `priority`, `last_visit`, `revenue` |
| `limit` | int | 50 | 1–200 |
| `offset` | int | 0 | |

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "total": 74,
  "count": 2,
  "limit": 50,
  "offset": 0,
  "items": [
    {
      "customer_key": "c:555",
      "name": "Pelanggan A",
      "phone": null,
      "wa_link": null,
      "last_visit_date": "2026-10-25",
      "days_since_last_visit": 35,
      "previous": {"visits": 4, "play_minutes": 480, "avg_session_minutes": 120},
      "current": {"visits": 1, "play_minutes": 60, "avg_session_minutes": 60},
      "change": {"visits_pct": -75.0, "play_minutes_pct": -87.5},
      "reasons": [
        {"code": "frequency_declined", "label": "Frekuensi bermain menurun",
         "evidence": {"previous_visits": 4, "current_visits": 1}}
      ],
      "priority_score": 82,
      "priority_band": "high",
      "segments": ["regular", "declining"],
      "follow_up_status": "not_contacted",
      "last_contacted_at": null,
      "next_follow_up_date": null,
      "last_interaction": null
    }
  ]
}
```

Aturan:

- Hanya pelanggan dengan minimal satu alasan yang masuk.
- `status` pada filter dan `follow_up_status` pada item merujuk ke status tindak lanjut terakhir (dari interaksi), default `not_contacted`.
- `wa_link` mengikuti aturan §7.3.
- Alasan harus selalu disertai `evidence`; dashboard tidak boleh menampilkan alasan tanpa angka pendukung.
- Pelanggan yang baru sekali bermain dan belum lewat 7 hari tidak masuk `new_not_returned`.

### 7.12 Interaksi (catatan & komunikasi)

`GET /crm/customers/{customer_key}/interactions`

Parameter: `kind` (`note`, `whatsapp`, `call`, `other`), `limit` (default 50, maks 200), `offset`.

```json
{
  "total": 2,
  "count": 2,
  "limit": 50,
  "offset": 0,
  "items": [
    {
      "id": 12,
      "customer_key": "c:555",
      "kind": "whatsapp",
      "campaign_id": 3,
      "follow_up_status": "contacted",
      "note": "Ditawari jadwal Sabtu sore.",
      "next_follow_up_date": "2026-12-05",
      "actor": "pengelola",
      "created_at": "2026-11-29T10:00:00Z"
    }
  ]
}
```

`POST /crm/customers/{customer_key}/interactions`

```json
{
  "kind": "whatsapp",
  "campaign_id": 3,
  "follow_up_status": "contacted",
  "note": "Ditawari jadwal Sabtu sore.",
  "next_follow_up_date": "2026-12-05",
  "actor": "pengelola"
}
```

| Field | Wajib | Aturan |
|---|---|---|
| `kind` | ya | `note`, `whatsapp`, `call`, `other` |
| `campaign_id` | tidak | Harus kampanye yang ada dan target pelanggan tersebut |
| `follow_up_status` | tidak | Enum §7.1; default `contacted` untuk `whatsapp`/`call`, `not_contacted` untuk `note` |
| `note` | tidak | Maks 2000 karakter |
| `next_follow_up_date` | tidak | `YYYY-MM-DD`, tidak sebelum hari ini |
| `actor` | tidak | Maks 80 karakter |

Respons `201`:

```json
{
  "id": 12,
  "customer_key": "c:555",
  "kind": "whatsapp",
  "campaign_id": 3,
  "follow_up_status": "contacted",
  "note": "Ditawari jadwal Sabtu sore.",
  "next_follow_up_date": "2026-12-05",
  "actor": "pengelola",
  "created_at": "2026-11-29T10:00:00Z"
}
```

Aturan:

- Interaksi tidak pernah diubah/dihapus; koreksi dilakukan dengan interaksi baru.
- `actor` diisi dashboard dan **tidak diverifikasi** server, karena layanan ini memakai satu kunci API. Jangan memakai `actor` sebagai bukti audit resmi.
- Bila `CRM_WRITE_ENABLED=false` → `403 feature_disabled`.
- `note` tidak boleh memuat data pelanggan lain; ini tanggung jawab pengelola, bukan validasi server.

### 7.13 Kampanye

`POST /crm/campaigns`

```json
{
  "name": "Ajak Pelanggan Kembali",
  "segment": "declining",
  "period": "30d",
  "message_template": "Halo {nama}, sudah lama tidak bermain di Fit City. Mau main lagi?",
  "note": "Prioritas pelanggan rutin yang menurun."
}
```

| Field | Wajib | Aturan |
|---|---|---|
| `name` | ya | 3–120 karakter |
| `segment` | ya | Kunci segmen yang `available=true` |
| `period` | tidak | Default `30d`; menentukan snapshot target |
| `message_template` | tidak | Maks 1000 karakter; `{nama}` diganti dashboard, bukan server |
| `note` | tidak | Maks 2000 karakter |

Server mengambil snapshot target saat pembuatan. Respons `201`:

```json
{
  "campaign_id": 3,
  "name": "Ajak Pelanggan Kembali",
  "segment": "declining",
  "period": "30d",
  "status": "draft",
  "target_count": 24,
  "message_template": "Halo {nama}, ...",
  "note": "Prioritas pelanggan rutin yang menurun.",
  "created_at": "2026-11-29T15:04:05Z",
  "updated_at": "2026-11-29T15:04:05Z"
}
```

`GET /crm/campaigns?status=&limit=&offset=` → `{total,count,limit,offset,items:[...]}` dengan bentuk item di atas.

`GET /crm/campaigns/{campaign_id}`

```json
{
  "campaign_id": 3,
  "name": "Ajak Pelanggan Kembali",
  "segment": "declining",
  "period": "30d",
  "status": "active",
  "target_count": 24,
  "status_counts": {
    "not_contacted": 12,
    "contacted": 6,
    "responded": 3,
    "interested": 1,
    "booked": 2,
    "not_interested": 0,
    "follow_up_later": 0
  },
  "booked_after_contact": 2,
  "message_template": "Halo {nama}, ...",
  "note": "...",
  "created_at": "2026-11-29T15:04:05Z",
  "updated_at": "2026-11-29T15:04:05Z"
}
```

`PATCH /crm/campaigns/{campaign_id}` body `{name?, status?, message_template?, note?}`. `status`: `draft`, `active`, `completed`, `archived`. Tidak boleh mengubah `segment` setelah dibuat.

`GET /crm/campaigns/{campaign_id}/targets?status=&limit=&offset=`

```json
{
  "total": 24,
  "count": 2,
  "limit": 50,
  "offset": 0,
  "items": [
    {
      "customer_key": "c:555",
      "name": "Pelanggan A",
      "phone": null,
      "wa_link": null,
      "last_visit_date": "2026-10-25",
      "previous": {"visits": 4},
      "current": {"visits": 1},
      "follow_up_status": "contacted",
      "last_contacted_at": "2026-11-20T10:00:00Z",
      "next_follow_up_date": "2026-12-05",
      "booked_after_contact": false,
      "booking_after_contact_date": null
    }
  ]
}
```

`booked_after_contact` dihitung server: ada kunjungan bertanggal setelah `last_contacted_at` (tanggal venue) dan masih dalam periode kampanye + 60 hari.

### 7.14 `GET /crm/retention`

Halaman Retensi (tab "Retensi" pada wireframe). Ringkasan retensi, tren bulanan, dan kelompok pelanggan berisiko.

Parameter:

| Nama | Tipe | Default | Keterangan |
|---|---|---|---|
| `period` | enum | `30d` | §4.6 |
| `from`, `to` | tanggal | — | Wajib bila `period=custom` |
| `months` | int | 12 | 1–24, panjang tren bulanan |

```json
{
  "generated_at": "2026-11-29T15:04:05Z",
  "definitions_version": "crm-6",
  "period": {
    "key": "30d", "from": "2026-10-31", "to": "2026-11-29", "days": 30,
    "clamped": false,
    "compare": {"from": "2026-10-01", "to": "2026-10-30", "days": 30}
  },
  "data_window": {
    "history_start_date": "2026-08-16", "today": "2026-11-29",
    "history_days": 106, "partial": false
  },
  "summary": {
    "active_customers": 320,
    "at_risk_customers": 124,
    "repeat_customers": 180,
    "reactivated_customers": 24,
    "retention_pct": 72.5,
    "repeat_rate_pct": 56.3,
    "reactivation_pct": 2.5
  },
  "comparison": {
    "retention_pct": {"current": 72.5, "previous": 70.4, "change_pct": 3.0},
    "at_risk_customers": {"current": 124, "previous": 113, "change_pct": 9.7},
    "reactivated_customers": {"current": 24, "previous": 22, "change_pct": 9.1}
  },
  "trend": {
    "granularity": "month",
    "points": [
      {"month": "2026-10", "retention_pct": 70.4, "active_customers": 300, "at_risk_customers": 113},
      {"month": "2026-11", "retention_pct": 72.5, "active_customers": 320, "at_risk_customers": 124}
    ]
  },
  "risk_groups": [
    {"key": "frequency_declined", "label": "Jarang Bermain", "customers": 52, "share_pct": 41.9},
    {"key": "duration_declined", "label": "Durasi Menurun", "customers": 43, "share_pct": 34.7},
    {"key": "inactive", "label": "Tanpa Kunjungan > 30 Hari", "customers": 29, "share_pct": 23.4}
  ]
}
```

Aturan:

- `summary.at_risk_customers` = jumlah pelanggan dengan ≥ 1 alasan §5.6 pada periode itu; nilainya sama dengan `total` pada `GET /crm/follow-ups` dengan parameter periode yang sama.
- `summary.retention_pct` mengikuti definisi §5.5. `repeat_customers`, `reactivated_customers`, `repeat_rate_pct`, `reactivation_pct` sama seperti `GET /crm/summary`.
- `trend.points[].retention_pct` dihitung per bulan kalender: pelanggan aktif pada bulan sebelumnya yang juga aktif pada bulan itu (maksimum `months` bulan, tidak melewati `history_start_date`). Nilai bulan berjalan belum final dan diperbarui saat data bertambah.
- `risk_groups` **saling eksklusif** agar `share_pct` berjumlah 100: setiap pelanggan berisiko masuk tepat satu grup menurut prioritas `inactive` → `frequency_declined` → `duration_declined` → `other`. Daftar lengkap semua alasan per pelanggan tetap tersedia di `GET /crm/follow-ups`.
- Kartu "Ringkasan Retensi" dan "Pelanggan Berisiko" wireframe memakai `summary` + `comparison`; bar "Kelompok Pelanggan Berisiko" memakai `risk_groups`; grafik "Tren Retensi" memakai `trend`. Tabel pelanggan berisiko memakai `GET /crm/follow-ups` (P2).

---

## 8. Ketersediaan data vs kebutuhan CRM

Diperiksa dari skema `bookings`/`customers` dan respons kalender AYO.

| Kebutuhan | Sumber saat ini | Status | Catatan |
|---|---|---|---|
| ID pelanggan | `bookings.customer_id`, `customers.customer_id` | Ada | `0` = tamu/manual |
| Nama | `customers.name`, `bookings.customer` | Ada | |
| Nomor WhatsApp | `customers.phone` (Open API `booker_phone`) | **Open API resmi: ada** (bisa `-`/kosong) | Produksi memakai Open API resmi, bukan `customer-lists` (§18.2) |
| Email | `customers.email` (Open API `booker_email`) | **Open API resmi: ada** (bisa kosong) | Sama seperti di atas |
| ID pemesanan | `(source, booking_id)` | Ada | Kunci gabungan |
| Tanggal pemesanan | `bookings.created_at` | Ada | UTC |
| Tanggal bermain | `bookings.booking_date` | Ada | Lokal venue |
| Waktu mulai/selesai | `bookings.start_time`, `end_time` | Ada | Terjadwal |
| Durasi aktual | — | **Tidak ada** | Hanya terjadwal |
| Status pemesanan | `bookings.status` | Ada; Open API memberi `SUCCESS`/`FINISHED`/`PENDING`/`CANCELLED` | Nilai batal terkonfirmasi `CANCELLED` lewat Open API (§18.2); aturan hitungnya di §18.7 |
| ID transaksi | — | **Tidak ada** | Tidak ada tabel pembayaran |
| Nilai transaksi | `bookings.price` | **Sebagian** | Placeholder `0`/`1` pada reservasi manual |
| Data coaching | booking `reservation` kiriman dashboard | **Bukan urusan `ayo-sync`** | Detail (paket/sisa sesi) milik dashboard; CRM hanya melihat booking biasa (§18) |
| Identitas pemain | — | **Tidak ada** | Hanya pemesan |
| Riwayat data | `bookings` | **Ada** | Backfill sejak 16 Agu 2026; data lama tidak disegarkan ulang (§3.8) |
| Catatan pengelola | — | **Belum ada** | Tabel baru (P2) |
| Riwayat komunikasi | — | **Belum ada** | Tabel baru (P2) |

Konsekuensi yang harus tercermin di UI:

1. Menu "Coaching" disediakan dashboard, bukan layanan ini (§18).
2. Jangan menampilkan "pendapatan" sebagai angka final; gunakan "nilai transaksi tercatat" + cakupan.
3. Jangan menampilkan "jumlah pemain" atau "kunjungan pemain".
4. Jangan menampilkan tren sebelum `history_start_date`; tampilkan keterangan data terbatas.
5. Tamu/manual dikelompokkan menurut nama (best-effort) dengan label "belum terverifikasi", dan dapat digabung/dipisah lewat alias (§3.7).
6. Untuk reservasi manual/tamu, jangan menampilkan nominal sebagai "pendapatan" — nilainya tidak tersedia di AYO (§3.6, §8.1).

### 8.1 Hasil audit endpoint internal AYO (30 Nov 2026, venue 3749)

Diuji sekali terhadap AYO asli, read-only (`GET`), hanya URL yang disetujui pemilik. Kesimpulan per endpoint:

| Endpoint (via `url_path`) | Hasil | Dipakai CRM? |
|---|---|---|
| `venue/3749/field-list` | 6 lapangan. Tiap lapangan: `name`, `status="ACTIVE"`, `base_price` (mis. 250.000), `strike_price`, `duration_per_session=60`, `sport` (`Padel`, id 12). **Tidak memuat jam buka/tutup.** | Ya — metadata lapangan |
| `venue/3749/reservations-calendar&date=…` | Mengembalikan **semua** lapangan venue; menambah `field_ids[]` **tidak mengubah** hasil (49 booking sama). | Ya — sumber utama |
| `venue/3749/get-additional-service-products&start_from=0&limit=10` | 3 layanan: `Ball Machine`, `Makanan` (mix platter), `Sewa Raket`. Berisi nama, kuota, lapangan aktif. **Tanpa harga.** | Hanya katalog, bukan transaksi |
| `home/3749/statistics&new_statistic=true&type=income&limit=13` | `limit` diabaikan → 30 entri harian `{day_name,total}` untuk bulan berjalan. `total` = jumlah `total_price` termasuk placeholder. | **Tidak** — bukan pendapatan bersih |
| `venue-owner/reservation-payment/detail/{reservation_time_id}?venue_id=3749` | `data.payments[]` + `is_eligible_add_new_payment`. Ada `payment_status`, `payment_method`, `payment_date`, tapi nominal reservasi manual = placeholder (`1`). | Hanya jejak pembayaran |

Catatan penting: karena `field_ids[]` tidak menyaring, lapangan di luar daftar konfigurasi pun akan ikut muncul bila venue menambah lapangan. Pemetaan wajib per `field_id`, dan `field_id` tak dikenal diabaikan (jangan dianggap booking hilang).

**Open API resmi (rencana produksi, 30 Nov 2026).** `GET /list-bookings/{venue_code}` mengembalikan `order_detail_id`, `booking_id`, `field_id`, `field_name`, `date`, `start_time`, `end_time`, `total_price`, `status` (`SUCCESS`/`FINISHED`/`PENDING`/`CANCELLED`), `booker_name`, `booker_phone`, `booker_email`, `booking_source`, `created_at`, `note`. Ini **lebih lengkap** daripada kalender internal: ada kontak pemesan dan status batal. Rencana: produksi membaca dari endpoint ini, bukan dari `reservations-calendar`.

---

## 9. Kebutuhan implementasi (belum dikerjakan)

### 9.1 Konfigurasi baru

| Variabel | Default | Fungsi |
|---|---|---|
| `CRM_ENABLED` | `true` | Mematikan seluruh `/crm/*` dengan `403` |
| `CRM_WRITE_ENABLED` | `false` | Mengaktifkan interaksi & kampanye |
| `CRM_INACTIVE_DAYS` | `30` | Ambang tidak aktif |
| `CRM_DECLINE_RATIO` | `0.5` | Rasio penurunan |
| `CRM_DECLINE_MIN_PREVIOUS_VISITS` | `2` | Minimum kunjungan periode sebelumnya untuk menilai penurunan |
| `CRM_CHANGE_PCT` | `25` | Ambang perubahan (%) untuk alasan tindak lanjut |
| `CRM_REGULAR_MIN_VISITS` | `4` | Ambang pelanggan rutin |
| `CRM_HIGH_VALUE_PERCENTILE` | `90` | Persentil segmen bernilai tinggi |
| `CRM_HABIT_METHOD` | `median` | `median` atau `config` |
| `CRM_HABIT_VISIT_THRESHOLD` | `4` | Dipakai bila method `config` |
| `CRM_HABIT_DURATION_THRESHOLD` | `120` | Dipakai bila method `config` |
| `CRM_PRICE_KNOWN_MIN` | `2` | Ambang `price_known` (lihat §3.6) |
| `CRM_ALIAS_ENABLED` | `true` | Mengaktifkan saran & endpoint gabung/pisah (§16) |
| `CRM_ALIAS_MIN_SCORE` | `0.7` | Ambang skor saran gabung (§16.5) |

### 9.2 Skema baru (fase P2)

```
crm_campaigns (
  tenant_id, campaign_id, name, segment, period,
  message_template, note, status,
  created_at, updated_at
)

crm_campaign_targets (
  tenant_id, campaign_id, customer_id,
  snapshot_json, created_at,
  PRIMARY KEY (tenant_id, campaign_id, customer_id)
)

crm_interactions (
  tenant_id, interaction_id, customer_id, campaign_id,
  kind, follow_up_status, note, next_follow_up_date, actor, created_at
)

crm_customer_alias (
  tenant_id, canonical_key, alias_key, name_override,
  created_at,
  PRIMARY KEY (tenant_id, alias_key)
)

crm_customer_profile (
  tenant_id, customer_key, display_name, phone, email, note, tags,
  source, created_at, updated_at, deleted_at,
  PRIMARY KEY (tenant_id, customer_key)
)
```

Migrasi mengikuti pola `app/migrate.py` yang ada (idempoten, tanpa menghapus data). Tidak ada perubahan pada tabel `bookings`/`customers`.

Catatan implementasi (1 Desember 2026):

- Kolom pelanggan pada tabel CRM memakai `customer_key` teks (bukan `customer_id`), karena tamu tidak punya ID numerik.
- `crm_customer_profile` **tidak dibuat** karena CRUD pelanggan (§17) dibatalkan.
- `crm_campaigns.campaign_id` memakai `INTEGER PRIMARY KEY AUTOINCREMENT` (global); pemisahan tetap lewat `tenant_id`.
- Interaksi/kampanye/alias disimpan sebagai data lokal; tidak ada data pelanggan yang dikirim ke AYO.

### 9.3 Modul

- `app/crm_metrics.py` — agregasi murni dari SQLite (tanpa I/O jaringan).
- `app/crm.py` — endpoint FastAPI, memakai `clock.venue_today()`.
- `app/crm_store.py` — tulis/baca interaksi, kampanye, alias gabung/pisah, dan target kampanye (P2).

**Status P2 (1 Desember 2026):** `crm_store.py` sudah ada; tabel CRM dibuat di `db.py` (`crm_campaigns`, `crm_campaign_targets`, `crm_interactions`, `crm_customer_alias`). Seluruh endpoint P2 terdaftar dan dilindungi `X-API-Key`; endpoint tulis mengembalikan `403 feature_disabled` bila `CRM_WRITE_ENABLED=false`, dan endpoint alias juga menuntut `CRM_ALIAS_ENABLED=true`.

Dua penyimpangan kecil dari contoh kontrak, dicatat agar tidak mengejutkan dashboard:

- Respons `POST /crm/customers/{key}/merge` mengembalikan `{customer_key, merged_keys, customer}` dengan `customer` berbentuk ringkas `customer_item` (§7.3), bukan seluruh envelope profil §7.4. Dashboard memuat ulang profil lewat `GET /crm/customers/{key}` setelah gabung.
- `capabilities.customer_write` selalu `false` karena CRUD pelanggan (§17) dibatalkan; kapabilitas tulis CRM ditunjukkan `capabilities.write_enabled`.

Perhitungan dilakukan saat request. Untuk 1 vCPU, target: `GET /crm/summary` 30 hari < 300 ms pada 10.000 pelanggan. Bila terlampaui, tambahkan cache 60 detik di memori (bukan tabel baru).

---

## 10. Rencana bertahap

| Fase | Isi | Ketergantungan | Kriteria terima |
|---|---|---|---|
| F0 | Konfirmasi §11 | Pemilik | Identitas pelanggan dari data booking siap (akun `c:<id>` + tamu `g:<nama>`, §3.7); kontak (WhatsApp/email) menunggu akses resmi AYO (§11) |
| F1 | `meta`, `summary`, `customers`, profil, bookings, activity, transactions, habits, `retention` | F0 | Semua test lulus; angka cocok dengan query manual; `history_partial` benar |
| F2 | Segmen, follow-ups, interaksi, kampanye, gabung/pisah tamu | F1 | **Selesai (1 Des 2026)**; status tindak lanjut tercatat; `booked_after_contact` benar |
| F3 | Analisis AI | F1/F2 | AI hanya memakai endpoint ini; tidak mengarang angka |

Pengujian wajib per fase:

- batas periode (hari pertama/terakhir, bulan kalender, `clamped`),
- booking 2 jam → 1 kunjungan, 2 slot,
- dua lapangan bersamaan → `play_minutes` tidak dobel,
- booking batal/`removed` tidak dihitung,
- booking masa depan tidak dihitung,
- harga `0`/`1` tidak masuk `revenue_total`,
- tamu/manual ikut terhitung (§3.7), dikelompokkan per nama ternormalisasi, dan bertanda "belum terverifikasi",
- `retention.risk_groups` sejalan dengan daftar `follow-ups` (pelanggan berisiko sama),
- `history_partial` saat rentang diminta mulai sebelum 16 Agu 2026,
- zona waktu venue di sekitar tengah malam,
- tidak ada nomor telepon/nama pelanggan di log,
- `AYO_EXPOSE_CUSTOMER_CONTACT=false` → `phone=null`, pencarian telepon tidak aktif.

---

## 11. Keputusan yang dibutuhkan

**Sudah diputuskan:**

- **Riwayat data (selesai).** Backfill sudah dilakukan. Data tercatat sejak booking pertama, **16 Agustus 2026**, sehingga rentang "bulan lalu" dan "3 bulan terakhir" sudah setara. Sinkronisasi rutin tetap maju 30 hari (lihat §3.8 untuk keterbatasan penyegaran data lama).
- **Nilai transaksi (selesai).** Terbukti dari data AYO (§3.6): `total_price` `0`/`1` pada reservasi manual adalah placeholder, `price_known = price > 1`, dan tidak ada sumber nilai transaksi manual (statistik maupun pembayaran) yang dapat menggantikannya.
- **Identitas pelanggan (selesai).** Model dua lapis (§3.7): akun berkunci `c:<id>`, tamu/manual dikelompokkan menurut nama ternormalisasi berkunci `g:<nama>` dengan penanda "belum terverifikasi", plus alat gabung/pisah (alias). **Nama tamu yang sama setelah dirapikan (huruf besar/kecil, spasi, tanda baca) = 1 kontak** (disetujui 30 Nov 2026). Memenuhi `docs/crm.md` §7.5.

**Masih dibutuhkan:**

1. **Kontak pelanggan dari AYO (WhatsApp/email).** Terjawab oleh rencana Open API resmi: `list-bookings` mengembalikan `booker_phone`/`booker_email` (§18.2), sehingga `customer-lists` tidak diperlukan. Sisa keputusan: apakah kontak itu boleh ditampilkan (`AYO_EXPOSE_CUSTOMER_CONTACT`), dan apakah nilai kosong (`-`) dilengkapi dari data pelanggan dashboard.

---

## 12. Lampiran: pemetaan wireframe dashboard → endpoint

Acuan visual: `docs/design/wireframe-crm-desktop.html`. Tab atas: **Ringkasan** (p1), **Data** (p2), **Analisis** (p3), **Retensi** (p5). **Profil Pelanggan** (p4) dibuka dari tombol "Lihat" di tab Data (bukan tab tersendiri).

### 12.1 Tab Ringkasan (p1)

| Widget wireframe | Sumber |
|---|---|
| KPI Total Pelanggan + selisih | `summary.customers.total`, `summary.comparison.total_customers` |
| KPI Pelanggan Baru + selisih | `summary.customers.new`, `comparison.new_customers` |
| KPI Pelanggan Aktif + selisih | `summary.customers.active`, `comparison.active_customers` |
| KPI Pelanggan Kembali + selisih | `summary.customers.repeat`, `comparison.repeat_customers` (definisi §5.5) |
| KPI Total Jam Bermain + selisih | `summary.activity.play_minutes`, `comparison.play_minutes` |
| Grafik "Tren Pelanggan" (2 kurva) | `summary.trend.points[]`: `total_customers` + `active_customers` |
| Grafik "Aktivitas Bermain" (2 seri) | `summary.trend.points[]`: `visits` + `play_minutes` |
| Donut "Kelompok Pelanggan" | `summary.customers.status_counts` (bagian eksklusif §5.2); dashboard memakai `status_label`; "Lainnya" = `inactive` + `dormant` |
| Kartu "Insight" | `summary.findings[]` (`message`, `tone`, `code`) |
| Tabel "Pelanggan yang Perlu Diperhatikan" | `follow-ups` (`name`, `last_visit_date`, `reasons[].label`) — P2 |

### 12.2 Tab Data (p2)

| Widget wireframe | Sumber |
|---|---|
| Pencarian "nama atau nomor WhatsApp" | `customers.q` (nomor hanya bila `capabilities.customer_contact=true`) |
| Filter "Semua Status" | `customers.status` |
| Filter "Semua Aktivitas" | `customers.segment` atau `min_visits`/`min_play_minutes` |
| Filter periode | `customers.period` |
| Urutan "Terakhir Bermain" | `customers.sort=last_visit` + `order` |
| Kolom Nama | `customers[].name` + `identity_verified` (§3.7) |
| Kolom No. WhatsApp | `customers[].phone` / `wa_link` — **null** selama kontak belum tersedia (§8) |
| Kolom Terakhir Bermain | `customers[].last_visit_date` |
| Kolom Kunjungan | `customers[].visits` |
| Kolom Jam Bermain | `customers[].play_minutes` (menit → jam di dashboard) |
| Kolom Total Transaksi | `customers[].revenue_total` + `revenue_complete` (label "tercatat", §3.6) |
| Kolom Status | `customers[].status` / `status_label`; lencana tambahan "Rutin" bila `segments` memuat `regular` |
| Tombol "Lihat" | `customer_key` → §7.4 |
| Paginasi "1–6 dari 250" | `total`, `count`, `limit`, `offset` |
| Tombol "Export Excel" | Dashboard membaca seluruh halaman `/crm/customers` (`limit=200`) dan menyusun berkasnya sendiri; tidak ada endpoint ekspor khusus |
| Kotak "Mungkin orang yang sama" | `GET /crm/customers/duplicate-suggestions` → `POST /crm/customers/{key}/merge` (§16) — P2 |

### 12.3 Tab Analisis (p3)

| Widget wireframe | Sumber |
|---|---|
| KPI Rata-rata Kunjungan | `habits.summary.avg_visits` (per bulan) |
| KPI Rata-rata Durasi | `habits.summary.avg_session_minutes` |
| KPI Total Jam Bermain | `habits.summary.avg_play_minutes_per_customer` (per pelanggan per bulan) |
| KPI Pelanggan Dianalisis | `habits.summary.customers_analyzed` |
| Donut "Kelompok Kebiasaan Bermain" | `habits.quadrants[]` (`label`, `customers`, `share_pct`) |
| Grafik "Tren Perubahan" (frekuensi + durasi) | `habits.trend.points[]` (`avg_visits`, `avg_session_minutes`) |
| Strip insight | Turunan `habits.quadrants` (mis. jumlah `share_pct` kuadran sesi panjang) |
| Daftar pelanggan (opsional) | `habits.customers[]` (bentuk item §7.3) |

### 12.4 Profil Pelanggan (p4)

| Widget wireframe | Sumber |
|---|---|
| Kepala: nama, telepon, status | `customer.name`, `customer.phone` (null bila kontak mati), `status_label` |
| KPI Pertama Bermain | `customer.first_seen_date` |
| KPI Total Kunjungan | `activity.visits` |
| KPI Total Jam Bermain | `activity.play_minutes` |
| KPI Total Transaksi | `revenue.total` + `revenue.coverage` |
| Tab "Aktivitas Bermain" + grafik 6 bulan | `activity` + `GET /crm/customers/{key}/activity?months=6` |
| Tab "Transaksi" | `GET /crm/customers/{key}/transactions` |
| Tab "Coaching" | `coaching.available=false` → tab disembunyikan sampai data ada (§8) |
| Tab "Catatan" | `GET/POST /crm/customers/{key}/interactions` — P2 |
| Kartu "Ringkasan Kebiasaan" | `activity.visits_per_month`, `activity.avg_session_minutes`, `activity.play_minutes`, `habit.pattern_note` |
| Tombol "Hubungi via WhatsApp" | `customer.wa_link` — nonaktif bila `null` |
| Riwayat pemesanan | `GET /crm/customers/{key}/bookings` |
| Tombol "Pisahkan" (kontak gabungan) | `POST /crm/customers/{key}/unmerge` (§16) — P2 |

### 12.5 Tab Retensi (p5)

| Widget wireframe | Sumber |
|---|---|
| Kartu "Ringkasan Retensi" + selisih | `retention.summary.retention_pct`, `retention.comparison.retention_pct` |
| Kartu "Pelanggan Berisiko" + selisih | `retention.summary.at_risk_customers`, `retention.comparison.at_risk_customers` |
| Grafik "Tren Retensi" | `retention.trend.points[].retention_pct` |
| Bar "Kelompok Pelanggan Berisiko" | `retention.risk_groups[]` (`label`, `customers`, `share_pct`) |
| Teks "Rekomendasi" | Turunan `retention.summary.at_risk_customers` |
| Tabel "Pelanggan Berisiko" | `follow-ups?priority_band=high` (`name`, `last_visit_date`, `priority_band` → "Risiko Tinggi/Sedang/Rendah") — P2 |

### 12.6 Menu lain

| Halaman | Endpoint |
|---|---|
| Kelompok Pelanggan | `GET /crm/segments`, `GET /crm/segments/{segment}` — P2 |
| Pelanggan yang Perlu Dihubungi | `GET /crm/follow-ups`, `POST /crm/customers/{key}/interactions` — P2 |
| Aktivitas & Kampanye | `GET/POST /crm/campaigns`, `GET/PATCH /crm/campaigns/{id}`, `GET /crm/campaigns/{id}/targets` — P2 |
| Tanya AI | Endpoint P1/P2 di atas; tidak ada endpoint khusus |

## 13. Perubahan dokumen

| Versi | Tanggal | Perubahan |
|---|---|---|
| `crm-1` | 2026-11-29 | Rancangan awal |
| `crm-1` | 2026-11-30 | Backfill dikonfirmasi: `history_start_date` = `2026-08-16` (`history_days=106`). Keputusan backfill ditutup |
| `crm-2` | 2026-11-30 | Audit 5 endpoint internal AYO (§8.1): `field_ids[]` tidak menyaring, layanan tambahan tanpa harga, `statistics` bukan pendapatan bersih. Nilai transaksi manual terbukti placeholder → keputusan ditutup (§3.6, §11) |
| `crm-3` | 2026-11-30 | Selaras dengan `docs/crm.md`: identitas dua lapis + gabung nama (§3.7, §7.3, §7.4), matriks kesesuaian §15, keputusan identitas ditutup (§11) |
| `crm-4` | 2026-11-30 | Selaras dengan `docs/design/wireframe-crm-desktop.html`: endpoint `GET /crm/retention` (§7.14), `status_label` + label status (§5.2), seri kumulatif `trend.total_customers` & `comparison` tambahan (§7.2), `habit.pattern_note`/`quadrant_label` (§7.4), `avg_play_minutes_per_customer` + `habits.trend` (§7.8), pemetaan wireframe per widget (§12); aturan normalisasi nama tamu ditulis eksplisit (§3.7, §11); alur dashboard identitas + endpoint alias gabung/pisah `merge`/`unmerge`/`duplicate-suggestions` (§16, §9.2); tambah/ubah/hapus pelanggan lokal `POST`/`PATCH`/`DELETE /crm/customers` (§17, tabel `crm_customer_profile`) |
| `crm-5` | 2026-11-30 | Pelanggan jadi milik database dashboard → penulisan pelanggan lewat `/crm` **dibatalkan** (§17, §2, §6). Arsitektur data diperbarui: coaching dikirim ke AYO lewat Open API resmi `create-reservation`/`cancel-reservation` lalu dibaca kembali sebagai `reservation`; tautan lokal untuk identitas; risiko dobel hitung, pembatalan, dan pagar tulis; catatan bahwa ini melampaui "hanya baca" `AGENTS.md` §4.2 (§18). Sumber baca produksi dipindah ke Open API resmi `GET /list-bookings/{venue_code}` (kontak pemesan `booker_phone`/`booker_email`, status `CANCELLED`), sehingga `customer-lists`/`mobile_token` tidak diperlukan (§18.2, §8, §11). Dipastikan: yang dikirim ke AYO adalah **booking biasa** (bukan data coaching); detail paket/sisa sesi tetap di dashboard, CRM tidak menandainya kecuali diputuskan lain (§18.3–§18.4) |
| `crm-6` | 2026-11-30 | **Usulan** menghindari data pelanggan ganda (§19): dashboard = satu-satunya pemilik data pelanggan, AYO = pemilik booking, `ayo-sync` = penghitung yang tidak membuat pelanggan. Kunci cocok: nomor HP → `ayo_user_id` → nama. Tiga kelompok (cocok / hanya dashboard / hanya AYO) dan status "belum tertaut". Diputuskan juga: booking coaching **tidak ditandai**, dihitung sebagai booking biasa (§18.3–§18.4). Ditambah §20: alur tambah pesanan di dashboard, usulan `POST /bookings` dengan `source_ref` anti-dobel, dan pilihan pemanggil AYO; §21: pemilih pelanggan saat booking coaching memakai `GET /customer` (daftar turunan AYO) + DB dashboard, tambah pelanggan hanya bila tidak ditemukan (sesuai wireframe lama), pelanggan lokal tidak dikirim sebagai data pelanggan — hanya nama yang ikut di reservasi; istilah pemilik "order manual" = AYO `reservation` (disetujui). Ditegaskan: AYO tidak menyimpan data pelanggan untuk reservasi manual (hanya nama di booking); akun AYO hanya dari order mandiri |
| `crm-7` | 2026-11-30 | Audit endpoint internal `venue-owner/venue-field` di AVM sandbox (§14.3): auth cukup `mobile_token`, **signature tidak dipakai**; **update dan create lapangan berhasil** (update: body aplikasi, `sport_ids=[12]` JSON, `description` wajib, image id; create: `multipart/form-data` + file gambar valid pada part `images[0]`). Produksi belum diuji |
| `crm-8` | 2026-12-01 | **Implementasi P1 + P2.** P1: meta, summary, customers, profil, bookings, activity, transactions, habits, retention. P2: segmen, follow-ups, interaksi, kampanye, saran gabung, `merge`/`unmerge` tamu. Tabel baru `crm_campaigns`, `crm_campaign_targets`, `crm_interactions`, `crm_customer_alias` (tanpa `crm_customer_profile`, karena §17 dibatalkan). Pelanggan pada tabel CRM memakai `customer_key` teks. Respons merge memakai `customer_item` ringkas + `merged_keys`; dashboard memuat ulang profil. `capabilities.customer_write` selalu `false`. Fitur tulis lokal dijaga `CRM_WRITE_ENABLED` (bawaan `false`) dan alias oleh `CRM_ALIAS_ENABLED` |

## 14. Lampiran: URL internal yang diaudit (30 Nov 2026)

Basis: `https://api-new.ayo.co.id/api/v2`. `{mobile_token}` dibaca dari `AYO_TOKEN_FILE` dan tidak pernah dicetak.

| # | URL (bentuk lengkap) |
|---|---|
| 1 | `/venue_booking/path?url_path=venue/3749/field-list` |
| 2 | `/venue_booking/path?url_path=venue/3749/reservations-calendar&date=YYYY-MM-DD` |
| 2b | sama seperti #2, ditambah `&field_ids[]=10479&…&field_ids[]=10484` |
| 3 | `/venue_booking/path?url_path=venue/3749/get-additional-service-products&start_from=0&limit=10` |
| 4 | `/venue_booking/path?url_path=home/3749/statistics&new_statistic=true&type=income&limit=13` |
| 5 | `/venue-owner/reservation-payment/detail/{reservation_time_id}?venue_id=3749` |

### 14.1 `field-list` — 21 kunci per lapangan

`id`, `venue_id`, `name`, `status`, `date_published`, `last_need_update_scheduled_at`, `base_price`, `strike_price`, `duration_per_session`, `description`, `is_active`, `is_permanent_active`, `is_permanent_active_by`, `is_manual_duration`, `venue_sport_id`, `ordering`, `special_notes`, `has_matchcam`, `sports[]`, `images[]`, `desc_points[]`.

Contoh (Lapangan A): `base_price=250000`, `strike_price=300000`, `duration_per_session=60`, `sports[0]={id:12, name:"Padel"}`, `desc_points[0]={title:"Jenis lapangan", content:"indoor"}`. **Tidak ada** kunci jam buka/tutup, sehingga jam operasional venue tidak dapat diambil dari endpoint ini.

Catatan pemetaan (1 Des 2026): layanan mengambil olahraga dari `sports[]` (`id` → `sport_ids`, `name` → `sport`) dan jenis lapangan/alas dari `desc_points` (judul `"Jenis lapangan"` → `field_type`, `"Jenis Alas"` → `field_mat_type`), karena tidak ada kunci top-level `sport_ids`/`field_type`/`field_mat_type`. Tanpa pemetaan ini, update dari dashboard berpotensi mengosongkan nilai tersebut.

### 14.2 Sumber pelanggan (M6, `gateway.ayo.co.id`)

Host, versi API, dan autentikasi berbeda dari kalender (SPECS §3.6):

```
GET https://gateway.ayo.co.id/api/v1/venue-owner/venue/{venue_id}/customer-lists
    ?token={mobile_token}
    &user_id={owner_user_id}
    &venue_id={venue_id}
    &start_from={offset}
    &limit={page_size}
    &with_trashed=true
    &sort_by=latest_desc
    &signature={SIGNATURE}
```

- `user_id` = ID akun pemilik (URL pemilik, 30 Nov 2026: `1506075`); `venue_id = 3749`.
- `signature` = HMAC-SHA512 (hex) atas query string ter-urlencode tanpa `signature`; dihitung ulang per halaman (SPECS §3.6).
- Respons memuat `total` (seluruh pelanggan) dan `data[]`. `with_trashed=true` menyertakan akun terhapus.
- **Keterangan AYO (30 Nov 2026):** `customer-lists` bukan API publik (hanya aplikasi AVM internal). Namun **Open API resmi** `list-bookings` mengembalikan `booker_name`/`booker_phone`/`booker_email`, jadi produksi memakai jalur itu (§18.2) dan `customer-lists` tidak diperlukan.
- **Uji sandbox (1 Des 2026):** host `beta-3.ayodev.xyz`, venue `1330`, `user_id=321105` merespons. Token AVM sandbox valid (`field-list` 200, 9 lapangan), tetapi `signature` dengan `AYO_PRIVATE_KEY` — tiga variasi awal (key terurut, urutan parameter contoh, hanya parameter autentikasi) **dan empat subset** (`start_from+limit`, `token+start_from+limit`, `token+user_id+venue_id+start_from+limit`, tanpa `token`) — semuanya ditolak `401` non-JSON. `start_from` dan `limit` sudah ikut ditandatangani dan dihitung ulang per halaman. Pemilik mengonfirmasi kunci = private key Open API sandbox. Kandidat tersisa: token/`user_id` tidak cocok, header tambahan, atau formula signature internal yang belum didokumentasikan. **Uji berhenti; jangan menebak lagi.** Sinkronisasi pelanggan tetap mati.
- **Cakupan data (pemilik, 1 Des 2026):** `customer-lists` hanya memuat user yang mendaftar di aplikasi AYO (`order`); reservasi manual tidak ikut. CRM tetap memakai `bookings` lokal sebagai sumber aktivitas, sehingga endpoint ini bersifat pelengkap.

### 14.3 `venue-owner/venue-field` — kelola lapangan (internal AVM, diuji sandbox)

Status (30 Nov 2026): **teruji di AVM sandbox** lewat API-nya (`beta-1.ayodev.xyz`; UI AVM sandbox ada di `avm-sandbox.ayodev.xyz`). **Update dan create lapangan berhasil**. Ini endpoint **internal non-publik**, bukan Open API.

- Host **API AVM**: sandbox `beta-1.ayodev.xyz`; produksi AYO memakai host internal lain (belum diuji). Auth: cukup **`mobile_token`** (token sesi AVM). **`signature` tidak dipakai** — dikirim kosong.
- **Detail lapangan (baca):** `GET /api/v2/venue_booking/path?url_path=venue/{venue_id}/field/{field_id}&mobile_token=...` mengembalikan satu objek lapangan, termasuk `specific_prices`, `certification`, dan `venue`. Ini satu-satunya sumber `specific_prices`; `field-list` tidak memuatnya. Disetujui pemilik 4 Desember 2026, read-only.
- Pembeda error: token palsu/kosong → `403 "Invalid Credential"`; token valid tanpa hak → `201 "Anda Tidak Memiliki Hak Akses..."`; token + akses → lolos.
- `venue_id` **numerik per environment** (sandbox `1330`, produksi `3749`), **bukan** `venue_code`.
- Request: `POST https://{host}/api/v2/venue-owner/venue-field?signature=` dengan `Content-Type: application/x-www-form-urlencoded` (update) atau `multipart/form-data` (aplikasi AVM memakai multipart; wajib untuk create karena ada file gambar).
- Body **update** (urutan mengikuti aplikasi): `signature=""`, `field_id`, `venue_id`, `name`, `description`, `sport_ids=[12]` (string JSON), `field_type`, `field_mat_type`, `duration_per_session`, `base_price`, `strike_price`, `specific_prices=[]`, `is_active`, `is_duplicate`, `is_web`, `holiday_prices[0][field_id]`, `holiday_prices[0][venue_id]`, `holiday_prices[0][is_deleted_all]`, `ordered_network_images[0][order]`, `ordered_network_images[0][id]`, `mobile_token`, `special_notes`.
- Jebakan: `sport_ids` harus `[12]` (bukan `sport_ids[]=12`); `description` wajib; tanpa `ordered_network_images[id]` → `"Wajib Upload Gambar"`; body salah → `"Terjadi kesalahan dengan sistem"`.
- **Create** (tanpa `field_id`): kirim `multipart/form-data` dengan file gambar valid sebagai part **`images[0]`** (mis. PNG 16×16). Tanpa file → `"Wajib Upload Gambar"`; file tidak bisa didekode → `"Failed to decode data from file ..."`. Terbukti membuat lapangan baru (`field_id` baru + gambar baru).
- **Multi-gambar:** `field-list`/detail mengembalikan `images[]` (dengan `priority`). Layanan menyimpan `images` dan `image_ids` (berurutan menurut `priority`), lalu mengirim **semua** gambar sebagai `ordered_network_images[n][order]`/`[id]` agar update tidak menghapus foto. Create mengirim file `images[0]`, `images[1]`, ... (maks. 10). Upload gambar baru saat update lewat multipart **belum diuji** ke AVM asli per 4 Des 2026.
- **Encoding harga (teruji sandbox, 5 Des 2026):** `specific_prices` **harus** berupa satu string JSON (kunci berindeks gagal). `holiday_prices` **harus** kunci berindeks (`holiday_prices[0][holiday_price_data][0][title]`; JSON string gagal). Hari tutup `time_slots[]` tanpa `hours`. Detail AVM mengembalikan `specific_prices[].day_slot` (string JSON) + `field_specific_price_history_id`/`is_priority`/`is_half_duration`; layanan menormalkannya ke `special_price_slots[]`/`days[]`. Lapangan seed `1664–1669` menolak update; hanya lapangan baru yang bisa.
- **Harga spesial (contoh request AVM, 5 Des 2026):** `specific_prices[]` berisi satu objek per **satu harga** (`title`, `price`, `strike_price`, `duration_per_session`, `type: "day"`). `days[]` selalu 7 hari dengan `session_type: "unavailable"` dan `time_slots: []`; ketersediaan ada di `special_price_slots[]` (7 hari, `is_open`, `hours[].start/end`, satu hari boleh beberapa rentang). Jika harga berbeda antar hari, buat beberapa objek dengan `title` sama.
- **Harga libur (contoh request AVM, 5 Des 2026):** `holiday_prices[]` memuat `field_id`, `venue_id`, `is_deleted_all`, dan `holiday_price_data[]`. Tiap `holiday_price_data` memuat **satu harga** (`title`, `duration`, `price` string mis. `"300.000"`, `strike_price` string, `holiday_price_history_id`, `times[]` berisi `duration`/`price`/`strike_price`/`start_time`/`end_time`, dan `time_slots[]` berisi `day`/`is_open`/`hours[]` `start`/`end`). Satu hari boleh punya beberapa rentang `hours[]`. Jika harga berbeda antar hari, buat beberapa entri `holiday_price_data` dengan `title` sama. `check-unique-name` bukan syarat simpan. Layanan meratakan struktur ini menjadi kunci form berindeks (`holiday_prices[0][holiday_price_data][0][title]`, dst.). `specific_prices` tetap dikirim sebagai satu string JSON.
- **Jadwal operasional venue (permintaan pemilik, 5 Des 2026):** baca `GET /api/v2/venue_booking/path?url_path=venue/{venue_id}/operation-times&mobile_token=...` → objek `{regular: [...], specific: []}`. Tulis `POST /api/v2/venue_booking/path_post?url_path=venue/{venue_id}/operation-times&signature=` (urlencoded) dengan `deleted_ids[]`, `operation_times[i][day]`, `[is_open]`, `[hours][j][id]`, `[open]`, `[close]`, `type` (`regular`/`specific`), `mobile_token`. Ini venue-level; mengubah jadwal memengaruhi ketersediaan semua lapangan. Layanan memakai gerbang terpisah `AVM_SCHEDULE_WRITE_ENABLED=false`. Jadwal di-cache lokal (`operation_times`): `GET /operation-times` baca cache (panggilan pertama mengisi), `POST /operation-times/sync`/`?refresh=true` paksa segar, `POST /operation-times` menyegarkan cache setelah tulis.
- **Hapus lapangan (dikonfirmasi pemilik, 4 Des 2026):** memakai endpoint yang sama (`venue-owner/venue-field`) dengan tambahan `delete_field=true` dan payload lengkap (`field_id`, `venue_id`, `name`, `description`, `sport_ids`, `field_type`, `field_mat_type`, `duration_per_session`, `base_price`, `specific_prices`, `is_active`, `holiday_prices[...]`, `ordered_network_images[...]`, `mobile_token`). Bila masih ada jadwal aktif, AVM membalas `error:true`, `status_code:403`, pesan `"Tidak dapat menghapus lapangan karena masih memiliki jadwal aktif pada ... (reservation)"`. Layanan memetakannya ke `409 field_has_active_schedule`. Setelah sukses, baris lokal ditandai `deleted_at` (tidak dihapus fisik).
- **Sinkronisasi lokal (1 Des 2026, teruji mock):** `POST /fields/sync` (butuh `X-API-Key`) memanggil `field-list` AVM lalu meng-upsert tabel `fields` lokal (nama, harga dasar/coret, `specific_prices`, `special_notes`, status, gambar, dll). Tabel `fields` ditambah kolom manajemen lewat migrasi idempoten (`ALTER TABLE ADD COLUMN`). `GET /fields?detail=true` menampilkan kolom tersebut; tanpa `detail` bentuk lamanya dipertahankan.
- **Rekonsiliasi hapus (4 Des 2026):** bila lapangan dihapus langsung dari AVM, `POST /fields/sync` menandai baris lokal yang tidak ada lagi di `field-list` dengan `deleted_at` dan `is_active=0` (respons memuat `deleted`). Daftar kosong tidak menandai apa pun agar respons rusak tidak menghapus semua lapangan. Sync berikutnya membersihkan tanda bila lapangan masih ada di AVM.
- **Uji integrasi AYO sandbox (1 Des 2026, venue 1330):** lewat endpoint layanan — `POST /fields/sync` → 8 lapangan; `PATCH /fields/1686` **no-op** → `200 {"action":"updated","message":"Berhasil menyimpan Data"}` dan nilai lapangan tidak berubah; `POST /fields` create → `200 {"action":"created"}` dengan `field_id` baru `1688` tertebak benar dari selisih `field-list`. Token tidak muncul di log/respons (diperiksa). Lapangan uji `1688` ditinggal di sandbox (belum dihapus).
- **Endpoint kelola lapangan di layanan ini (1 Des 2026, teruji mock + AYO sandbox):**
  - `POST /fields` — tambah lapangan. Body `multipart/form-data` (file `image`/`images[0]`, `images[1]`, ... atau `image_id`/`image_ids` gambar yang sudah ada) atau JSON (`image_id`/`image_ids`). Butuh `AVM_WRITE_ENABLED=true`.
  - `PATCH /fields/{field_id}` — ubah lapangan (JSON/form; gambar opsional). Field yang tidak dikirim memakai nilai baris lokal.
  - `GET /fields/{field_id}` — detail segar dari AVM (termasuk `specific_prices` dan `images`), disimpan lokal lalu dikembalikan. Read-only ke AYO.
  - Gate tulis: `403 write_disabled` bila `AVM_WRITE_ENABLED=false`.
  - Setelah create/update sukses, baris lokal disegarkan dari `field-list`; bila penyegaran gagal, tulis tetap sukses dan respons memuat `synced:false`.
  - Kode error: `ayo_auth_failed` (502), `ayo_no_access` (403), `ayo_rejected` (422, pesan AYO), `ayo_unavailable` (502), `image_required` (422), `not_found` (404).
- Risiko: token sesi bisa kedaluwarsa; bila dipakai produksi, kredensial sebaiknya hanya di `ayo-sync` (dashboard memanggil `/crm`/API kita), dan perlu persetujuan + pembaruan `AGENTS.md`/`SPECS.md`. Jangan pernah me-log token/signature.

## 15. Kesesuaian dengan `docs/crm.md`

Dokumen acuan: `docs/crm.md` (Rancangan Fitur CRM Pelanggan — Fit City). Dashboard memanggil endpoint di sini. Status: **Bisa** / **Sebagian** / **Belum**. Pemetaan per widget wireframe ada di §12.

| Kebutuhan `docs/crm.md` | Endpoint | Status |
|---|---|---|
| A. Ringkasan: total/baru/aktif/kembali/mulai jarang/kunjungan/jam/rata-rata durasi/transaksi | `GET /crm/summary` | Bisa — transaksi sebagian (§3.6) |
| B. Daftar: cari, filter, urut, buka profil | `GET /crm/customers` | Bisa — cari nomor setelah ada isian manual/akses AYO |
| C. Profil: info, aktivitas, riwayat booking, transaksi, coaching, catatan | `GET /crm/customers/{key}` + `/bookings` `/activity` `/transactions` `/interactions` | Sebagian — coaching Belum; WhatsApp bisa diisi manual (§17); catatan fase P2 |
| D. Analisis kebiasaan: frekuensi, durasi, total jam, jarak kunjungan, perubahan, kuadran | `GET /crm/habits` | Bisa |
| D2. Tren perubahan kebiasaan (frekuensi & durasi per bulan) | `GET /crm/habits` (`trend`) | Bisa |
| Halaman Retensi (wireframe p5): tingkat retensi, pelanggan berisiko, tren retensi, kelompok risiko | `GET /crm/retention` (+ `GET /crm/follow-ups`) | Bisa — tabel daftar pelanggan P2 |
| E. Kelompok pelanggan (8 kelompok) | `GET /crm/segments` | Sebagian — `coaching` Belum |
| F. Perlu dihubungi (6 kondisi) | `GET /crm/follow-ups` | Bisa — tombol WhatsApp Belum |
| G. Aktivitas & kampanye: target, catat hasil, jadwal tindak lanjut | `GET/POST /crm/campaigns`, `/interactions` | Bisa — kirim WA manual, sesuai §G dokumen |
| Tanya AI (§4) | endpoint P1/P2 | Sebagian — terbatas pada data yang ada |
| Indikator (§6): repeat, retention, reactivation, rata-rata kunjungan/durasi/jam | `GET /crm/summary` | Bisa |
| §7.1 pemesan bukan selalu pemain | — | Belum — dilaporkan sebagai "aktivitas pemesanan" (§3.1) |
| §7.2 satu booking bukan satu kunjungan pemain | — | Belum — sama seperti di atas |
| §7.3 durasi terjadwal vs aktual | `play_minutes`, `court_minutes` | Bisa — hanya terjadwal (§3.2) |
| §7.4 booking batal tidak dihitung | `cancelled_slots` | Bisa — dengan catatan nilai status batal belum teramati (OD-4) |
| §7.5 identitas pelanggan konsisten | §3.7 | Bisa (best-effort) — akun + gabung nama + alias |

**Celah yang tidak bisa ditutup dari data yang ada** (dan karena itu tidak dipalsukan):

1. **Kanal kontak dari AYO (WhatsApp/email)** — tersedia lewat Open API resmi `list-bookings` (`booker_phone`/`booker_email`, §18.2); nilai kosong dapat dilengkapi dari data pelanggan dashboard.
2. **Data coaching** — paket/sesi/sisa sesi hanya ada di database dashboard, tidak di AYO. `ayo-sync` menghitung booking coaching sebagai booking biasa; segmen `coaching` tidak disediakan (§18).
3. **Nilai transaksi manual** — `total_price` placeholder pada reservasi manual (§3.6). Ditampilkan dengan `revenue.coverage`.
4. **Identitas pemain** — hanya pemesan yang tercatat, bukan pemain (§3.1). Dashboard menampilkan "aktivitas pemesanan", bukan jumlah pemain.

---

## 16. Alur dashboard: identitas, gabung, dan pisah

Bagian ini mengunci arah kerja antara dashboard dan layanan, khusus untuk identitas pelanggan (§3.7). Dipakai tim dashboard agar memakai alur yang sama.

### 16.1 Arah data

```
AYO ──► layanan ini ──► API ──► dashboard
        (database)      GET     menampilkan data
                        POST    mengirim perintah (gabung/pisah/tindak lanjut)
```

Aturan:

- Dashboard **tidak menyimpan** data pelanggan sendiri. Semua data tinggal di layanan ini.
- Dashboard hanya (a) menampilkan jawaban `GET`, dan (b) mengirim perintah `POST`/`PATCH` saat pengelola menekan tombol.
- Semua panggilan memakai `X-API-Key` (§4.1). Tidak ada akses database langsung dari dashboard.

### 16.2 Alur di layar (Daftar → Profil → Gabung)

1. **Tab Data Pelanggan** — dashboard memanggil `GET /crm/customers`. Kontak tamu ditandai "belum terverifikasi" (`identity="guest"`, `identity_verified=false`); kontak berakun tidak.
2. **Kotak saran** — dashboard memanggil `GET /crm/customers/duplicate-suggestions` lalu menampilkan pasangan nama mirip:
   ```
   Mungkin orang yang sama:
     Budi Santoso  ↔  Budi S.
     [Gabungkan]  [Bukan orang yang sama]
   ```
3. **Buka profil** — tombol "Lihat" → `GET /crm/customers/{key}` + `/bookings` `/activity` `/transactions`.
4. **Gabungkan** — tekan "Gabungkan" → `POST /crm/customers/{canonical_key}/merge`. Setelah sukses, dashboard memuat ulang daftar; kunjungan ikut berpindah ke kontak tujuan.
5. **Batalkan** — di profil kontak gabungan, tombol "Pisahkan" → `POST /crm/customers/{canonical_key}/unmerge`.

### 16.3 Aturan tampilan (wajib)

- Setiap kontak tamu **wajib** memakai lencana "belum terverifikasi"; jangan disembunyikan.
- Angka "jumlah pelanggan" pada kartu ringkasan harus dapat dipisah: jumlah akun vs jumlah tamu belum terverifikasi (mis. "12 akun + 37 tamu").
- Saran gabung **tidak boleh otomatis**; pengelola yang memutuskan.
- Setelah gabung, nama yang dipakai adalah `canonical_name` kecuali pengelola memilih nama lain.

### 16.4 Perilaku gabung/pisah (non-destruktif)

- **Gabung** tidak mengubah baris `bookings`. Layanan mencatat pemetaan alias, mis. `g:budi-s` → `g:budi-santoso`. Semua kunjungan alias ikut terhitung ke kontak tujuan saat dihitung ulang.
- **Pisah (unmerge)** menghapus pemetaan alias. Nama kembali berdiri sendiri dan riwayatnya tetap utuh.
- Gabung **hanya berlaku untuk tamu/manual**. Kontak berakun (`c:<id>`) tidak pernah digabung lewat nama.
- **Batas:** dua orang dengan nama **persis sama** tidak dapat dipisah berdasarkan nama saja (tidak ada penanda lain). Pemisahan seperti ini memerlukan penunjukan kunjungan satu per satu dan **belum didukung**; dicatat sebagai kebutuhan, bukan dikerjakan diam-diam.

### 16.5 Endpoint gabung/pisah (fase P2)

`GET /crm/customers/duplicate-suggestions?limit=&offset=&min_score=`

```json
{
  "total": 2, "count": 1, "limit": 50, "offset": 0,
  "suggestions": [
    {
      "canonical_key": "g:budi-santoso", "canonical_name": "Budi Santoso",
      "candidate_key": "g:budi-s", "candidate_name": "Budi S.",
      "score": 0.86,
      "reason": "name_similar",
      "evidence": {"canonical_visits": 5, "candidate_visits": 3}
    }
  ]
}
```

- `score` 0–1; `reason`: `name_similar` (awalan sama), `initials` (mis. "B S"), `typo` (huruf berdekatan). Hanya usul, tidak otomatis.
- `min_score` default `0.7`.

`POST /crm/customers/{customer_key}/merge`

```json
{ "source_keys": ["g:budi-s"], "name": "Budi Santoso" }
```

- `customer_key` = kontak tujuan (harus `identity="guest"`); `source_keys` minimal 1 dan semuanya tamu.
- `name` opsional; bila diisi menjadi nama tampil kontak hasil gabung.
- Respons `200`: bentuk `customer` (§7.4) + `merged_keys`.

`POST /crm/customers/{customer_key}/unmerge`

```json
{ "source_keys": ["g:budi-s"] }
```

- Melepas alias. Respons `200`: `{"customer_key": "g:budi-santoso", "unmerged_keys": ["g:budi-s"]}`.
- 404 `not_found` bila kontak/alias tidak ada; 403 `feature_disabled` bila `CRM_WRITE_ENABLED=false`.

### 16.6 Sumber saran & penyimpanan

- Saran dihitung saat request dari nama tamu di `bookings` (tidak disimpan).
- Pemetaan alias disimpan di tabel `crm_customer_alias` (§9.2).
- Konfigurasi: `CRM_ALIAS_ENABLED` (default `true`), `CRM_ALIAS_MIN_SCORE` (default `0.7`).

---

## 17. Kelola data pelanggan (tambah, ubah, hapus)

> **Status: DIBATALKAN seluruhnya (30 November 2026).** Pelanggan adalah milik database dashboard; layanan ini **tidak** menambah, mengubah, atau menghapus pelanggan. Isi di bawah disimpan hanya sebagai catatan keputusan. Lihat §18.

Ditambahkan atas permintaan pemilik (30 November 2026): dashboard harus bisa menambah dan mengubah data pelanggan.

### 17.1 Prinsip: data lokal, bukan tulis ke AYO

- Layanan ini **tetap hanya membaca** dari AYO (AGENTS §4.2). Tambah/ubah pelanggan **tidak dikirim ke AYO**.
- Data tambahan disimpan di server ini (`crm_customer_profile`) dan menimpa **tampilan** bila AYO tidak punya nilai.
- Riwayat booking, harga, dan status tetap 100% dari AYO dan **tidak bisa diubah** dari dashboard.
- Bila AYO kelak menyediakan kontak resmi, nilai AYO dipakai lebih dulu untuk field itu; isian manual tetap tersimpan.

### 17.2 Field yang boleh diubah

| Field | Boleh diubah? | Sumber |
|---|---|---|
| Nama tampil (`name`) | ya | manual |
| Nomor WhatsApp (`phone`) | ya | manual |
| Email (`email`) | ya | manual |
| Catatan (`note`) | ya | manual |
| Label/tag (`tags`) | ya | manual |
| Kunjungan, jam, transaksi | **tidak** | AYO |
| Riwayat booking | **tidak** | AYO |

Urutan prioritas tampilan: **isian manual → data AYO → kosong**.

### 17.3 `POST /crm/customers`

```json
{
  "name": "Budi Santoso",
  "phone": "081234567890",
  "email": "budi@contoh.id",
  "note": "Langganan Sabtu pagi",
  "tags": ["rutin"]
}
```

Aturan:

- `name` wajib (1–120 karakter); `phone`, `email`, `note`, `tags` opsional.
- `phone` dinormalisasi: buang non-digit, `0...` → `62...`, `8...` → `628...`; kurang dari 10 digit → `422 invalid_phone`.
- Kunci otomatis `g:<nama-ternormalisasi>` (tamu). Bila kunci sudah ada → `409 conflict` (gunakan `PATCH`).
- Untuk pelanggan berakun, sertakan `customer_id`; kunci menjadi `c:<id>`.
- Pelanggan manual yang belum punya booking tetap muncul di daftar dengan `visits=0`.
- Respons `201`:

```json
{
  "customer_key": "g:budi-santoso",
  "customer_id": 0,
  "identity": "guest",
  "identity_verified": false,
  "name": "Budi Santoso",
  "phone": "081234567890",
  "wa_link": "https://wa.me/6281234567890",
  "email": "budi@contoh.id",
  "note": "Langganan Sabtu pagi",
  "tags": ["rutin"],
  "source": "manual",
  "created_at": "2026-11-30T10:00:00Z",
  "updated_at": "2026-11-30T10:00:00Z"
}
```

### 17.4 `PATCH /crm/customers/{customer_key}`

```json
{ "phone": "081298765432", "note": "Pindah jadwal ke Minggu" }
```

Aturan:

- Hanya field §17.2 yang diterima; field lain → `422 unknown_field`.
- `name` mengubah **nama tampil**, bukan kunci. Untuk mengubah pengelompokan, pakai `merge` (§16).
- Nilai `null` menghapus isian manual (kembali ke nilai AYO bila ada).
- Respons `200` berbentuk sama dengan §17.3. `404 not_found` bila kunci tidak ada.

### 17.5 `DELETE /crm/customers/{customer_key}`

Hapus **lunak** (soft delete):

- Menyembunyikan pelanggan dari daftar; **tidak menghapus** baris `bookings` (AGENTS §4.3).
- Muncul lagi bila dibuat ulang, atau dengan `include_deleted=true`.
- Respons `200`: `{"customer_key": "g:budi-santoso", "deleted": true}`.

### 17.6 Dampak

- Nomor HP/email yang diisi manual langsung membuat `wa_link` aktif (bila `AYO_EXPOSE_CUSTOMER_CONTACT=true`).
- Catatan dan tag tidak dikirim ke AYO dan tidak memengaruhi angka.
- Setiap perubahan memperbarui `updated_at`; tidak ada riwayat versi pada v1.

### 17.7 Keamanan & privasi

- Nomor HP/email adalah data pribadi: tidak masuk log (AGENTS §4.3).
- Hanya tampil bila `AYO_EXPOSE_CUSTOMER_CONTACT=true`.
- Semua endpoint tulis memerlukan `X-API-Key` dan `CRM_WRITE_ENABLED=true`; selain itu `403 feature_disabled`.

---

## 18. Arsitektur data: pelanggan, coaching, dan tulis ke AYO

Keputusan pemilik 30 November 2026:

- Data pelanggan adalah milik **database dashboard**, bukan milik layanan ini. Layanan ini **tidak** menambah/mengubah/menghapus pelanggan (§17).
- Fitur **coaching** dashboard harus dapat **dikirim ke server AYO** sebagai penanda lapangan sedang dibooking. Endpoint booking AYO sudah didukung; sandbox dipakai untuk uji sebelum produksi.
- Pelanggan coaching tetap tercatat di AYO sebagai **reservasi manual** (`booking_source=reservation`, `user_id=0`, hanya nama).

### 18.1 Pembagian peran

| Data | Pemilik (sumber kebenaran) | Peran di CRM |
|---|---|---|
| Pelanggan (nama, HP, email) | database dashboard | dibaca/dicocokkan; **tidak** ditulis lewat `/crm` |
| Booking lapangan reguler | AYO | dibaca `ayo-sync`, dihitung |
| Booking coaching | dashboard (detail) + AYO (slot) | dikirim ke AYO sebagai **booking biasa**; detail (paket/sisa sesi) tetap di dashboard |
| Perhitungan CRM (kunjungan, segmen, retensi) | `ayo-sync` | disajikan lewat `/crm/*` |

### 18.2 Sumber baca produksi: Open API resmi

Mulai produksi, data booking **dibaca dari Open API resmi** (`docs/AYO_API_DOC.md`), bukan dari endpoint internal `reservations-calendar`:

- `GET {base}/list-bookings/{venue_code}` — daftar booking, dengan body `token` + `signature`.
- Kredensial yang sama dipakai untuk baca dan tulis: **Venue Code + API Token + Venue Secret Key**. Tidak ada lagi `mobile_token` internal untuk kalender.
- Respons memuat `order_detail_id`, `booking_id`, `field_id`, `field_name`, `date`, `start_time`, `end_time`, `total_price`, `status`, `booker_name`, `booker_phone`, `booker_email`, `booking_source`, `created_at`, `note`.

Perbandingan dengan internal:

| Hal | Internal (`reservations-calendar`) | Open API resmi |
|---|---|---|
| Kontak pemesan | tidak ada | `booker_phone`/`booker_email` (bisa kosong/`-`) |
| Status batal | tidak diketahui | `CANCELLED` |
| Status lain | `MANUAL`/`FINISHED` | `SUCCESS`/`FINISHED`/`PENDING`/`CANCELLED` |
| ID untuk pembatalan | tidak ada | `order_detail_id` |
| Kredensial | `mobile_token` sesi | Venue Code + token + secret key |

Konsekuensi: `customer-lists` dan `mobile_token` **tidak diperlukan** untuk produksi. Endpoint internal tetap dipakai hanya sebagai pembanding selama masa transisi.

### 18.3 Alur coaching: booking biasa yang dikirim ke AYO

Keputusan pemilik (30 November 2026): yang dikirim ke AYO **bukan data coaching**, melainkan **booking biasa** untuk slot lapangan.

```
Dashboard (detail coaching) ──kirim booking──► ayo-sync ──POST /create-reservation──► AYO
                                                                      │
                                                                      ▼
                                                       slot lapangan tampak terisi
                                                                      │
                        ayo-sync ──GET /list-bookings─────────────────┘
                                                                      │
                                                                      ▼
                                                                   /crm/*
```

- Yang dikirim hanya tanggal, jam, lapangan, nama, dan harga — sama seperti reservasi manual biasa.
- **Tidak** ada paket, sisa sesi, atau catatan coaching yang dikirim ke AYO. Semua itu tetap di database dashboard.
- Tujuan pengiriman: supaya slot lapangan **terlihat terisi di AYO**, sehingga pelanggan yang memesan sendiri lewat aplikasi AYO tahu lapangan sudah dibooking.
- Endpoint: `POST /create-reservation`; pembatalan `POST /cancel-reservation` dengan `order_detail_id`.
- Klien sudah ada dan **tervalidasi di sandbox** dengan data dummy (`app/ayo_openapi.py`); belum disambungkan ke layanan.
- Di CRM, booking ini terbaca sebagai `reservation` biasa (tamu, `user_id=0`) dan **dihitung seperti kunjungan lain** — bukan kategori khusus.
- **Catatan:** Open API hanya dapat membuat `reservation`, **bukan** `order`. Tidak ada endpoint untuk membuat `order`.

### 18.4 Apakah CRM perlu menandai booking coaching? (opsional)

Karena detail coaching tinggal di dashboard, `ayo-sync` **tidak perlu tahu** mana booking coaching dan mana booking biasa. Cukup dihitung sebagai kunjungan.

Penandaan hanya perlu bila nanti kamu ingin CRM memisahkan coaching (mis. segmen "Pelanggan Coaching" atau hitungan `coaching_minutes`). Untuk itu `ayo-sync` dapat menyimpan tautan lokal: catatan dashboard ↔ `order_detail_id` AYO saat booking dikirim. Tanpa tautan, booking coaching tetap terhitung, hanya tidak bisa dibedakan.

**Diputuskan (30 November 2026): tidak perlu ditandai.** Booking coaching dihitung sebagai booking biasa; CRM tidak membedakannya.

### 18.5 Risiko & pagar

- **Satu sumber hitungan.** CRM menghitung dari booking AYO saja. Detail coaching di dashboard **tidak** ikut dihitung, jadi tidak ada dobel hitung.
- **Batal ikut terkirim.** Membatalkan coaching di dashboard harus mengirim `cancel-reservation`, agar slot di AYO ikut terbuka dan CRM berhenti menghitungnya.
- **Pagar tulis.** `AYO_WRITE_ENABLED=false` (bawaan) menolak semua tulis; mode `production` butuh `--confirm-production`. Uji sandbox lebih dulu.
- **Bentrok slot.** Sebelum `create-reservation`, pastikan slot belum dibooking agar tidak menimpa jadwal.
- **Coaching tidak terlihat sebagai coaching di CRM.** Tanpa penanda (§18.4), booking coaching tampil seperti reservasi biasa.

### 18.6 Catatan tata kelola (butuh persetujuan eksplisit)

`AGENTS.md` §4.2 saat ini menyatakan layanan **hanya membaca** dari AYO. Mengirim coaching adalah **tulis** dan melampaui aturan itu. Rencana ini memakai **Open API resmi AYO** (bukan endpoint internal, bukan hasil sadapan), tetapi tetap perlu:

1. persetujuan pemilik eksplisit untuk mengubah lingkup "hanya baca";
2. pembaruan `AGENTS.md`, `PRD.md`, dan `SPECS.md` sebelum kode tulis dipakai di produksi.

### 18.7 Keputusan yang dibutuhkan

1. Siapa yang memanggil AYO: `ayo-sync` (kunci rahasia hanya di server ini, **disarankan**) atau dashboard langsung?
2. Apakah database dashboard menyimpan `ayo_user_id` per pelanggan (untuk pencocokan akurat)?
3. ~~Apakah CRM perlu menandai booking coaching?~~ **Diputuskan: tidak** — dihitung sebagai booking biasa (30 November 2026).
4. Status mana yang dihitung sebagai kunjungan: `FINISHED` saja, `SUCCESS` + `FINISHED`, atau termasuk `PENDING`? `CANCELLED` pasti **tidak** dihitung.

---

## 19. Satu daftar pelanggan (usulan, menghindari data ganda)

### 19.1 Masalah yang dikhawatirkan

Sekarang ada dua tempat yang sama-sama berisi "pelanggan":

1. **Database dashboard** — pelanggan sungguhan, bisa ditambah/diubah, termasuk pelanggan coaching.
2. **Data AYO** — nama/akun yang menempel di setiap booking. **Catatan:** AYO hanya menyimpan akun untuk orang yang **order mandiri**; reservasi manual tidak punya data pelanggan, hanya nama di baris booking.

Kalau kedua-duanya dianggap daftar resmi, orang yang sama bisa muncul dua kali: sekali dari AYO, sekali dari dashboard. Angka CRM lalu membengkak dan sulit dipercaya.

### 19.2 Prinsip: satu pemilik, satu pekerjaan

- **Dashboard = tempat menambah/mengubah pelanggan.** Hanya di sana pelanggan baru disimpan.
- **AYO = sumber "siapa yang pernah booking".** Bukan pemilik data pelanggan.
- **`ayo-sync` = penyedia daftar turunan + penghitung.** Ia menampilkan pelanggan turunan dari booking AYO lewat `GET /customer`, tetapi **tidak pernah membuat pelanggan sendiri.**

Kalimat kuncinya: **AYO memberi "aktivitas", dashboard memberi "identitas".**

Catatan: aturan dua lapis di §3.7 (akun vs nama) tetap dipakai sebagai **cara mencocokkan** booking AYO, bukan sebagai daftar pelanggan yang berdiri sendiri.

### 19.3 Kunci pencocokan

Urutan dari paling kuat:

| Urutan | Kunci | Ketersediaan |
|---|---|---|
| 1 | **Nomor HP** (dinormalkan `08...`/`62...`) | dashboard punya; Open API `booker_phone` |
| 2 | **`ayo_user_id`** | hanya dari kalender internal (Open API tidak memberi) |
| 3 | **Nama ternormalisasi** | selalu ada; paling lemah |

Nomor HP paling kuat karena dua orang jarang punya nomor sama, sedangkan nama bisa kembar.

### 19.4 Tiga kelompok yang wajar muncul

Jangan harap semuanya cocok sempurna. Akan selalu ada tiga:

| Kelompok | Arti | Tindakan |
|---|---|---|
| **Cocok** | ada di dashboard **dan** punya booking AYO | tampil sekali, angka digabung |
| **Hanya dashboard** | pelanggan terdaftar, belum/tidak pernah booking | tampil dengan 0 kunjungan |
| **Hanya AYO** | booking AYO tanpa pelanggan dashboard | tampil sebagai **"belum tertaut"**, bukan pelanggan baru |

Yang penting: ketiganya **terlihat**, bukan disembunyikan atau digabung diam-diam.

### 19.5 Dua cara menyambung

- **A. Cermin (disarankan).** Dashboard mengirim daftar pelanggannya ke `ayo-sync`; `ayo-sync` menyimpan **salinan baca-saja**, lalu menggabungkannya dengan booking AYO. `/crm/customers` tetap berupa daftar seperti di kontrak. Satu pemilik, satu salinan.
- **B. Hitung saat diminta.** `ayo-sync` tidak menyimpan pelanggan sama sekali; dashboard mengirim kunci pelanggannya dan menerima angka aktivitas. Paling bersih, tetapi bentuk `/crm/*` berubah dan dashboard harus menyusun daftarnya sendiri.

### 19.6 Aturan anti-kekeliruan

1. **Jangan pernah** membuat pelanggan otomatis dari booking AYO.
2. Booking AYO yang cocok dengan pelanggan dashboard → tampil satu kali.
3. Booking AYO yang tidak cocok → masuk **"Belum tertaut"**; pengelola memilih **tautkan** atau **buat di dashboard** (bukan di `ayo-sync`).
4. Saat dashboard mengirim booking coaching ke AYO, simpan `order_detail_id` hasilnya; booking itu tertaut dan tidak dihitung dua kali.
5. Satu nomor HP sebaiknya hanya untuk satu pelanggan dashboard.

### 19.7 Keputusan

1. Pilih **A (cermin)** atau **B (hitung saat diminta)**.
2. Apakah dashboard menyimpan `ayo_user_id` per pelanggan?
3. Untuk "belum tertaut": ditautkan **manual oleh pengelola** (aman), atau otomatis bila nomor HP sama (cepat, tetapi berisiko)?

---

## 20. Alur tambah pesanan di dashboard

### 20.1 Sumber data pelanggan

Saat menambah pesanan, pemilih pelanggan menampilkan **data pelanggan dari AYO** (lewat `GET /customer`) **digabung** dengan pelanggan yang sudah ada di database dashboard. Bila tidak ditemukan, pelanggan ditambahkan dan disimpan di database dashboard (§21).

- Pelanggan AYO = siapa saja yang pernah booking di venue ini (diturunkan dari riwayat booking), bukan seluruh akun AYO.
- Yang dikirim ke server saat membuat pesanan: nama, HP, email (bila ada), dan detail slot.
- Detail coaching tetap di dashboard, tidak dikirim.

### 20.2 Alur pesanan yang dibuat di dashboard

```
Dashboard                         Server ini                        AYO
   │ pilih/buat pelanggan (DB)        │                               │
   │ isi slot & harga                 │                               │
   ├──POST /bookings─────────────────►│                               │
   │                                  │ cek bentrok slot              │
   │                                  ├──POST /create-reservation────►│
   │                                  │◄──────── order_detail_id ─────┤
   │                                  │ simpan tautan                 │
   │◄──────── order_detail_id ────────┤                               │
   │ simpan id di pesanan             │                               │
```

1. Dashboard memilih/menambah pelanggan di database dashboard.
2. Dashboard mengisi tanggal, jam, lapangan, harga, dan detail coaching (bila ada) — **detail coaching tidak dikirim**. Nama pelanggan ikut terkirim sebagai bagian reservasi; catatan/HP/email pelanggan tetap lokal.
3. Dashboard memanggil `POST /bookings` ke server ini (§20.4).
4. Server memeriksa bentrok slot; bila kosong, memanggil AYO `create-reservation`.
5. AYO mengembalikan `order_detail_id`/`booking_id`.
6. Server menyimpan tautan `source_ref` → `order_detail_id` dan membalas ke dashboard.
7. Dashboard menyimpan `order_detail_id` pada pesanannya.
8. Slot kini terlihat terisi di AYO.

### 20.3 Pesanan yang dibuat lewat aplikasi AYO

Tidak lewat dashboard. Server membaca `list-bookings`, lalu mencocokkan ke pelanggan dashboard:

- cocok (HP/nama) → digabung;
- tidak cocok → **"belum tertaut"**, ditautkan atau dibuat di dashboard.

### 20.4 Usulan endpoint `POST /bookings`

```json
{
  "source_ref": "dash-booking-123",
  "customer": {"name": "Budi Santoso", "phone": "081234567890", "email": "budi@contoh.id"},
  "date": "2026-12-01",
  "start_time": "19:00",
  "end_time": "20:00",
  "field_id": 10479,
  "total_price": 250000
}
```

Respons `201`:

```json
{
  "source_ref": "dash-booking-123",
  "order_detail_id": 13452,
  "booking_id": "MN/0552/251201/0000069",
  "status": "created",
  "ayo_booking_source": "reservation"
}
```

Aturan:

- `source_ref` = id pesanan dashboard, dipakai **anti-dobel**: dikirim ulang → server mengembalikan hasil yang sama, tidak membuat booking baru.
- Sebelum menulis, server memeriksa slot bentrok; bila terisi → `409 slot_taken`.
- Wajib `AYO_WRITE_ENABLED=true`; selain itu `403 feature_disabled`.
- Bila AYO menolak, server membalas `502 ayo_rejected` + pesan aman (tanpa token/signature).
- Tautan `source_ref` ↔ `order_detail_id` disimpan di server (tabel baru, mis. `booking_links`).

### 20.5 Siapa yang memanggil AYO?

- **Disarankan: server ini.** Kunci rahasia tetap di satu tempat; server juga yang menyimpan tautan `order_detail_id`.
- Alternatif: dashboard memanggil AYO langsung. Kunci rahasia harus dibagikan ke server dashboard dan logika signature diduplikasi — tidak disarankan.

### 20.6 Keputusan

1. Setuju alur **dashboard → server ini → AYO** (§20.2)?
2. Setuju endpoint `POST /bookings` dengan `source_ref` sebagai kunci anti-dobel?
3. Pesanan yang dibuat di dashboard selalu dikirim sebagai `reservation` (tamu)? Bila ya, pelanggan berakun AYO pun akan tercatat sebagai tamu saat dipesan dari dashboard.

---

## 21. Pemilih pelanggan saat booking coaching (keputusan pemilik)

Keputusan pemilik (30 November 2026): saat menambah booking coaching di dashboard, pemilih pelanggan menampilkan **data pelanggan dari AYO**. Bila tidak ditemukan, pelanggan **ditambahkan dan disimpan di database dashboard**.

**Perubahan dari perilaku lama.** Dulu form tambah booking hanya membaca pelanggan dari **database dashboard sendiri**. Sekarang form **juga** membaca pelanggan yang **pernah booking di AYO** (`GET /customer`); bila tidak ditemukan, pelanggan ditambahkan ke DB dashboard, lalu booking dikirim ke AYO.

**Klarifikasi istilah (penting).**

- Istilah pemilik **"booking manual" / "order manual"** = istilah AYO **`reservation`** (`booking_source = reservation`, `booking_id` berawalan `MN/`). Inilah yang dapat dibuat lewat Open API.
- Istilah AYO **`order`** = pemesanan oleh pelanggan di aplikasi AYO (`booking_id` berawalan `BK/`). Open API **tidak** dapat membuatnya.

**Disetujui pemilik (30 November 2026):** booking dari dashboard dikirim sebagai **reservation**.

### 21.1 Dari mana daftar AYO diambil

- Server ini menyediakan `GET /customer` (sudah ada) yang menurunkan daftar pelanggan dari **riwayat booking AYO**.
- Sejak produksi memakai Open API `list-bookings`, data yang tersedia: `booker_name`, `booker_phone`, `booker_email` (bila diisi).
- **Penting (keterangan pemilik, 30 Nov 2026):**
  - AYO **tidak menyimpan data pelanggan** untuk **reservasi manual**. Nama/kontak hanya menempel di **baris booking**.
  - Data pelanggan (akun) di AYO **hanya** dibuat oleh orang yang **order mandiri lewat aplikasi AYO**.
  - Jadi "pelanggan AYO" di pemilih terdiri dari dua jenis:

    | Jenis | Asal | Status |
    |---|---|---|
    | **Akun AYO** | order mandiri di aplikasi | terverifikasi |
    | **Nama reservasi** | reservasi manual (termasuk kiriman dashboard) | hanya nama, "belum terverifikasi" |

- Karena itu AYO **bukan** database pelanggan; yang ada hanyalah **data booking**. Daftar pelanggan asli tetap di dashboard.

### 21.2 Alur pemilih pelanggan

```
Buka form booking coaching
        │
        ▼
Dashboard panggil GET /customer?q=...   ← daftar dari AYO
        │
        ├── ketemu ──► pilih, lanjut isi slot
        │
        └── tidak ketemu ──► [Tambah pelanggan baru]
                                 │
                                 ▼
                       simpan ke database dashboard
                                 │
                                 ▼
                       lanjut isi slot & booking
```

### 21.3 Penggabungan dan anti-dobel

- Pemilih menampilkan **gabungan**: pelanggan AYO (dari server) + pelanggan yang sudah ditambahkan di dashboard.
- Pencocokan: **nomor HP** dulu, lalu **nama ternormalisasi**.
- Bila pelanggan dashboard nanti booking lewat AYO, ia akan muncul juga di daftar AYO. Penggabungan mencegah tampil dua kali.
- Menambah pelanggan **hanya eksplisit** saat tidak ditemukan; tidak ada pembuatan otomatis dari booking AYO.

### 21.4 Batas yang harus disadari

- Reservasi manual **tidak punya akun AYO**; profil pelanggannya hanya ada di dashboard. AYO hanya menyimpan nama di baris booking.
- Bila AYO tidak mengisi `booker_phone`, pencocokan jatuh ke nama → bisa keliru (nama kembar).
- Pelanggan yang belum pernah booking di venue ini **tidak akan muncul** di daftar AYO, walau punya akun AYO.
- Ini **melengkapi** §19. Aturan "jangan membuat pelanggan otomatis dari booking AYO" tetap berlaku; penambahan hanya saat staf menekan "Tambah".

### 21.5 Dua tempat yang berbeda

| Layar | Boleh tambah pelanggan? |
|---|---|
| Halaman "Data Pelanggan" (CRM) | **Tidak** (sesuai instruksi 30 Nov 2026) |
| Form booking coaching | **Ya**, hanya bila tidak ditemukan di daftar AYO |

Catatan: wireframe lama sudah memiliki tombol tambah pelanggan di alur booking coaching. Perilaku itu **dipertahankan**, bukan hal baru.

### 21.6 Pelanggan lokal vs yang terkirim ke AYO

- Booking dari dashboard selalu dikirim sebagai **reservasi manual** (`booking_source = reservation`), bukan `order` (lihat §21 pembuka).
- Pelanggan yang ditambahkan di form coaching **disimpan di database dashboard** dan **tidak dikirim sebagai data pelanggan** ke AYO.
- Namun saat booking coaching dikirim, `create-reservation` **membawa nama** (dan bila diisi, HP/email) sebagai bagian dari reservasi — AYO memerlukannya untuk menandai slot.
- Akibatnya, setelah booking, nama itu muncul di daftar turunan AYO. Penggabungan (§21.3) mencegahnya tampil dua kali di dashboard.
- HP, email, catatan, dan detail coaching **tidak** dikirim sebagai data pelanggan; bila ingin tidak ada kontak sama sekali di AYO, cukup isi nama saat membuat reservasi.

### 21.7 Keputusan

1. Setuju pemilih memakai `GET /customer` (daftar dari AYO) + DB dashboard?
2. Boleh tambah pelanggan di form coaching, tetapi tetap **tidak** di halaman Data Pelanggan?
3. Bila nomor HP kosong, tetap izinkan simpan (cocok lewat nama), atau wajibkan HP?
