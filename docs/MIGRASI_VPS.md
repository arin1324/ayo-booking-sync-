# Migrasi VPS AYO Booking Sync

Runbook memindahkan layanan dari VPS lama ke VPS baru. **Tanpa rahasia di dokumen ini.**
Pemilik menjalankan perintah `sudo`; agen tidak menjalankan perintah berhak istimewa.

Status: migrasi **selesai 12 Desember 2026**. Layanan sekarang berjalan di
`191.222.33.85`; VPS lama `202.155.16.141` disimpan mati (layanan `ayo-sync`
nonaktif, Caddy tetap hidup) sebagai rollback sampai pemilik menyatakan aman.

Placeholder yang diganti saat menjalankan:

| Placeholder | Arti |
|---|---|
| `VPS_LAMA` | IP/host VPS sekarang (`191.222.33.85`; saat migrasi 12 Des 2026: `202.155.16.141`) |
| `VPS_BARU` | IP/host VPS baru |
| `USER_SSH` | user SSH pemilik di kedua VPS |

Prinsip wajib:

1. **Jangan pernah dua instance scheduler aktif bersamaan.** Dua instance akan
   memanggil AYO dua kali dan database lokal bisa bercabang. VPS lama harus
   berhenti sebelum VPS baru dijalankan.
2. **Database dan `master.key` adalah satu paket.** Tanpa `master.key`,
   kredensial tenant yang terenkripsi di database tidak dapat dibuka.
3. **Rahasia tidak lewat chat.** Transfer hanya lewat SSH/rsync, lalu hapus
   salinan sementara.
4. **Downtime direncanakan.** Dengan TTL DNS 300 detik, perkirakan 5–15 menit.
   Jangan melakukan penulisan dari dashboard selama jendela migrasi.

---

## 0. Inventaris di VPS lama (baca saja)

```bash
sudo ls -la /etc/ayo-sync
sudo ls -la /var/lib/ayo-sync
sudo du -h /var/lib/ayo-sync/*.db
sudo df -h /var/lib/ayo-sync
systemctl status ayo-sync caddy --no-pager

# Hanya nama variabel + path/mode, bukan rahasia:
sudo grep -E '^(AYO_ENV|AYO_DB_PATH|AYO_SERVE_DB_PATH|AYO_PRODUCTION_DB_PATH|AYO_AVM_DB_PATH|AYO_MASTER_KEY_FILE|AYO_TOKEN_FILE|AYO_AVM_TOKEN_FILE|AYO_CUSTOMER_TOKEN_FILE|AYO_CUSTOMER_SIGNATURE_KEY_FILE|BIND_HOST|BIND_PORT)=' /etc/ayo-sync/env
```

Catat berkas yang ada dan path yang **ditimpa** dari bawaan. Yang biasanya wajib ikut:

| Item | Lokasi |
|---|---|
| Kode | `/opt/ayo-sync` |
| Database produksi | `/var/lib/ayo-sync/bookings.db` |
| Database sandbox (bila ada) | `/var/lib/ayo-sync/sandbox.db` |
| Konfigurasi + kunci API | `/etc/ayo-sync/env` |
| Token kalender/AVM production | `/etc/ayo-sync/mobile_token` |
| Token AVM sandbox (bila ada) | `/etc/ayo-sync/avm_mobile_token.sandbox` |
| Kunci signature pelanggan (bila ada) | `/etc/ayo-sync/customer_private_key` |
| Master key kredensial tenant (bila ada) | `/etc/ayo-sync/master.key` |
| Unit systemd | `/etc/systemd/system/ayo-sync.service` |
| Caddyfile | `/etc/caddy/Caddyfile` |
| Cron backup | `/etc/cron.d/ayo-sync-backup` |
| Berkas `.env` dev/CLI (bila dipakai) | `/opt/ayo-sync/.env*` |

> **Jangan** menjalankan `cat` pada berkas rahasia. Cukup `ls -la` untuk melihat
> nama dan izin berkas.

---

## 1. Persiapan (H-1, sebelum jendela migrasi)

### 1.1 Pastikan kode aman

```bash
cd /opt/ayo-sync
git status
git log --oneline -3
```

Per 11 Desember 2026 semua perubahan dokumen sudah di-commit dan di-push ke
GitHub. Jika nanti ada perubahan baru, commit + push dulu agar VPS baru bisa
mengambil kode yang sama; alternatifnya rsync seluruh direktori kerja.

### 1.2 Backup awal database (boleh saat layanan jalan)

