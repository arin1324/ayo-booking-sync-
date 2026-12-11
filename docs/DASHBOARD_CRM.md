# CRM Dashboard — Kontrak Data dan Label Cakupan

| | |
|---|---|
| Versi | `dashboard-crm-1` |
| Tanggal | 11 Desember 2026 |
| Status | **Dipakai.** Keputusan pemilik: CRM dihitung di DB dashboard, bukan di API `ayo-sync` |
| Acuan | `docs/crm.md`, `docs/RANCANGAN_CRM.md` §18, `docs/API_SERVICE.md` |
| Bukan | Kontrak `/crm/*` di `ayo-sync` (dibekukan, lihat §11) |

Dokumen ini adalah serah terima untuk agen dashboard. Tujuannya satu: **CRM yang jujur tentang apa yang belum diketahui.** Bukan CRM yang terlihat lengkap karena angka yang hilang tidak ditampilkan.

---

## 1. Keputusan

Pemilik (11 Desember 2026):

- **A ditolak** — CRM tidak dipindahkan ke menu di luar dashboard, dan data di layanan belum lengkap.
- **B dan C ditunda** — keduanya tidak menambah satu angka pun yang benar hari ini karena mirror dashboard belum memuat HP dan riwayat AYO.
- **Yang dipilih: (a)** — CRM dihitung dari DB dashboard, dengan label cakupan jujur.

Konsekuensi:

| Hal | Keputusan |
|---|---|
| Sumber kebenaran CRM | DB dashboard |
| Master pelanggan | Tabel pelanggan dashboard |
| Aktivitas | Mirror booking dashboard |
| Coaching | DB dashboard |
| `ayo-sync` | Gateway AYO; **bukan** tempat menghitung CRM |
| `/crm/*` | **Dibekukan**; dipertahankan sementara sebagai legacy |
| Backfill AYO | Ditunda; bukan prasyarat untuk merilis CRM versi jujur |

---

## 2. Prinsip wajib

1. **Satu sumber:** CRM hanya membaca DB dashboard. Jangan memanggil `/crm/*` untuk menghitung angka.
2. **Jangan mengklaim total:** selama cakupan belum lengkap, angka adalah **batas bawah**, bukan total.
3. **Label di mana-mana:** setiap halaman, kartu ringkasan, ekspor, dan jawaban AI wajib menyebut cakupan.
4. **Jangan menebak identitas:** yang tidak yakin diberi label **belum tertaut**, bukan digabung diam-diam.
5. **Jangan menampilkan data yang tidak ada:** pelanggan tanpa booking dashboard bukan berarti belum pernah bermain.
6. **Data pelanggan tetap pribadi:** nama/HP/email tidak masuk log, laporan, fixture, atau pesan error.

---

## 3. Cakupan data hari ini

| Data | Status | Dihitung CRM? |
|---|---|---|
| Master pelanggan dashboard | Lengkap | **Ya** |
| Paket dan sisa sesi coaching | Lengkap di dashboard | **Ya** |
| Booking yang **dibuat lewat dashboard** | Ada di mirror | **Ya** |
| Order dari AYO App | Tidak ada di mirror | **Belum** |
| Reservasi manual lama di AYO AVM | Tidak ada di mirror | **Belum** |
| Kunjungan sebelum dashboard dipakai | Tidak ada | **Belum** |
| Pembatalan/perubahan status di luar dashboard | Tidak ada | **Belum** |

Karena itu CRM versi ini hanya boleh disebut:

> **CRM berbasis booking dashboard** — bukan CRM seluruh venue.

---

## 4. Label cakupan

Satu objek cakupan dihitung sekali dan dipakai semua halaman. Bentuk yang disarankan:

```json
{
  "level": "dashboard_only",
  "label": "Hanya booking lewat dashboard",
  "description": "Order AYO App, reservasi manual lama, dan kunjungan sebelum dashboard belum dihitung.",
  "first_booking": "2026-11-01",
  "last_booking": "2026-12-11",
  "booking_count": 0,
  "customer_count": 0,
  "complete": false
}
```

