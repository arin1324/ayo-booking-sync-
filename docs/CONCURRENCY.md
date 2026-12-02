# Konkurensi dan Skala

Catatan ini menetapkan cara berpikir: setiap perubahan harus mempertimbangkan
**banyak pengguna/permintaan bersamaan**, bukan hanya "berjalan untuk satu
pengguna". Dokumen ini juga mencatat risiko dan rencana peningkatan.

## 1. Batasan yang mengikat

- **SQLite satu penulis.** Mode WAL: banyak pembaca paralel, tetapi penulisan
  diserialkan. Tulis harus singkat; jangan menahan `await` jaringan saat
  memegang kunci tulis.
- **Batas AYO maksimal 3 request bersamaan** (SPECS §5). Berlaku untuk semua
  jalur: kalender, Open API tulis, AVM.
- **Satu proses uvicorn (satu worker).** Semua kunci, semaphore, dan rate
  limiter bersifat in-process. Menambah worker tanpa memindahkan state bersama
  akan merusak asumsi ini.
- **VPS kecil:** 1 vCPU, RAM ketat (~200 MB untuk aplikasi + Caddy). Hindari
  kerja CPU berat di event loop dan jumlah koneksi berlebihan.

## 2. Mekanisme yang sudah ada

- Koneksi SQLite per thread (`db.Database`), `run_blocking` (`asyncio.to_thread`)
  agar event loop tidak terblokir.
- Kunci tulis per DB (`FetchCoordinator.db_lock`): DB serve dan DB sync produksi
  terpisah, jadi tidak saling mengunci.
- `FetchCoordinator`: lock per tanggal (`asyncio.Lock`) + **semaphore global
  bersama** `MAX_CONCURRENT_FETCHES = 3` yang dipakai kedua koordinator, Open API
  tulis (`create`/`cancel`/`replace`), dan AVM (kelola lapangan/sync).
- **Kunci per lapangan+tanggal** `(tenant, field_id, date)` untuk `create` dan
  `replace`. Cakupan per tanggal (bukan per jam) sengaja dipilih agar dua slot
  yang tumpang tindih tetap terserialkan; kunci dipegang sampai penyegaran
  kalender selesai sehingga permintaan berikutnya melihat kondisi terbaru.
- Indeks DB untuk `bookings (tenant, booking_date, field_id)`, `booking_events
  (tenant, ts)`, dan lainnya.
- Idempotensi tulis booking: `booking_writes` unik `(tenant, source_ref)`.
- Rate limiter API: `API_RATE_LIMIT`/`API_RATE_WINDOW` (bawaan 600/menit per
  kunci), in-memory.
- Threadpool `AYO_API_THREADS` (bawaan 16) untuk pekerjaan SQLite.

## 3. Risiko saat banyak pengguna bersamaan

1. **Batas AYO.** Sudah dimitigasi: satu semaphore global (maks 3) dipakai
   kalender (kedua koordinator), Open API tulis, dan AVM. Permintaan keempat
   menunggu, bukan ditolak.
2. **Balapan slot.** Sudah dimitigasi: kunci per `(tenant, field_id, date)`
   menyerialkan cek bentrok + tulis + penyegaran. Di luar proses ini AYO tetap
   menjadi penentu akhir; bila AYO menolak, tidak ada booking ganda.
3. **Kontensi tulis SQLite.** Banyak tulis (booking, audit, state) mengantre di
   `db_lock`. Latensi naik saat ramai; `busy_timeout=30s` menahan request.
4. **Banyak cek ketersediaan tanggal berbeda.** Setiap tanggal berbeda dapat
   memicu fetch sendiri; semaphore global menjaga total ≤ 3, tetapi antrean
   menunggu bisa terasa bila banyak tanggal basi sekaligus.
5. **Rate limit API.** Bawaan 600/menit per kunci; dashboard yang polling
   intensif tetap bisa kena `429`. Koordinasikan interval polling (≥30–60 dtk).
6. **Memori/CPU.** 1 vCPU dengan 16 thread: pekerjaan DB singkat aman, tetapi
   jangan menambah pekerjaan CPU berat di event loop.
7. **Multi-worker.** Jangan jalankan lebih dari satu worker uvicorn dengan
   desain kunci in-process ini.

## 4. Rencana peningkatan

### Sudah selesai
- **Semaphore AYO global (maks 3)** dipakai kalender (kedua koordinator),
  Open API tulis, dan AVM.
- **Kunci per lapangan+tanggal** untuk `create`/`replace`, dipegang sampai
  penyegaran selesai.
- **Log/metrik** durasi request (`X-Response-Time-Ms`, log WARNING ≥1 dtk) dan
  durasi panggilan AYO pada level DEBUG.
- **Batas laju API** dinaikkan ke 600/menit per kunci agar puluhan pengguna
  dashboard tidak saling menghabiskan kuota.

### Menengah
- **Antrean tulis** (single writer) dengan metrik panjang antrean; pertimbangkan
  `busy_timeout` dan WAL checkpoint terjadwal.
- **Uji beban ringan** (mis. 20–50 pengguna simultan: baca jadwal, cek
  ketersediaan, beberapa tulis) dan ukur latensi/error.
- **Batas per pengguna/dashboard** selain rate limit global, agar satu klien
  tidak menghabiskan kuota.

### Jangka panjang (bila pengguna/venue bertambah)
- Pertimbangkan **PostgreSQL** (butuh persetujuan pemilik; RAM 1 GB) atau
  pemisahan layanan baca/tulis.
- Bila memakai multi-worker/multi-instance, pindahkan kunci, semaphore, rate
  limiter, dan idempotensi ke penyimpanan bersama (DB/Redis) — jangan mengandalkan
  state in-process.

## 5. Prinsip untuk perubahan berikutnya

- Setiap endpoint yang memanggil AYO harus melalui pembatas konkurensi global.
- Setiap operasi tulis harus singkat, idempoten, dan tidak menahan kunci saat
  menunggu jaringan.
- Setiap fitur baru harus diuji dengan skenario banyak permintaan bersamaan,
  bukan hanya satu request.
- Jangan menambah worker/paralelisme tanpa meninjau ulang seluruh model kunci.