```bash
sudo install -d -m 700 -o ayo -g ayo /var/backups/ayo-sync
sudo -u ayo sqlite3 /var/lib/ayo-sync/bookings.db \
  ".backup '/var/backups/ayo-sync/migrasi-bookings.db'"
sudo -u ayo sqlite3 /var/lib/ayo-sync/sandbox.db \
  ".backup '/var/backups/ayo-sync/migrasi-sandbox.db'" 2>/dev/null || true
sudo sqlite3 /var/backups/ayo-sync/migrasi-bookings.db 'PRAGMA integrity_check;'
```

Hasil `integrity_check` harus `ok`. Backup ini untuk uji coba, bukan backup final.

### 1.3 Turunkan TTL DNS

Di Cloudflare, ubah TTL record `A api` menjadi **60 detik** (atau paling lama
300 detik). Tunggu minimal satu kali TTL lama sebelum jendela migrasi agar
resolver lama tidak menahan IP lama terlalu lama.

Pastikan record hanya **A** (dan **AAAA** bila VPS baru punya IPv6). Hapus AAAA
lama bila VPS baru tidak memakai IPv6.

### 1.4 Siapkan VPS baru

Spesifikasi minimum sama: Ubuntu 24.04, 1 vCPU, 1 GB RAM, Python 3.12.

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv sqlite3 rsync ufw curl
sudo apt install -y caddy
```

Bila `caddy` tidak tersedia di repo Ubuntu, pakai repo resmi Caddy:

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
  | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
  | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

Buat user dan direktori:

```bash
sudo useradd --system --user-group --home-dir /opt/ayo-sync \
  --shell /usr/sbin/nologin ayo
sudo mkdir -p /opt/ayo-sync /var/lib/ayo-sync /etc/ayo-sync /var/backups/ayo-sync
sudo chown ayo:ayo /opt/ayo-sync /var/lib/ayo-sync /var/backups/ayo-sync
sudo chown root:ayo /etc/ayo-sync
sudo chmod 750 /etc/ayo-sync
sudo chmod 700 /var/lib/ayo-sync /var/backups/ayo-sync
```

### 1.5 Salin kode (belum termasuk data/rahasia)

Dari VPS baru, tarik kode dari VPS lama:

```bash
sudo rsync -a \
  --exclude '.venv' --exclude '.git' --exclude '__pycache__' \
  --exclude '.env*' --exclude '*.db*' \
  root@VPS_LAMA:/opt/ayo-sync/ /opt/ayo-sync/
sudo chown -R ayo:ayo /opt/ayo-sync
```

Alternatif: clone dari GitHub (repo privat; pasang deploy key baru di VPS baru).
Clone tidak membawa perubahan dokumen yang belum di-commit.

Buat virtualenv dan jalankan test **tanpa memanggil AYO**:

```bash
sudo -u ayo python3 -m venv /opt/ayo-sync/.venv
sudo -u ayo /opt/ayo-sync/.venv/bin/pip install --upgrade pip
sudo -u ayo /opt/ayo-sync/.venv/bin/pip install -r /opt/ayo-sync/requirements.txt
sudo -u ayo sh -c 'cd /opt/ayo-sync && .venv/bin/python -m pytest -q'
```

Semua test harus lulus sebelum lanjut.

Salin berkas `.env*` hanya bila CLI di server masih dipakai (bukan untuk systemd):

```bash
sudo rsync -a root@VPS_LAMA:/opt/ayo-sync/.env /opt/ayo-sync/ 2>/dev/null || true
sudo rsync -a root@VPS_LAMA:/opt/ayo-sync/.env.production /opt/ayo-sync/ 2>/dev/null || true
sudo rsync -a root@VPS_LAMA:/opt/ayo-sync/.env.sandbox /opt/ayo-sync/ 2>/dev/null || true
sudo chown ayo:ayo /opt/ayo-sync/.env*
sudo chmod 600 /opt/ayo-sync/.env*
```

### 1.6 Pasang unit, Caddyfile, dan cron (jangan start Caddy dulu)

```bash
sudo install -m 644 -o root -g root \
  /opt/ayo-sync/deploy/ayo-sync.service /etc/systemd/system/ayo-sync.service
sudo install -m 644 -o root -g root \
  /opt/ayo-sync/deploy/Caddyfile /etc/caddy/Caddyfile
sudo install -m 644 -o root -g root \
  /opt/ayo-sync/deploy/ayo-sync-backup.cron /etc/cron.d/ayo-sync-backup
