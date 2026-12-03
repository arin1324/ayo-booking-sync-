# Instruksi Perbaikan Integrasi AYO di Dashboard

## Peran dan konteks

Kamu adalah agen yang merawat dashboard internal FitCity di server terpisah dari layanan `ayo-sync`. Dashboard memanggil layanan itu lewat REST. Implementasi integrasi AYO (`backend/api/internal/ayo_sync.py`, `ayo_booking.py`, `env_context.py`, `lib/ayo-sync.server.ts`, `LapanganAyoPanel.tsx`) sudah ada, tetapi **belum boleh deploy** sebelum blocker di bagian A selesai dan buktinya dikirim.

Jangan mengubah kontrak API layanan `ayo-sync`. Kalau menurutmu kontrak perlu berubah, ajukan ke pemilik; jangan menambah asumsi di sisi dashboard.

## Aturan yang tidak boleh dilanggar

1. Rahasia (`AYO_SYNC_API_KEY`, token, signature) tidak boleh muncul di kode, git, log, laporan, atau chat. Jangan pernah menyalin nilainya ke file atau output.
2. **Satu mode = satu kumpulan data.** `env` hanya boleh berasal dari `GET /meta`. Jangan menebak dari `field_id`, nama lapangan, atau nilai lain. Dashboard tidak punya `AYO_ENV` sendiri: bila layanan sandbox, seluruh dashboard memakai sandbox; bila layanan production, seluruh dashboard memakai production.
3. Jangan menebak mapping lapangan. Tanpa mapping eksplisit, jangan panggil AYO.
4. Jangan menghapus data coaching/pelanggan. Data lama hanya ditandai, bukan dihapus.
5. Uji memakai mock. Jangan memanggil AYO asli tanpa persetujuan pemilik.
6. Jangan menahan UI dengan panggilan AYO. Timeout AYO tidak boleh menggagalkan simpan sesi.
7. Jangan klaim "sudah teruji" tanpa output test. Bedakan mock, AYO asli, dan belum teruji.
8. Jangan deploy dengan suite test merah.

## Ruang lingkup

Wajib mengikuti `env` dari `/meta`: **Schedule, Coaching, CRM, dan Penjualan**,
termasuk submenu, dropdown, filter, export, dan laporan.

**Dikecualikan:** menu **Dashboard** dan **Analisis** (crawler data publik AYO).
Jangan mengubah sumber data, filter env, atau alurnya. Jangan memakai menu itu
untuk menulis data operasional.

## A. Blocker — wajib selesai sebelum deploy

### A1. Fail-closed tanpa API key

Hapus perilaku "tanpa key = production". Tanpa `AYO_SYNC_API_KEY`:

- status mode = `mode_unknown`,
- banner jelas di UI,
- semua fitur coaching/AYO diblokir (baca dan tulis),
- tidak ada panggilan AYO.

Kalau perilaku lama masih dibutuhkan, jadikan opt-in eksplisit (`AYO_LEGACY_ENV=production`), bukan default.

**Kriteria terima:** test membuktikan tanpa key tidak ada request AYO dan tidak ada data production yang tampil.

### A2. `/meta` harus fresh untuk semua jalur tulis

Cache `/meta` boleh untuk baca, tetapi **wajib force fresh** untuk:

- `POST /fields` dan `PATCH /fields/{id}`,
- `POST /fields/sync`,
- mapping `PUT` dan `DELETE`,
- `sesi/{id}/ayo/retry`,
- semua create/cancel/replace booking.

Cache baca harus **dikunci per `env`** dan dibuang saat `env` berubah. Jangan hanya mengandalkan klaim "sudah fresh"; buktikan dengan test.

**Kriteria terima:** test mengubah `/meta` dari sandbox ke production di tengah masa cache, lalu menjalankan sync field. Tidak boleh ada baris environment lama yang berubah, ditandai `active=0`, atau tertukar.

### A3. `lingkunganBeda` harus hard-block

| Kasus | Perilaku wajib |
|---|---|
| Paket memang tanpa lapangan | Izinkan; tidak ada panggilan AYO |
| Lapangan dipilih, mapping tidak ada | Tolak di UI **dan** backend; arahkan ke tab mapping |
| Mapping ada, field nonaktif | Tolak dengan pesan |
| AYO membalas `409 slot_taken` | Jangan simpan sebagai sesi sukses; minta operator pilih slot lain |

Validasi harus ada di backend, bukan hanya di `jawabanDari()`, supaya request yang melewati UI tetap ditolak. Gunakan kode error yang jelas, mis. `mapping_missing`, `field_inactive`, `slot_taken`.

### A4. Reschedule harus aman terhadap kegagalan sebagian

Urutan prioritas:

1. Pakai `POST /bookings/{id}/replace` — layanan sudah mengecek bentrok **sebelum** cancel.
2. Kalau tetap cancel lalu create manual: cek ketersediaan slot baru lebih dulu, simpan status `replace_failed`, retry dengan `source_ref` baru (`:r2`), dan jangan tandai sesi sukses sebelum `created` diterima.

