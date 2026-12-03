# Deploy AYO Booking Sync (M5)

Semua perintah `sudo` dijalankan **oleh pemilik** di sesi SSH. Agen tidak
menjalankan perintah berhak istimewa. Ganti `NAMA_USER_SSH` dengan user SSH Anda
(mis. `fitcitypadel`).

Rujukan endpoint untuk dashboard/aplikasi lain: `docs/API_SERVICE.md`.

## 0. Prasyarat

```bash
dig +short api.fitcitypadel.com          # harus = IP VPS 202.155.16.141
sudo ufw status                          # 22, 80, 443 dibuka; SSH tetap aktif
```

## 1. Kunci API dan konfigurasi (satu berkas, satu saklar)

`deploy/env.example` sengaja **pendek**: hanya setelan yang perlu diisi, tanpa
variabel dobel dan tanpa baris variabel yang dikomentari. Sisanya memakai nilai
bawaan `app/config.py` (daftar lengkap di SPECS §2). Kamu cukup mengisi satu
rahasia (`AYO_API_KEY`); mode bawaannya sudah disiapkan untuk fase uji
(`AYO_ENV=sandbox`). Di mode sandbox, dashboard membaca database sandbox,
sementara sync kalender **produksi** tetap berjalan ke `bookings.db`.

```bash
# 1) salin template ke tempat resmi
sudo install -m 600 -o ayo -g ayo /opt/ayo-sync/deploy/env.example /etc/ayo-sync/env

# 2) buat kunci API acak (jangan lewat chat), lalu tempel
openssl rand -hex 32
sudo nano /etc/ayo-sync/env
#   ganti  AYO_API_KEY=ISI_openssl_rand_hex_32  dengan hasil perintah di atas
#   (biarkan AYO_ENV=sandbox selama tulis lapangan/reservasi masih diuji)

# 3) jalankan
sudo systemctl restart ayo-sync
sudo journalctl -u ayo-sync -n 30 --no-pager | grep -E "\[AYO\]|\[AVM\]"
```

Cek kunci sudah terpasang tanpa menampilkan isinya:

```bash
sudo grep -c '^AYO_API_KEY=.\{32,\}' /etc/ayo-sync/env   # harus 1
```

Bila `openssl` tidak ada: `sudo apt-get install -y openssl` (minta izin pemilik).

## 1a. Berpindah mode: ganti satu baris `AYO_ENV`

`AYO_ENV` menentukan sekaligus host/venue/token lapangan, sumber jadwal, dan
berkas database. **Sync kalender production tetap berjalan di kedua mode.**

| `AYO_ENV` | Sumber tampilan (dashboard) | DB serve | DB sync produksi |
| --- | --- | --- | --- |
| `sandbox` | API AVM sandbox `beta-1.ayodev.xyz`, venue `1330`, `avm_mobile_token.sandbox`, `user_id=321105` | `/var/lib/ayo-sync/sandbox.db` (termasuk tabel `fields`) | `/var/lib/ayo-sync/bookings.db` (tetap disinkron dari produksi) |
| `production` | API AVM produksi `api-new.ayo.co.id`, venue `3749`, token kalender, `user_id=1506075` | `/var/lib/ayo-sync/bookings.db` (termasuk tabel `fields`) | `/var/lib/ayo-sync/bookings.db` |

Istilah: **AVM** = dashboard AYO (sandbox `https://avm-sandbox.ayodev.xyz/`).
Layanan tidak membuka UI itu; layanan memanggil **API AVM** di
`https://beta-1.ayodev.xyz/api/`. **Open API** sandbox ada di
`https://sandbox.ayodev.xyz` dan hanya dipakai untuk tulis booking.

`AYO_DB_PATH` = database **produksi** (tujuan sync). `AYO_SERVE_DB_PATH` =
database yang dibaca dashboard; di sandbox bawaannya `sandbox.db` sehingga
tampilan 100% sandbox. `AYO_PRODUCTION_DB_PATH` = tujuan sync produksi (bawaan
`bookings.db`). Ketiganya opsional untuk ditimpa.

```bash
sudo nano /etc/ayo-sync/env       # ubah AYO_ENV=sandbox <-> AYO_ENV=production
sudo systemctl restart ayo-sync
sudo journalctl -u ayo-sync -n 30 --no-pager | grep -E "\[AYO\]|\[AVM\]"
```

`AYO_DB_PATH`, `AYO_AVM_DB_PATH`, `AYO_AVM_BASE_URL`, `AYO_AVM_VENUE_ID`,
`AYO_AVM_TOKEN_FILE` hanya untuk menimpa (opsional). Daftar variabel lengkap
ada di SPECS §2; prosedur token AVM di `docs/RUNBOOK.md`.