### 4.1 Tingkat cakupan

| Level | Arti | Boleh diklaim |
|---|---|---|
| `dashboard_only` | Hanya booking yang dibuat dashboard | “Berdasarkan booking dashboard” |
| `dashboard_plus_ayo_orders` | Ditambah order AYO App | “Berdasarkan booking dashboard + order AYO App” |
| `full_history` | Seluruh booking AYO yang tersedia | “Berdasarkan seluruh data AYO yang tersedia” |

Saat ini level **wajib** `dashboard_only`. Jangan menaikkan level sebelum data benar-benar masuk dan jumlahnya direkonsiliasi.

### 4.2 Teks label yang wajib muncul

**Banner atas semua halaman CRM:**

> **Cakupan: hanya booking yang dibuat lewat dashboard.** Order AYO App, reservasi manual lama, dan kunjungan sebelumnya belum dihitung.

**Di dekat filter tanggal:**

> Rentang data: `{first_booking}` – `{last_booking}`

**Pada kartu angka (kunjungan, pendapatan, pelanggan aktif):**

> Angka ini adalah batas bawah dari data dashboard, bukan total venue.

**Pada profil pelanggan tanpa kunjungan:**

> Belum ada kunjungan di data dashboard. Ini **bukan** berarti pelanggan belum pernah bermain.

**Pada retensi/cohort:**

> Belum dapat dihitung sebagai retensi venue. Data yang ada hanya booking dashboard.

**Pada pendapatan:**

> Pendapatan dari booking dashboard; order AYO App dan transaksi lain belum termasuk.

**Pada ekspor/unduhan:**

Sertakan `level`, `first_booking`, `last_booking`, `booking_count`, dan `complete` di metadata ekspor.

---

## 5. Definisi angka

Gunakan definisi yang sama di seluruh halaman. Jangan membuat definisi berbeda per menu.

| Angka | Definisi | Label wajib |
|---|---|---|
| **Kunjungan** | Satu blok slot bersambung pada satu tanggal, dari mirror dashboard, status bukan `CANCELLED`, `removed_at` kosong, tanggal ≤ hari ini | Batas bawah |
| **Slot** | Satu baris booking 60 menit | — |
| **Pelanggan aktif** | Pelanggan dengan kunjungan dalam jendela aktif yang dipilih, **menurut data dashboard** | “aktif di data dashboard” |
| **Pelanggan tanpa kunjungan** | Pelanggan terdaftar tanpa satu pun booking dashboard | “belum ada booking dashboard” |
| **Pendapatan** | Jumlah `price` booking yang nilainya diketahui; harga `0`/`1` dianggap tidak diketahui | “pendapatan booking dashboard” |
| **Rata-rata transaksi** | Pendapatan dibagi jumlah kunjungan yang harga-nya diketahui | Jangan tampilkan bila sampel terlalu kecil |
| **Retensi/cohort** | Belum dihitung pada level `dashboard_only` | Sembunyikan atau tandai “belum dapat dihitung” |
| **Sisa sesi coaching** | Dari DB dashboard, bukan AYO | — |
| **Coaching sebagai kunjungan** | Booking coaching dihitung sebagai kunjungan biasa | — |
| **Booking batal** | Disimpan sebagai riwayat, tidak dihitung sebagai kunjungan | — |

Aturan tambahan:

- Jangan menghitung booking `PENDING` sebagai kunjungan selesai; tampilkan terpisah bila perlu.
- Jangan menghapus booking yang hilang; tandai `removed_at`.
- Jangan memakai nama pelanggan sebagai kunci kunjungan; kunci booking adalah `order_detail_id`/`booking_id`.

---

## 6. Data minimum di mirror dashboard

Nama tabel/kolom menyesuaikan dashboard. Yang wajib **ada nilainya**:

