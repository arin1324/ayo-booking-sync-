Catatan: dokumen ini hanya tersimpan di VPS-API. Agen Dashboard tidak punya
akses ke file ini; jangan menganggap isinya bisa dibaca agen lain. Salin isi
yang relevan ke prompt bila perlu.

Ringkasan: Sebagian
Saya sudah membangun menu Lapangan (/internal/field) di VPS-DASH — kode, kontrak, skema, dan uji — tetapi bukti live §11 no. 1–9, 10, 10b, 10c tidak bisa saya jalankan dari sesi ini karena sandbox tidak dapat diakses dari VPS-DASH (lihat “Blocker”). Saya tidak menyatakan menu Lapangan selesai. Saya juga tidak menyentuh VPS-API (/opt/ayo-sync) dan tidak memanggil AVM langsung.
Yang sudah selesai (teruji)
Alur data (Browser → VPS-DASH → VPS-API), satu pintu:
FieldBoard → GET/POST/PATCH/DELETE /api/internal/field (Next proxy, guardField + sesi HttpOnly) → Data API /v1/internal/fields/* (BFF; memegang AYO_SYNC_API_KEY) → layanan ayo-sync. Kunci tidak pernah ada di browser/bundel.
- Backend (backend/api/internal/… + setup.sql)
- AyoClient: fields_detail(), field_detail(), sync_fields(detail=), create_field()/patch_field() (JSON atau multipart), delete_field(); timeout tulis dinaikkan 30 dtk (sinkron = 1 request AVM/lapangan).
- Endpoint baru: GET /v1/internal/fields, GET /v1/internal/fields/{id}, POST /v1/internal/fields/sync (panggil sync layanan lalu rekonsiliasi cermin), POST /v1/internal/fields, PATCH /v1/internal/fields/{id}, DELETE /v1/internal/fields/{id}.
- Mode/env: _coaching_user (fail-closed mode_unknown 503), X-AYO-Env wajib sinkron dengan /meta di tiap tulis; field_write_enabled=false → 403; balasan /fields yang menyebut env lain → 409 env_mismatch.
- Cermin ayo_fields direkonsiliasi: lapangan yang hilang dari AVM → active=0 + deleted_at (tombstone, tidak dihapus fisik); muncul lagi → active=1, deleted_at=NULL. Kolom baru ayo_fields.deleted_at di backend/setup.sql.
- Audit dash_audit: field_baru / field_ubah / field_hapus (+ label di lib/admin/labels.ts).
- Payload create memuat semua parameter form AVM; specific_prices/holiday_prices divalidasi array objek; gambar base64 → multipart images[0..]; create wajib gambar; maks 10 gambar.
- DELETE /fields/{id} → 409 field_has_active_schedule diteruskan apa adanya.
- Dashboard
- Menu Lapangan (court), urutan Internal = Schedule · Lapangan · Coaching · CRM · Penjualan; gerbang peran admin/superadmin (field-access.ts, requireField, guardField), peran user → 404.
- Halaman /internal/field + FieldBoard: urutan buka meta → sync → daftar detail, notifikasi “N lapangan yang sudah dihapus di AVM disembunyikan…”, tombol Sinkron/Tambah, badge mode, blokir tulis saat mode tak diketahui/field_write_enabled=false.
- Dialog Tambah/Ubah (semua bagian §6, edit baca GET /fields/{id} segar, urut gambar, tambah berkas, harga khusus/libur JSON tervalidasi) dan dialog Hapus permanen (merah, sebut nama + “permanen”, tanpa undo) + alternatif Nonaktifkan (is_active:0).
Bukti yang bisa saya sajikan (§11):
- #11 Uji: backend 383 pytest lulus (termasuk 17 baru di tests/test_ayo_fields.py); dashboard 671 npm test lulus (17 baru tests/field.test.ts, 4 tests/field-access.test.ts), tsc --noEmit bersih, next build lulus — terbangun /internal/field (11,9 kB) dan /api/internal/field.
- Smoke bundel standalone: /internal/field tanpa sesi → 307 ke /login; /api/internal/field?action=list tanpa sesi → 401 JSON.
- #12 grep rahasia: tidak ada X-API-Key/kunci di komponen klien, test, atau .next/static (hanya nama variabel di komentar route server).
- #2 (sebagian, live): curl ke https://api.fitcitypadel.com tanpa kunci → GET /meta 401 dan GET /fields?detail=true 401 {"error":{"code":"unauthorized",...}}; /health 200 auth_ok:true — membuktikan kunci hanya boleh di server, tapi bukan data dengan kunci.
Blocker (kenapa hanya “Sebagian”)
1. Kunci sandbox tidak dapat saya baca. backend/.env (600, milik ayo) dan .secrets/ tidak terbaca, tidak ada env AYO_* di shell, dan saya tanpa sudo (sudo: a password is required). Layanan menolak tanpa kunci (401), jadi bukti live #2–#9, #10 tidak bisa dibuat.
2. AVM sandbox tidak dapat dijangkau dari sini — hanya lewat VPS-API yang memegang token; bukti #5 (screenshot AVM), #10b (hapus langsung di AVM) tidak mungkin.
3. Tidak ada peramban/Chromium di server → bukti #1, #3 screenshot tidak bisa.
4. Tidak bisa deploy (butuh sudo) → ops/deploy.sh/setup.sql belum dijalankan; produksi belum memuat fitur ini.
Karena kode #10 diuji dengan klien palsu (test_hapus_sukses_menandai_cermin → 200; test_hapus_ditolak_jadwal_aktif_apa_adanya → 409 + pesan layanan apa adanya) dan #10b/c via test_sync_menandai_cermin_dan_melaporkan_deleted (cermin active=0 + deleted_at), perilakunya terbukti di tingkat unit, bukan di sandbox.
Langkah yang tersisa untuk pemilik (setelah memberi akses/key)
sudo mariadb < backend/setup.sql          # kolom ayo_fields.deleted_at (WAJIB dulu)
sudo ops/deploy.sh                        # kontrak API berubah
sudo ops/deploy-dashboard.sh
sudo ops/verify_deploy.sh                 # kini memeriksa ayo_fields.deleted_at
sudo ops/verify_dashboard.sh              # kini memeriksa /internal/field + proxy 401
Lalu isi §11 #1–#10c memakai AYO_ENV=sandbox (form Tambah/Ubah, hapus tanpa & dengan jadwal aktif, hapus langsung di AVM lalu Sinkron).
Keputusan/penyimpangan yang perlu persetujuan
- Base64 → multipart di ambang browser→Data API: proyek sengaja tidak memakai parser multipart (tanpa python-multipart); layanan AYO tetap menerima multipart/form-data images[0]… persis seperti §7.2.
- Tab “Lapangan AYO” lama di Coaching belum saya hapus (agar tidak menyentuh alur lain); menu baru adalah yang lengkap. Bisa dihapus menyusul bila diinginkan.
- Cermin rekonsiliasi dikerjakan di Data API (satu-satunya yang punya akses MariaDB) — bukan di Next.
Silakan arahkan: (a) beri URL sandbox + kunci AYO_SYNC_API_KEY (atau jalankan deploy), atau (b) minta saya lanjutkan dengan menghapus tab lama dari Coaching / menambah pemeriksaan lain.