## 1b. Berpindah sandbox ↔ production (tanpa ubah kode)

Penanda tunggal: `AYO_ENV` (`sandbox`|`production`). Seluruh host AYO Open API
diturunkan dari penanda ini di `app/config.py` (lihat SPECS §3.7). Jangan
menulis URL/kunci/token di luar modul konfigurasi.

Berpindah lingkungan berarti mengganti environment, bukan kode:

- **Layanan systemd** membaca `/etc/ayo-sync/env` (tidak membaca `.env`).
  Ubah `AYO_ENV` (dan `AYO_VENUE_CODE`, `AYO_PRIVATE_KEY`, `AYO_API_TOKEN`)
  di berkas itu, lalu `sudo systemctl restart ayo-sync`.
- **Mode dev/CLI** (`python -m app.sync`, `python -m app.ayo_openapi`) membaca
  `.env` dan `.env.<AYO_ENV>` di `/opt/ayo-sync`. Salin `.env.sandbox` ke `.env`,
  lalu isi kredensial sandbox asli **di `.env`**. Presedensi: environment nyata
  > `.env` (aktif) > `.env.<AYO_ENV>` (template).

Jangan commit `.env` dan `.env.production` (sudah ada di `.gitignore`).
`.env.sandbox` dan `.env.production.example` hanya template tanpa nilai asli.
Batasi izin: `chmod 600 .env`.

Saat start, mode aktif selalu dicetak, mis.
`[AYO] Berjalan dalam mode: SANDBOX (base_url=https://sandbox.ayodev.xyz/...)`.

Pengaman: sinkronisasi penuh dan probe Open API saat `AYO_ENV=production`
memerlukan `--confirm-production`.

Validasi signature di sandbox (isi dulu kredensial sandbox asli di `.env`):

```bash
cd /opt/ayo-sync
.venv/bin/python -m app.ayo_openapi --list-fields
.venv/bin/python -m app.ayo_openapi --list-bookings
.venv/bin/python -m app.ayo_openapi --list-bookings --start-date 2026-10-26 --end-date 2026-11-25
```

Catatan: filter `start_date`/`end_date` maksimal **31 hari** per permintaan
(ditolak `error_true` bila lebih). Tanpa filter diperbolehkan, tetapi sandbox
dapat mengembalikan `data: []` bila tidak ada booking.

## 1c. Menandai layanan sebagai production (langkah manual pemilik)

Saat deploy production, tambahkan penanda mode ke environment layanan
(**bukan** ke `.env` dev/CLI):

```bash
sudo nano /etc/ayo-sync/env
# tambahkan satu baris:
AYO_ENV=production
sudo chmod 600 /etc/ayo-sync/env
sudo systemctl restart ayo-sync
```

Jangan menambahkan baris ini otomatis lewat skrip deploy. Penanda ini hanya
memengaruhi banner mode dan pengaman `--confirm-production` untuk Open API;
endpoint kalender lama tetap memakai `AYO_CALENDAR_BASE_URL` (default internal).

## 2. Token AYO (pemilik menulis sendiri, tidak lewat chat)

```bash
sudo install -m 600 -o ayo -g ayo /dev/null /etc/ayo-sync/mobile_token
sudo nano /etc/ayo-sync/mobile_token     # tempel satu baris token, simpan
```

## 3. Layanan systemd

```bash
sudo install -m 644 -o root -g root /opt/ayo-sync/deploy/ayo-sync.service /etc/systemd/system/ayo-sync.service
sudo systemctl daemon-reload
sudo systemctl enable --now ayo-sync
systemctl status ayo-sync --no-pager
journalctl -u ayo-sync -n 50 --no-pager
curl -s http://127.0.0.1:8000/health; echo
```

## 4. Caddy (HTTPS)

```bash
sudo install -m 644 -o root -g root /opt/ayo-sync/deploy/Caddyfile /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
systemctl status caddy --no-pager
curl -s https://api.fitcitypadel.com/health; echo
```

## 4b. Webhook AYO (Notify Booking, masuk)

Webhook mati secara bawaan (`AYO_WEBHOOK_ENABLED=false`) sampai URL
didaftarkan ke AYO dan metode autentikasinya dipastikan (SPECS §7.8).
Dokumen resmi AYO belum mendokumentasikan signature/header webhook.