Untuk sesi multi-slot, status harus per slot (`coaching_sesi_slot`), bukan per sesi. Kegagalan satu slot tidak boleh menyembunyikan slot lain yang berhasil.

**Kriteria terima:** test skenario cancel sukses + create pengganti gagal. Slot lama tidak boleh dianggap terpesan, dan status `replace_failed` terlihat di UI.

### A5. Sync field gagal/kosong tidak boleh menonaktifkan semua field

`active=0` hanya boleh dilakukan setelah respons sukses, valid, dan berisi data. Respons kosong, timeout, atau error harus:

- mempertahankan status field sebelumnya,
- mengembalikan error ke UI,
- menulis satu baris log peringatan tanpa rahasia.

### A6. Test merah harus hijau

`test_unduhan_xlsx_dan_template` harus lulus. Pulihkan `docs/Template_Upload_Internal_FitCity.xlsx` atau sesuaikan test. Jangan deploy dengan suite merah.

### A7. Form jadwal masih memakai master lokal, bukan `/fields`

Gejala yang masih terlihat di dashboard:

> "Lapangan A, Lapangan B, ... Lapangan F tidak ditemukan pada daftar lapangan layanan AYO (mode aktif), jadi statusnya Tidak diketahui sampai namanya cocok."

Dari bundle `jadwalkan/page-*.js`, penyebabnya bukan pencocokan nama, melainkan:

```js
let ay = useMemo(() => T.courts.filter(a => a.aktif), [T.courts]);   // master lokal A–F
let q  = useMemo(() => new Map(Object.entries(F).map(([e,n]) => [Number(e), n])), [F]); // pemetaan
function N(a, e, n) { ... if (!s) { l.tidakDiketahui.add(a.lapangan_id); l.takDipantau.push(w(a)); } ... }
```

- `T.courts` = master lokal (6 baris A–F), bukan `GET /fields` (9 lapangan sandbox).
- `F` = `pemetaan` dari `coaching_lapangan_ayo`, dan tabel itu **kosong** → semua lapangan masuk `takDipantau`.
- Teks "sampai namanya cocok" **menyesatkan**; yang sebenarnya kurang adalah mapping, bukan nama.

Wajib:

- Dropdown dan availability memakai `GET /fields` (env dari `/meta`): value `field_id`, label `name` dari `/fields`. Hapus `T.courts` dari form ini.
- **Tidak perlu menambah tab mapping baru.** Kalau tab “Lapangan AYO” tidak ada di Coaching, jangan membuatnya untuk menutupi masalah ini; cukup ubah select agar membaca `/fields`.
- Jika `SELECT COUNT(*) FROM coaching_sesi WHERE lapangan_id IS NOT NULL` = 0, **tidak ada data lama yang perlu mapping**. Jangan isi mapping dan jangan buat tab mapping; biarkan kosong.
- Baris sesi menyimpan `field_id`, bukan `lapangan_id` lokal. Sesuaikan payload simpan, tabel `coaching_sesi_slot`, dan endpoint backend.
- Availability dihitung dari `field_id`.
- Untuk sesi lama yang masih menyimpan `lapangan_id`: terjemahkan lewat `coaching_lapangan_ayo (lapangan_id, env)`. Tidak ada mapping → `mapping_missing` dengan pesan yang benar; **jangan** fallback ke nama.
- Hapus `takDipantau` dan teks "sampai namanya cocok" dari UI dan kode.
- Jangan rename lapangan AYO/lokal agar namanya cocok; itu hanya menyembunyikan bug.

**Kriteria terima:** mock `/fields` mengembalikan 9 nama yang sama sekali berbeda dari `coaching_lapangan`; form tetap menampilkan semua 9 field dan availability berjalan tanpa mapping. Tidak ada pesan "sampai namanya cocok".

## B. Wajib diperbaiki, boleh menyusul setelah sandbox stabil

1. **Validasi mapping PUT**: `ayo_field_id` harus benar-benar ada di `ayo_fields` environment aktif. Unique `(lapangan_id, env)` dan `(env, ayo_field_id)`.
2. **`env` di semua tabel layanan internal**: `coaching_sesi_slot`, `ayo_fields`, `ayo_sync_log`, tabel CRM, tabel penjualan (paket/invoice/pembayaran), dan laporan turunannya. Unique constraint dan composite FK harus menyertakan `env`.
3. **Jangan hardcode 60 menit.** Ambil `session_duration` per field dari `/fields`. Field 90 menit adalah satu slot, bukan dua.
4. **Non-blocking**: simpan `ayo_pending`, proses lewat worker/retry, tampilkan status. Jangan menahan simpan sesi sampai AYO menjawab.
5. **Log hygiene**: `ayo_sync_log` tidak boleh memuat token, signature, PII pelanggan, atau `X-API-Key`.
6. **Endpoint internal admin-only**: `ayo-fields` POST/PATCH, `ayo-mapping`, `ayo/retry`.
7. **Tab Lapangan AYO** menghormati `/meta.field_write_enabled`. Tombol tambah disembunyikan atau disabled bila `POST /fields` butuh gambar dan belum siap.
8. **Backfill `env`** data lama: hanya data produksi yang boleh dilabeli `production`. Data uji jangan ikut.
9. **`AYO_SYNC_API_KEY`** tidak boleh masuk `NEXT_PUBLIC_*` atau bundle browser.

