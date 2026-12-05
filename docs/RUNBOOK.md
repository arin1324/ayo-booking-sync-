# Runbook Operasional AYO Booking Sync

Panduan singkat untuk merawat layanan di VPS. **Tanpa rahasia.** Nilai rahasia
hanya ada di `/etc/ayo-sync/` dan tidak pernah ditampilkan di sini.

## Lokasi penting

| Hal | Lokasi |
| --- | --- |
| Kode aplikasi | `/opt/ayo-sync` |
| Database | `/var/lib/ayo-sync/bookings.db` |
| Konfigurasi & rahasia | `/etc/ayo-sync/env`, `/etc/ayo-sync/mobile_token`, `/etc/ayo-sync/avm_mobile_token.sandbox`, `/etc/ayo-sync/master.key` |
| Service systemd | `ayo-sync` (bind `127.0.0.1:8000`) |
| Virtualenv | `/opt/ayo-sync/.venv` |

## Perintah harian

```bash
systemctl status ayo-sync --no-pager
sudo journalctl -u ayo-sync -n 40 --no-pager
curl -s http://127.0.0.1:8000/health
```

`/health` mengembalikan `status` (`ok`/`stale`/`auth_failed`), `auth_ok`,
`last_success_at`, dan `baseline_done`. Status `auth_failed` berarti token AYO
kedaluwarsa — ganti token, jangan menebak.

## Backup database

Cadangan rutin (aman walau layanan tetap jalan; memakai API backup SQLite):

```bash
sudo -u ayo /opt/ayo-sync/.venv/bin/python -c 'import sqlite3,time; s=sqlite3.connect("/var/lib/ayo-sync/bookings.db"); d=sqlite3.connect("/var/lib/ayo-sync/backup-%s.db"%time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())); s.backup(d); d.close(); s.close(); print("OK backup")'
```

Cadangan otomatis juga dibuat saat migrasi skema:
`bookings.db.pre-tenant-<timestamp>.bak`.

## Restore / rollback

Hentikan layanan, simpan DB yang sekarang, pulihkan cadangan, lalu mulai lagi.

```bash
sudo systemctl stop ayo-sync
sudo -u ayo cp -a /var/lib/ayo-sync/bookings.db /var/lib/ayo-sync/bookings.db.sebelum-restore-$(date +%Y%m%dT%H%M%SZ)
sudo -u ayo cp -a /var/lib/ayo-sync/bookings.db.pre-tenant-<timestamp>.bak /var/lib/ayo-sync/bookings.db
sudo rm -f /var/lib/ayo-sync/bookings.db-wal /var/lib/ayo-sync/bookings.db-shm
sudo systemctl start ayo-sync
```

`rm` file `-wal`/`-shm` hanya dilakukan **setelah layanan berhenti** dan **hanya**
saat mengganti file database. Data booking tidak pernah dihapus dari tabel; baris
yang hilang dari AYO hanya ditandai `removed_at`.

## Migrasi skema

Migrasi berjalan **otomatis saat layanan start** (`db.init_schema`), idempoten,
dan membuat cadangan `.pre-tenant-<timestamp>.bak` lebih dulu bila diperlukan.

Cek dulu (hanya baca, aman walau layanan jalan):

```bash
sudo -u ayo sh -c 'cd /opt/ayo-sync && .venv/bin/python -m app.migrate --db-path /var/lib/ayo-sync/bookings.db --check'
```

> **Penting:** jangan jalankan `--apply` manual selagi versi **lama** masih
> berjalan. Cukup restart layanan agar kode baru yang memigrasikan. Menjalankan
> migrasi di bawah kode lama dapat memicu error `ON CONFLICT`.

## Master key (untuk kredensial per-tenant, Langkah 2b)

Buat **sekali**, jangan ditimpa. Helper tidak pernah mencetak nilai kunci dan
menolak menimpa berkas yang sudah ada.

```bash
sudo -u ayo sh -c 'cd /opt/ayo-sync && .venv/bin/python -m app.secretbox --init /etc/ayo-sync/master.key'
sudo -u ayo sh -c 'cd /opt/ayo-sync && .venv/bin/python -m app.secretbox --check /etc/ayo-sync/master.key'
```

Bila direktori tidak dapat ditulis user `ayo`, jalankan sebagai root lalu
serahkan kepemilikannya:

```bash
sudo sh -c 'cd /opt/ayo-sync && .venv/bin/python -m app.secretbox --init /etc/ayo-sync/master.key'
sudo chown ayo:ayo /etc/ayo-sync/master.key
sudo chmod 600 /etc/ayo-sync/master.key
```