| Field | Gunanya | Wajib |
|---|---|---|
| `order_detail_id` / `booking_id` | Kunci unik booking | Ya |
| `dashboard_customer_id` | Tautan pasti ke pelanggan dashboard | **Ya** |
| `origin` | `dashboard`, `ayo_app`, `manual_ayo` | Ya |
| `ayo_source` | `order` / `reservation` | Ya |
| `booking_date` | Tanggal bermain | Ya |
| `start_time`, `end_time` | Durasi dan kunjungan | Ya |
| `field_id`, `field_name` | Lapangan | Ya |
| `status` | `SUCCESS`/`FINISHED`/`PENDING`/`CANCELLED` | Ya |
| `price` | Transaksi | Ya |
| `price_known` | Membedakan harga placeholder | Ya |
| `created_at` | Waktu booking dibuat | Ya |
| `updated_at` | Sinkronisasi terakhir | Ya |
| `removed_at` | Booking hilang dari kalender | Ya |
| `customer_name` | Nama pemesan saat booking | Ya |
| `booker_phone` | Pencocokan cadangan | Bila tersedia |
| `booker_email` | Pencocokan cadangan | Bila tersedia |
| `source_ref` | Idempotensi/tautan pesanan dashboard | Disarankan |
| `order_ref` | Pengelompokan beberapa slot | Disarankan |
| `coaching_order_id`, `coaching_session_id` | Tautan ke paket coaching | Bila coaching |

**Paling penting:** saat dashboard membuat booking, simpan `dashboard_customer_id` di baris mirror. Jangan mengandalkan nama atau HP untuk booking yang dibuat sendiri. Tautan exact menghilangkan kebutuhan menebak.

Bila `booker_phone`/`booker_email` belum ada di mirror, **jangan** mengisi kolom itu dari sumber lain tanpa izin pemilik. Tandai saja pelanggan sebagai “belum tertaut” bila tidak ada `dashboard_customer_id`.

---

## 7. Pencocokan identitas

Urutan yang wajib dipakai:

1. **`dashboard_customer_id`** pada baris booking — exact, tanpa tebak.
2. **HP ternormalisasi** — hanya bila kedua sisi punya HP dan hasilnya satu kandidat.
3. **Nama ternormalisasi unik** — hanya bila hanya ada satu pelanggan dengan nama itu.
4. **Belum tertaut** — bila nol atau lebih dari satu kandidat.

Aturan:

- **Jangan** membuat pelanggan baru otomatis dari data booking.
- **Jangan** menggabungkan dua pelanggan dashboard hanya karena namanya mirip.
- **Jangan** menggabungkan akun dan tamu tanpa keputusan staf.
- Setiap gabungan manual harus punya jejak: siapa, kapan, dari mana ke mana.
- Pelanggan yang dihapus tidak boleh “hidup lagi” karena ada booking lama; tampilkan sebagai arsip bila perlu.

---

## 8. Tampilan yang wajib

| Tempat | Kewajiban |
|---|---|
| Header CRM | Banner cakupan + level |
| Filter tanggal | Rentang data aktual |
| Ringkasan | Footnote “batas bawah” |
| Daftar pelanggan | Kolom kunjungan diberi tanda cakupan |
| Profil pelanggan | Label khusus bila nol kunjungan dashboard |
| Retensi/cohort | Disembunyikan atau “belum dapat dihitung” |
| Pendapatan | Label sumber |
| Ekspor | Metadata cakupan |
| Tanya AI | Jawaban menyebut cakupan; tidak mengklaim total |
| Empty state | Jelaskan bahwa data AYO App/lama belum masuk |

Jangan menaruh label cakupan hanya di halaman bantuan. Label harus terlihat di tempat angka dipakai.

---

## 9. Larangan