```bash
# 1) Buat secret acak sendiri (jangan lewat chat). Hasilnya aman untuk URL.
openssl rand -hex 32

# 2) Tambahkan ke environment layanan (bukan .env dev/CLI).
sudo nano /etc/ayo-sync/env
# AYO_WEBHOOK_ENABLED=true
# AYO_WEBHOOK_AUTH=signature          # atau 'path'
# AYO_WEBHOOK_SECRET=<hasil openssl rand -hex 32>
sudo chmod 600 /etc/ayo-sync/env
sudo systemctl restart ayo-sync

# 3) Daftarkan URL ke AYO (sesuai metode autentikasi yang disepakati):
#    mode signature : https://api.fitcitypadel.com/webhooks/ayo/booking
#    mode path      : https://api.fitcitypadel.com/webhooks/ayo/<AYO_WEBHOOK_SECRET>

# 4) Periksa status
curl -s https://api.fitcitypadel.com/health; echo   # blok "webhook"
```

Catatan keamanan:

- Mode `path` memuat secret di URL. Caddyfile mematikan log akses untuk seluruh
  domain (`log { output discard }`; Caddy 2.6 tidak bisa membatasi log per-path,
  dan tanpa direktif ini pun Caddy tidak menulis log akses) dan uvicorn
  meredaksi path rahasia di log akses, tetapi mode `signature` tetap lebih
  disarankan bila AYO mendukungnya.
- Jangan menempelkan `AYO_WEBHOOK_SECRET`, token, atau private key di chat,
  tiket, atau pesan commit.

## 5. Firewall (jaga sesi SSH tetap terbuka)

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status verbose
```

## 6. Backup harian

```bash
sudo install -m 644 -o root -g root /opt/ayo-sync/deploy/ayo-sync-backup.cron /etc/cron.d/ayo-sync-backup
sudo sqlite3 /var/lib/ayo-sync/bookings.db ".backup '/var/backups/ayo-sync/uji.db'" && ls -l /var/backups/ayo-sync/
```

## 7. Verifikasi penerimaan (M5)

```bash
# RAM total (target <= ~200 MB untuk aplikasi + Caddy)
systemctl status ayo-sync --no-pager | grep Memory
ps -o rss= -C uvicorn,caddy | awk '{s+=$1} END {print s/1024 " MB"}'

# Token uji tidak ada di log
journalctl -u ayo-sync --no-pager | grep -c TESTTOKEN123 || true

# Hidup otomatis setelah reboot
sudo reboot
```

Setelah reboot, ulangi `systemctl status ayo-sync` dan
`curl -s https://api.fitcitypadel.com/health`.

## 8. Monitoring uptime eksternal

Tujuan: tahu bila layanan mati/DNS/TLS bermasalah, tanpa bergantung pada VPS itu
sendiri. Rekomendasi: **UptimeRobot** (gratis, monitor HTTP dari luar).

Buat monitor dengan setelan:

- Tipe: **HTTP(s)**.
- URL: `https://api.fitcitypadel.com/health`
- Interval: 5 menit (batas paket gratis).
- **Keyword**: `"status":"ok"` (monitor dianggap gagal bila keyword tidak ada,
  sehingga status `stale`/`auth_failed` ikut terdeteksi).
- Alert: email pemilik.

Tidak ada data pelanggan yang dikirim; hanya status kesehatan.

Alternatif tanpa akun pihak ketiga: cron di server aplikasi pemilik (server
lain) yang menjalankan `curl -fsS https://api.fitcitypadel.com/health` dan
mengirim email/notifikasi bila gagal.

## 9. Remote git privat (backup kode)

Repo saat ini hanya ada di VPS. Agar kode tidak hilang bila disk/VPS rusak:

1. Buat repo **privat** kosong (GitHub/GitLab), jangan inisialisasi README.
2. Tambahkan kunci publik VPS sebagai **Deploy Key** dengan akses **write**:
   ```
   ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICenBUatSW0ENXy+TPx8y/XnlUyuUgS9YhuUiXbN5oZo ayo-sync-vps
   ```
   (kunci privat ada di `~/.ssh/ayo_sync_git`, izin 600; repo sudah diatur
   memakai kunci ini lewat `core.sshCommand`)
3. Dari VPS:
   ```bash
   cd /opt/ayo-sync
   git remote add origin git@github.com:<akun>/<repo>.git
   git push -u origin main
   ```

Jangan commit `.env`, token, atau database. `.gitignore` sudah menutup semuanya.

## Rollback

```bash
cd /opt/ayo-sync && git log --oneline      # pilih commit sebelumnya
git checkout <commit>
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
sudo systemctl restart ayo-sync
```