**Jika master key hilang/diganti, kredensial yang sudah terenkripsi tidak dapat
dibuka** — kredensial harus dimasukkan ulang. Simpan cadangan master key di
tempat aman terpisah dari database.

## Kelola lapangan (AVM) — token & pengaman

Menambah/mengubah lapangan lewat layanan ini adalah **satu-satunya jalur tulis**
ke AYO; dimatikan secara bawaan. Booking tetap hanya dibaca.

**Satu saklar: `AYO_ENV`.** Memilihnya sekaligus menentukan host API AVM, venue AVM,
dan berkas token AVM (venue kalender `AYO_VENUE_ID` tidak terpengaruh). Istilah:
**AVM** adalah dashboard AYO (sandbox `https://avm-sandbox.ayodev.xyz/`); layanan
tidak membuka UI itu, melainkan memanggil **API AVM** di `beta-1.ayodev.xyz/api/`.

| `AYO_ENV` | Host API AVM | Venue AVM | Berkas token AVM | Database lapangan |
| --- | --- | --- | --- | --- |
| `sandbox` | `beta-1.ayodev.xyz` | `1330` | `/etc/ayo-sync/avm_mobile_token.sandbox` | `/var/lib/ayo-sync/sandbox.db` (sama dengan DB serve) |
| `production` | `api-new.ayo.co.id` | `3749` | `/etc/ayo-sync/mobile_token` (token kalender, sama) | sama dengan DB serve (`bookings.db`) |

**Tabel lapangan menyatu dengan DB serve.** Tabel `fields` memakai
`AYO_AVM_DB_PATH` yang bawaannya = DB serve. Dengan begitu sync kalender
(memuat `field_name`) memperbarui `/fields` **dan** `/schedule` sekaligus —
alur yang sama di sandbox maupun production. `POST /fields/sync` hanya
melengkapi detail lapangan (deskripsi/harga/gambar), bukan syarat agar nama
tampil.

**Mode tampilan = satu kumpulan data (2026-12-02).** Endpoint dashboard membaca
`AYO_SERVE_DB_PATH`. Di `AYO_ENV=sandbox`, DB serve adalah
`/var/lib/ayo-sync/sandbox.db` dan diisi sinkron **kalender AVM sandbox**
(venue `1330`), sehingga lapangan + jadwal + booking + angka semuanya sandbox.
Sementara itu scheduler tetap menyinkron **kalender produksi** ke
`AYO_PRODUCTION_DB_PATH` (`bookings.db`). Karena itu `/health` di mode sandbox
memuat blok `production_sync` (`status`, `auth_ok`, `last_success_at`) untuk
memastikan data produksi tetap masuk. Di `AYO_ENV=production`, semuanya satu
database (`bookings.db`).

Setiap respons API mengirim header `X-AYO-Env`, dan `GET /fields` memuat
`env` di body. Dashboard wajib mencocokkannya dengan `/meta` sebelum menulis
mirror lapangan; jika berbeda, batalkan sync. Ini menutup celah bila layanan
restart dengan mode lain di antara dua panggilan.

Aktifkan **sandbox** (contoh). **Pemilik sendiri yang menaruh token, jangan lewat chat:**

```bash
# 1) taruh token sesi AVM sandbox (salin dari aplikasi AYO), izin 600 milik ayo
sudo install -m 600 -o ayo -g ayo /path/ke/token /etc/ayo-sync/avm_mobile_token.sandbox

# 2) di /etc/ayo-sync/env (edit manual, izin 600) set:
#    AYO_ENV=sandbox
#    AVM_WRITE_ENABLED=true
#    AVM_SCHEDULE_WRITE_ENABLED=true   # hanya bila Atur hari & jam diuji
#    (jangan set AYO_AVM_* kecuali memang ingin menimpa)

# 3) restart, lalu lihat banner AVM di log (token TIDAK pernah ditampilkan)
sudo systemctl restart ayo-sync
sudo journalctl -u ayo-sync -n 20 --no-pager | grep "\[AVM\]"
```

Banner contoh: `[AVM] kelola lapangan: AKTIF env=SANDBOX host=... venue=1330 token_file=...`

Untuk beralih ke **production**: tidak perlu berkas token AVM tambahan — token
AVM production **sama dengan token kalender** (`/etc/ayo-sync/mobile_token`,
dikonfirmasi pemilik 2026-12-01). Cukup set `AYO_ENV=production`,
`AVM_WRITE_ENABLED=true`, dan `AVM_ALLOW_PRODUCTION=true`. Menyalakan tulis
production tanpa `AVM_ALLOW_PRODUCTION=true` membuat layanan sengaja gagal
start (pengaman; PRD OD-12).

## Deploy perubahan