- Jangan memanggil AYO langsung dari dashboard/browser.
- Jangan memakai `/crm/*` sebagai sumber angka CRM.
- Jangan menyebut angka sebagai “total”, “seluruh”, atau “retensi venue” pada level `dashboard_only`.
- Jangan menampilkan “belum pernah bermain” untuk pelanggan yang hanya belum punya booking dashboard.
- Jangan menghitung booking `CANCELLED` atau `removed_at` sebagai kunjungan.
- Jangan mencetak nama, HP, email, atau isi booking ke log.
- Jangan menyalin data pelanggan asli ke fixture/test.
- Jangan menebak identitas atau menggabungkan pelanggan tanpa jejak.

---

## 10. Tahapan

| Tahap | Isi | Prasyarat | Status |
|---|---|---|---|
| **P0** | Bekukan `/crm/*`; tambahkan objek dan banner cakupan | keputusan pemilik | **Sekarang** |
| **P1** | CRM dari DB dashboard: daftar, profil, ringkasan, kebiasaan; angka diberi label | mirror punya `dashboard_customer_id` | Berikutnya |
| **P2** | Lengkapi mirror: status, harga, `removed_at`, kontak bila diizinkan; rekonsiliasi jumlah | perubahan sync dashboard | Belum |
| **P3** | Impor order AYO App/riwayat lama (opsional) | backfill `ayo-sync` + izin pemilik | Ditunda |
| **P4** | Retensi/cohort dan analisis lanjutan | cakupan `full_history` | Belum |

Jangan melompat ke P3/P4 sebelum P0–P2 selesai. P3 tanpa persetujuan pemilik berarti menambah data pribadi dan beban server.

---

## 11. Hubungan dengan `ayo-sync`

`ayo-sync` **tidak** menambah fitur CRM.

| Hal | Status |
|---|---|
| `/crm/*` | Legacy; tidak dikembangkan, tidak dihapus tanpa persetujuan |
| `CRM_ENABLED` | Boleh tetap ada untuk kompatibilitas dashboard lama |
| Endpoint booking/payment/lapangan/jadwal | Tetap |
| `GET /schedule` | Tetap; sumber data operasional dashboard |
| Backfill `/list-bookings` | Ditunda sampai pemilik meminta |
| Tabel cermin pelanggan di `ayo-sync` | Tidak dibuat |
| Kunci `d:` / pencocokan identitas di `ayo-sync` | Tidak dibuat |

Kalau nanti dashboard butuh data booking mentah di luar `/schedule`, itu dibahas sebagai endpoint data AYO — bukan sebagai CRM baru. Jangan memperluas `/crm/*` diam-diam.

---

## 12. Uji terima

CRM versi ini dianggap selesai bila:

- [ ] Jumlah pelanggan, kunjungan, dan pendapatan cocok dengan query langsung ke DB dashboard.
- [ ] Setiap halaman menampilkan banner/label cakupan.
- [ ] Pelanggan tanpa booking dashboard menampilkan “belum ada booking dashboard”, bukan “belum pernah bermain”.
- [ ] Booking `CANCELLED` dan `removed_at` tidak dihitung sebagai kunjungan.
- [ ] Retensi/cohort tidak tampil sebagai angka final pada level `dashboard_only`.
- [ ] Ekspor memuat metadata cakupan.
- [ ] Tidak ada request ke `/crm/*` dari dashboard untuk menghitung CRM.
- [ ] Tidak ada nama/HP/email di log, error, atau fixture.
- [ ] Data sandbox dan production tidak tercampur.
- [ ] Alur booking dashboard yang sudah ada tidak rusak.

---

## 13. Yang belum diputuskan

1. Apakah mirror dashboard sudah menyimpan `dashboard_customer_id`? Bila belum, itu pekerjaan P1 sebelum CRM dianggap benar.
2. Apakah `booker_phone`/`booker_email` sudah ada di mirror? Bila belum, jangan menebak; biarkan “belum tertaut”.
3. Apakah dashboard sudah memakai `/crm/*`? Bila ya, perlu rencana penghentian bertahap; bila belum, cukup dibekukan.
4. Apakah order AYO App akan diimpor? Itu P3, bukan syarat rilis P1.