sudo systemctl daemon-reload
```

Caddy **belum dijalankan** karena DNS masih mengarah ke VPS lama; sertifikat
baru akan dibuat setelah DNS pindah.

---

## 2. Jendela migrasi (cutover)

Perkiraan 5–15 menit. Minta dashboard berhenti melakukan penulisan.

### 2.1 Hentikan VPS lama

```bash
sudo systemctl disable --now ayo-sync
systemctl is-active ayo-sync
```

Caddy lama boleh tetap hidup (berguna untuk rollback), tetapi layanan API-nya
mati sehingga tidak ada dua scheduler.

### 2.2 Backup final (layanan sudah berhenti)

```bash
sudo -u ayo sqlite3 /var/lib/ayo-sync/bookings.db \
  ".backup '/var/backups/ayo-sync/migrasi-bookings.db'"
sudo -u ayo sqlite3 /var/lib/ayo-sync/sandbox.db \
  ".backup '/var/backups/ayo-sync/migrasi-sandbox.db'" 2>/dev/null || true
sudo sqlite3 /var/backups/ayo-sync/migrasi-bookings.db 'PRAGMA integrity_check;'
```

### 2.3 Pindahkan database dan rahasia

Dari VPS baru:

```bash
sudo install -d -m 700 /root/migrasi
sudo rsync -a root@VPS_LAMA:/var/backups/ayo-sync/migrasi-bookings.db /root/migrasi/bookings.db
sudo rsync -a root@VPS_LAMA:/var/backups/ayo-sync/migrasi-sandbox.db /root/migrasi/sandbox.db 2>/dev/null || true

# Hanya berkas aktif. JANGAN salin env.bak-*, env.save*, atau *.bak:
# itu salinan lama yang memuat rahasia usang.
sudo rsync -a \
  root@VPS_LAMA:/etc/ayo-sync/env \
  root@VPS_LAMA:/etc/ayo-sync/mobile_token \
  root@VPS_LAMA:/etc/ayo-sync/master.key \
  /etc/ayo-sync/
sudo rsync -a root@VPS_LAMA:/etc/ayo-sync/avm_mobile_token.sandbox /etc/ayo-sync/ 2>/dev/null || true
```

Perbaiki kepemilikan dan izin:

```bash
sudo chown root:ayo /etc/ayo-sync
sudo chmod 750 /etc/ayo-sync
sudo find /etc/ayo-sync -type f -exec chown ayo:ayo {} \; -exec chmod 600 {} \;

sudo install -m 640 -o ayo -g ayo /root/migrasi/bookings.db /var/lib/ayo-sync/bookings.db
sudo install -m 640 -o ayo -g ayo /root/migrasi/sandbox.db /var/lib/ayo-sync/sandbox.db 2>/dev/null || true
sudo rm -f /var/lib/ayo-sync/bookings.db-wal /var/lib/ayo-sync/bookings.db-shm
sudo rm -f /var/lib/ayo-sync/sandbox.db-wal /var/lib/ayo-sync/sandbox.db-shm
sudo rm -rf /root/migrasi
```

> `migrasi-*.db` adalah database utuh hasil `.backup`, jadi tidak perlu membawa
> `-wal`/`-shm`. Jangan pernah menyalin `bookings.db` saat layanan masih menulis
> tanpa `.backup`; hasilnya bisa rusak.

### 2.4 Verifikasi data sebelum start

Bandingkan jumlah baris dengan VPS lama (hanya angka, bukan data pribadi):

```bash
sudo -u ayo sqlite3 /var/lib/ayo-sync/bookings.db \
  "PRAGMA integrity_check;
   select 'bookings', count(*) from bookings;
   select 'booking_events', count(*) from booking_events;
   select 'fields', count(*) from fields;
   select 'tenants', count(*) from tenants;"
```

### 2.5 Jalankan layanan baru (tanpa Caddy)

```bash
sudo systemctl enable --now ayo-sync
sleep 5
curl -s http://127.0.0.1:8000/health; echo
sudo journalctl -u ayo-sync -n 40 --no-pager \
  | sed -E 's/(token|key|secret)=[^ ]+/\1=***/gi'
```

Yang harus terlihat:

- banner mode yang benar (`SANDBOX` atau `PRODUCTION`);
- `/health` → `"status":"ok"` dan `"auth_ok":true`;
- di mode sandbox, blok `production_sync` juga `ok`;
- tidak ada error konfigurasi atau database.

Bila `auth_ok:false` / `auth_failed`: token sesi kemungkinan tidak berlaku dari
IP baru. Pemilik mengganti isi `/etc/ayo-sync/mobile_token` (bukan lewat chat),
lalu `sudo systemctl restart ayo-sync`.

### 2.6 Pindahkan DNS

Di Cloudflare, ubah record `A api` dari `VPS_LAMA` ke `VPS_BARU`. TTL 60–300
detik, DNS only (bukan proxy) agar perilaku sama seperti sekarang.

Tunggu sampai mengarah ke IP baru:

```bash
dig +short api.fitcitypadel.com
dig @1.1.1.1 +short api.fitcitypadel.com
dig @8.8.8.8 +short api.fitcitypadel.com
```

### 2.7 Buka firewall dan jalankan Caddy

Jaga sesi SSH tetap terbuka:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status verbose
```