## C. Bukti yang harus dikirim

Kirim output nyata, bukan ringkasan klaim:

1. Mode switch di tengah cache → sync field tidak mencampur env.
2. Mapping lintas env ditolak.
3. Reschedule partial: cancel sukses + create gagal → `replace_failed`, slot lama tidak terpesan.
4. Sync field gagal/kosong → tidak ada field yang menjadi `active=0`.
5. `409 slot_taken` → sesi tidak tersimpan sebagai sukses.
6. Grep log: tidak ada API key, token, signature, atau PII.
7. `pytest` penuh hijau, `npm test`, `tsc`, dan `next build`.
8. Grep: `grep -rn "sampai namanya cocok\\|takDipantau\\|T\\.courts" backend/ dashboard/` tidak menghasilkan kode form jadwal.
9. Screenshot form sandbox: 9 lapangan dari `/fields`, tanpa "Tidak diketahui", tanpa teks "sampai namanya cocok".
10. Bukti CRM/Penjualan: saat `/meta=sandbox`, daftar pelanggan/transaksi hanya berisi baris `env='sandbox'`; saat production, baris sandbox tidak terlihat. Sertakan query `SELECT env, COUNT(*) ... GROUP BY env` dan hasil UI.

Sertakan nama test baru dan file yang berubah per item A1–A7.

## D. Urutan deploy — jangan dibalik

1. Rotasi `AYO_SYNC_API_KEY` lebih dulu. Jangan memakai key yang sudah terekspos.
2. Backup database dashboard (MariaDB) sebelum `setup.sql`.
3. `sudo mariadb < backend/setup.sql`
4. `sudo ops/deploy.sh`
5. `sudo ops/deploy-dashboard.sh`
6. Jalankan kedua verify script.
7. Verifikasi `/meta` dari server dashboard: `env=sandbox`.
8. Uji live sandbox:
   - mapping satu lapangan,
   - buat sesi coaching,
   - cek `/schedule` sandbox dan `order_detail_id` tersimpan,
   - cancel → slot kembali `available`,
   - reschedule → booking lama batal, booking baru dibuat,
   - sesi tanpa lapangan → tidak ada request booking,
   - mapping dikosongkan → scheduling ditolak,
   - tidak ada `10479` saat mode sandbox.

Target deploy saat ini **sandbox saja**. Jangan menyentuh production.

## E. Berhenti dan tanya pemilik jika

- perlu mengubah kontrak layanan `ayo-sync`,
- ada data lama yang env-nya tidak jelas,
- key baru belum tersedia,
- ada perilaku AYO yang berbeda dari dokumen.

## Format laporan akhir

Gunakan urutan: **Dikerjakan / Bukti / Status pengujian / Risiko atau temuan / Butuh keputusan / Langkah berikutnya.** Bahasa Indonesia, ringkas, tanpa rahasia.

## Pembaruan layanan (setelah prompt ini dibuat)

`GET /fields` sekarang mengembalikan `env`, dan semua respons API mengirim
header `X-AYO-Env`. Dashboard wajib membandingkan nilai itu dengan `env` dari
`/meta` sebelum menulis mirror `ayo_fields`; jika berbeda, batalkan sync.
Ini menggantikan asumsi bahwa `/meta` dan `/fields` pasti dari mode yang sama.

## Pembaruan aturan form coaching (3 Des 2026)

Form **Jadwalkan Sesi** harus memakai daftar lapangan dari `GET /fields` (atau
mirror `ayo_fields` yang difilter `env` aktif), sama dengan menu Schedule.
Jangan memakai `coaching_lapangan` sebagai sumber dropdown jadwal; master lokal
itu hanya untuk referensi paket/sesi dan data lama.

`coaching_lapangan` tidak punya `env`; jumlah lapangan sandbox dan production
bisa berbeda (9 vs 6). Mapping `coaching_lapangan_ayo` hanya menerjemahkan baris
lokal yang ada, jadi ia tidak bisa menampilkan lapangan sandbox yang tidak punya
baris lokal. Sumber daftar tetap `/fields`, bukan master lokal.

Mapping `coaching_lapangan_ayo` hanya untuk menerjemahkan paket lama yang masih
menyimpan `lapangan_id` lokal. Jika mapping tidak ada, blokir dengan pesan
`mapping_missing`; jangan fallback ke pencocokan nama dan jangan tampilkan
"Tidak diketahui".
