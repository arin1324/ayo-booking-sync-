# Perbaikan Dashboard — Tindak Lanjut 4 Desember 2026

Dokumen ini **terpisah** dari `PROMPT_PERBAIKAN_DASHBOARD.md` dan
`INSTRUKSI_AGEN_DASHBOARD.md`. Jangan menggabungkan isinya ke dokumen lama.
Dokumen lama dibekukan untuk pekerjaan yang sudah berjalan.

## Status review

Diterima (sesuai laporan):

- Form Jadwalkan Sesi memakai `GET /fields`, bukan `coaching_lapangan` A–F.
- Nilai yang disimpan/dikirim adalah `field_id` angka (`ayo_field_id`).
- Peringatan “Pemetaan lapangan AYO belum diisi” hilang untuk sesi baru.
- `/fields` gagal → form menutup simpan, bukan fallback ke daftar lokal.
- `coaching_sesi.ayo_field_id` ditambahkan; `lapangan_id` menjadi nullable.
- Sesi baru tanpa mapping tetap dapat booking dengan `field_id`.
- `/meta` dibaca fresh; dashboard tidak punya `AYO_ENV` sendiri.
- Test: 353 pytest, 645 npm, `tsc` bersih, `next build` sandbox sukses.

Belum cukup untuk deploy penuh. Item di bawah ini harus diselesaikan atau
dijawab dengan bukti.

## 1. CRM dan Penjualan belum tercakup (blocker)

Lingkup env berlaku untuk **Schedule, Coaching, CRM, dan Penjualan**. Laporan
baru menyebut Schedule dan Coaching. Belum ada bukti CRM/Penjualan.

Wajib:

- Daftar tabel CRM dan penjualan yang dipakai menu, plus status kolom `env`.
- Semua query menu, filter, export, dan laporan memakai `WHERE env = :active_env`.
- Pelanggan sandbox tidak muncul di production; transaksi sandbox tidak masuk
  laporan production.
- Test dan screenshot sandbox vs production.

Bukti yang diminta:

```sql
SELECT env, COUNT(*) FROM <tabel_crm> GROUP BY env;
SELECT env, COUNT(*) FROM <tabel_penjualan> GROUP BY env;
```

Sertakan juga daftar tabel operasional yang **belum** punya `env`.

## 2. Backup sebelum `setup.sql` (blocker)

`sudo mariadb < backend/setup.sql` mengubah skema. Sebelum itu:

1. Backup database dashboard (`mariadb-dump`), simpan mode `600`.
2. Uji `setup.sql` pada salinan database.
3. Siapkan rollback.
4. Baru jalankan di database asli.

Tanpa backup, jangan deploy. Jangan mengandalkan “idempoten” sebagai pengganti
backup.

## 3. Klarifikasi `env_mismatch` (blocker)

Laporan menyebut “API menolak env berbeda (`409 env_mismatch`)”. Layanan
`ayo-sync` saat ini **hanya mengirim** header `X-AYO-Env`; layanan tidak
memvalidasi header request.

Yang harus dijelaskan:

- Jika `409 env_mismatch` berasal dari backend dashboard, sebutkan endpoint dan
  sertakan test.
- Jika belum ada validasi, tambahkan pemeriksaan sebelum menulis:
  `GET /meta` fresh → bandingkan dengan `envHarap` → tolak `409` sebelum
  memanggil layanan.
- Jangan mengklaim layanan `ayo-sync` yang menolak; kontrak layanan tidak
  berubah.

## 4. `mapping_kosong` tidak boleh silent (blocker)

Untuk sesi lama tanpa `ayo_field_id` dan tanpa mapping, laporan menyebut booking
“dilewati”. Jangan sampai sesi terlihat sukses padahal tidak dikirim.

Wajib:

- Status terlihat di UI, mis. `ayo_booking_status='mapping_missing'`.
- Kode error `snake_case` bahasa Inggris: `mapping_missing` (bukan
  `mapping_kosong`).
- Sesi tetap tersimpan, tetapi ditandai belum terkirim; jangan dianggap selesai.
- Test: sesi lama tanpa keduanya → status `mapping_missing`, tidak ada request
  ke AYO.

## 5. Bukti penyimpanan per slot (blocker)

Pastikan `coaching_sesi_slot` (bukan hanya `coaching_sesi`) menyimpan:

- `ayo_field_id`/`field_id` per slot;
- `order_detail_id`/`booking_id` per slot;
- `source_ref` unik per slot;
- `UNIQUE (sesi_id, slot_index)` dan `UNIQUE (env, source_ref)`.

Cek bentrok sesi sendiri wajib `WHERE env = :active_env`; jangan membandingkan
sesi sandbox dengan production. View `v_coaching_live`/`v_coaching_sheet` harus
menyertakan `env` dan difilter; jangan dipakai lintas environment.

Kirim `SHOW CREATE TABLE coaching_sesi_slot`. Jika `ayo_field_id` hanya ada di
`coaching_sesi`, jelaskan mengapa cukup untuk sesi multi-slot. Sertakan test
multi-slot dan retry idempoten.

## 6. Test `/fields` gagal (blocker)

Laporan menyebut form menutup simpan saat `/fields` gagal, tetapi belum ada nama
test. Tambahkan test:

- mock `/fields` 503/timeout → form menampilkan error;
- tombol simpan ditutup;
- tidak ada fallback ke `coaching_lapangan`/A–F;
- tidak ada `field_id` tebakan.

## 7. Konfirmasi Dashboard dan Analisis tidak disentuh

Menu **Dashboard** dan **Analisis** adalah crawler data publik AYO. Konfirmasi
tidak ada perubahan sumber data/filter env di menu itu. Jika ada perubahan,
kembalikan.

## 8. Cleanup `coaching_lapangan` (setelah deploy stabil)

Dengan sesi lama 0 dan `coaching_paket` tanpa `lapangan_id`, kedua tabel tidak
dipakai alur baru. Setelah kode berhenti membacanya:

1. `grep -rn "coaching_lapangan" backend/ dashboard/` → tidak ada query aktif.
2. Backup database.
3. Drop `coaching_lapangan_ayo` lalu `coaching_lapangan`.
4. Hapus DDL dari `setup.sql`/migrasi.

Jangan drop selama kode masih memakainya. Jangan jadikan ini alasan menunda
deploy sandbox.

## 9. Bukti yang harus dikirim

1. Output mentah `pytest` (atau minimal exit code + nama test baru).
2. Output `npm test`, `tsc`, `next build`.
3. `SHOW CREATE TABLE coaching_sesi`, `coaching_sesi_slot`.
4. Query `GROUP BY env` untuk CRM dan penjualan.
5. Test `/fields` gagal dan test `mapping_missing`.
6. Screenshot form sandbox: 9 lapangan dari `/fields`, tanpa “Tidak diketahui”.
7. Konfirmasi Dashboard/Analisis tidak diubah.