Setelah DNS menunjuk VPS baru:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
sleep 5
curl -s https://api.fitcitypadel.com/health; echo
```

Caddy butuh port 80 dan 443 dari internet untuk menerbitkan sertifikat. Bila
gagal, periksa `journalctl -u caddy -n 50 --no-pager` dan pastikan DNS sudah benar.

### 2.8 Verifikasi end-to-end

```bash
sudo bash /opt/ayo-sync/deploy/smoke-api.sh
sudo bash /opt/ayo-sync/deploy/verify.sh
```

Lalu minta pemilik menguji dari dashboard:

1. `/meta` dan header `X-AYO-Env` sesuai mode;
2. daftar lapangan dan jadwal;
3. ketersediaan satu tanggal;
4. satu penulisan **sandbox** (bila mode sandbox) untuk memastikan kredensial
   tulis masih bekerja.

---

## 3. Setelah migrasi

### 3.1 Uji reboot dan backup

```bash
sudo reboot
# setelah SSH kembali:
systemctl is-enabled ayo-sync caddy
curl -s https://api.fitcitypadel.com/health; echo
sudo -u ayo sqlite3 /var/lib/ayo-sync/bookings.db \
  ".backup '/var/backups/ayo-sync/uji.db'"
ls -l /var/backups/ayo-sync/
ps -o rss= -C uvicorn,caddy | awk '{s+=$1} END {print s/1024 " MB"}'
```

### 3.2 Amankan VPS lama

- Biarkan VPS lama hidup **3–7 hari** untuk rollback.
- `ayo-sync` di VPS lama sudah `disabled`; jangan dihidupkan kembali selama
  VPS baru berjalan.
- Jangan hapus `/var/lib/ayo-sync`, `/etc/ayo-sync`, dan backup di VPS lama
  sampai migrasi dinyatakan stabil.
- Setelah stabil: hapus deploy key VPS lama dari GitHub, lalu matikan VPS lama.

### 3.3 Rapikan dokumentasi

- Perbarui IP VPS di `deploy/README.md` bila masih tercantum.
- Pastikan backup harian benar-benar terbentuk di VPS baru (tunggu 02:15 atau
  jalankan manual).
- Monitoring uptime tetap memakai `https://api.fitcitypadel.com/health`, tidak
  perlu diubah.

---

## 4. Rollback

Rollback hanya aman **sebelum ada penulisan baru** di VPS baru. Setelah ada
penulisan (booking, CRM, lapangan), database bercabang; rollback akan
kehilangan data yang ditulis di VPS baru. Dalam kondisi itu, perbaiki VPS baru
(forward-fix), jangan sekadar memindahkan DNS kembali.

Sebelum ada penulisan:

1. Cloudflare: kembalikan record `A api` ke `VPS_LAMA`.
2. Di VPS lama: `sudo systemctl enable --now ayo-sync`.
3. Tunggu DNS menyebar, lalu `curl -s https://api.fitcitypadel.com/health`.
4. Di VPS baru: `sudo systemctl disable --now ayo-sync caddy` agar tidak ada
   dua scheduler.

---

## 5. Risiko yang harus dipantau

| Risiko | Pencegahan / tindakan |
|---|---|
| `master.key` tertinggal | Selalu salin seluruh `/etc/ayo-sync/` bersama database; uji `/venue-credentials` atau login tenant setelah migrasi |
| Dua instance aktif | VPS lama `disable --now` sebelum VPS baru start |
| Database rusak | Selalu `.backup`, cek `PRAGMA integrity_check`, berhentikan layanan sebelum salin final |
| Token sesi AYO tidak berlaku dari IP baru | Siapkan token baru; ganti berkas, restart, cek `/health` |
| Kredensial Open API ditolak dari IP baru | Bila tulis gagal 401/403, tanyakan ke AYO apakah ada pembatasan IP |
| Sertifikat Caddy gagal | DNS harus benar dan port 80/443 terbuka sebelum Caddy start |
| Penulisan dashboard hilang saat cutover | Hentikan penulisan selama jendela; anti-dobel `source_ref` melindungi retry booking |
| Rollback setelah ada penulisan | Jangan rollback; forward-fix dan pulihkan dari backup VPS baru |
