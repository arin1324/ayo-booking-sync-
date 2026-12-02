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
- `FetchCoordinator`: lock per tanggal (`asyncio.Lock`) + semaphore global
  `MAX_CONCURRENT_FETCHES = 3` **per koordinator**.
- Indeks DB untuk `bookings (tenant, booking_date, field_id)`, `booking_events
  (tenant, ts)`, dan lainnya.
- Idempotensi tulis booking: `booking_writes` unik `(tenant, source_ref)`.
- Rate limiter API: `API_RATE_LIMIT`/`API_RATE_WINDOW` (bawaan 60/menit per
  kunci), in-memory.
- Threadpool `AYO_API_THREADS` (bawaan 16) untuk pekerjaan SQLite.

## 3. Risiko saat banyak pengguna bersamaan

1. **Batas AYO bisa terlampaui.**
   - Di mode sandbox ada **dua** koordinator (sandbox + produksi), masing-masing
     semaphore 3 → hingga **6** fetch kalender bersamaan.
   - Panggilan **Open API tulis** (`create`/`cancel`/`replace`) **belum**
     dibatasi semaphore global → banyak pengguna bisa memicu banyak request AYO
     sekaligus.
   - AVM (kelola lapangan) juga belum dibatasi.
2. **Balapan slot.** Dua pengguna memesan slot sama: cek bentrok lokal tidak
   atomik dengan panggilan AYO. Keduanya bisa lolos cek lokal; AYO menolak salah
   satu bila AYO menegakkan aturan. Perlu lock per slot agar hanya satu proses
   per slot berjalan di proses ini.
3. **Kontensi tulis SQLite.** Banyak tulis (booking, audit, state) mengantre di
   `db_lock`. Latensi naik saat ramai; `busy_timeout=30s` menahan request.
4. **Banyak cek ketersediaan tanggal berbeda.** Setiap tanggal berbeda dapat
   memicu fetch sendiri; batas global harus dijaga agar total ≤ 3.
5. **Rate limit API.** Dashboard yang polling intensif bisa kena `429`; naikkan
   batas atau koordinasikan interval polling.
6. **Memori/CPU.** 1 vCPU dengan 16 thread: pekerjaan DB singkat aman, tetapi
   jangan menambah pekerjaan CPU berat di event loop.
7. **Multi-worker.** Jangan jalankan lebih dari satu worker uvicorn dengan
   desain kunci in-process ini.

## 4. Rencana peningkatan

### Segera (kecil, aman)
- **Semaphore AYO global (maks 3)** yang dipakai bersama oleh kalender (kedua
  koordinator), Open API tulis, dan AVM.
- **Lock per slot** `(tenant, field_id, date, start, end)` untuk `create` dan
  `replace`, sehingga cek bentrok + panggilan AYO terjadi berurutan per slot.
- **Log/metrik** durasi tunggu kunci dan durasi request untuk memantau antrean.
- Pastikan semua query panas memakai indeks (sudah ada; tinjau bila menambah
  filter baru).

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