```bash
cd /opt/ayo-sync
.venv/bin/python -m pytest          # wajib lulus semua
sudo systemctl restart ayo-sync
systemctl status ayo-sync --no-pager
sudo journalctl -u ayo-sync -n 40 --no-pager
curl -s http://127.0.0.1:8000/health
```

Bila `requirements.txt` berubah, pasang dulu di venv:
`.venv/bin/pip install -r requirements.txt`.

### Verifikasi cepat setelah deploy

```bash
# 1) Kesehatan umum + sync produksi tetap jalan di mode apa pun
curl -s http://127.0.0.1:8000/health

# 2) Header no-store dan durasi (ganti <kunci> dengan AYO_API_KEY)
curl -sI -H "X-API-Key: <kunci>" http://127.0.0.1:8000/fields \
  | grep -iE "cache-control|x-response-time"

# 3) Daftar lapangan harus milik lingkungan aktif (sandbox 1664+, production 10479+)
curl -s -H "X-API-Key: <kunci>" http://127.0.0.1:8000/fields

# 4) Satu putaran sync produksi tidak boleh berhenti
curl -s http://127.0.0.1:8000/health | grep -o '"production_sync":{[^}]*}'
```

### Verifikasi kelola lapangan sandbox (4 Des 2026)

Untuk memastikan harga khusus dan multi-gambar benar-benar tersimpan di AVM
sandbox (tanpa mencetak rahasia):

```bash
# 1) restart agar kode terbaru aktif
sudo systemctl restart ayo-sync

# 2) baca /etc/ayo-sync/env sendiri, lalu uji update no-op + baca balik
sudo /opt/ayo-sync/.venv/bin/python \
  /opt/ayo-sync/scripts/verify_fields_sandbox.py

# 3) sekaligus uji create dengan dua gambar (meninggalkan lapangan uji)
sudo /opt/ayo-sync/.venv/bin/python \
  /opt/ayo-sync/scripts/verify_fields_sandbox.py --create
```

Skrip menolak berjalan bila `AYO_ENV` bukan `sandbox`, tidak pernah mencetak
`AYO_API_KEY`/token, dan berhenti dengan `HASIL: GAGAL` bila ada perubahan tak
terduga.

### Status uji tulis booking sandbox (4 Des 2026)

Dikonfirmasi **pemilik** (bukan hasil pengujian agen):

- Penjadwalan sesi coaching dari Dashboard berhasil membuat reservasi lewat
  Open API sandbox (`create-reservation`), dan reservasi itu tampil di AVM
  sandbox (`https://avm-sandbox.ayodev.xyz/`).
- `booking_id` di Dashboard **sama** dengan yang terlihat di AVM sandbox.
  Artinya Open API sandbox dan AVM sandbox memakai data yang sama di sandbox —
  bukan dua kumpulan data terpisah.
- Nama pemesan yang dikirim = **nama peserta** (keputusan pemilik), sama dengan
  yang tampil di Dashboard.

Belum diverifikasi dari sisi layanan (menunggu bukti): baris `booking_writes`,
`ayo_sync_log` sukses, dan penyimpanan `order_detail_id` **per slot** di
`coaching_sesi_slot`. Tanpa bukti per slot, cancel/reschedule per slot belum
boleh dianggap siap. Tulis **production** belum diuji dan tetap menunggu
kredensial + persetujuan pemilik.

## Aturan yang tidak boleh dilanggar

- Rahasia tidak pernah masuk git/log/chat/laporan. Jangan mencetak URL AYO lengkap.
- Jangan menghapus data booking; jangan `DROP`/`DELETE` massal tanpa cadangan.
- Respons AYO yang tidak valid tidak boleh membuat data dihapus/ditandai hilang.
- Hanya port 22/80/443 terbuka; aplikasi bind ke `127.0.0.1`.
- Uji dengan mock (`tests/mock_ayo.py`), bukan AYO asli, kecuali diminta pemilik.
- Tulis ke AYO **hanya** lewat jalur resmi: data lapangan via AVM
  (`venue-owner/venue-field`, mati secara bawaan) dan booking via Open API
  (`create-reservation`/`cancel-reservation`, mati secara bawaan). Booking tidak
  boleh ditulis lewat endpoint internal/AVM. Tulis production menunggu
  persetujuan pemilik (OD-12 dan kredensial Open API production).

## Catatan kapasitas

Uji lokal 30 hari × 6 lapangan × 17 slot (3.060 booking), 1 vCPU:
`/schedule` (30 hari, ±1,1 MB) ±60 ms; endpoint lain < 15 ms. `/schedule` adalah
endpoint terberat — pertimbangkan filter `field_id`/rentang lebih pendek bila
aplikasi sering memanggilnya.