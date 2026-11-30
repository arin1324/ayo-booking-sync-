# Rancangan Fitur CRM Pelanggan — Fit City

**Dokumen Final — Breakdown Fitur, Fungsi, Tujuan, dan Contoh Wireframe**

---

# 1. Gambaran Umum

## 1.1 Tujuan CRM

CRM (Customer Relationship Management) merupakan fitur untuk membantu pengelola Fit City memahami, mengelola, dan menjaga hubungan dengan pelanggan.

CRM tidak hanya berfungsi sebagai tempat menyimpan nama dan nomor telepon pelanggan. Data pemesanan, kunjungan, durasi bermain, dan transaksi perlu diolah menjadi informasi yang dapat membantu pengelola mengambil keputusan.

Melalui fitur ini, pengelola diharapkan dapat mengetahui:

- Siapa saja pelanggan Fit City?
- Seberapa sering mereka datang bermain?
- Berapa lama mereka menggunakan lapangan setiap kali datang?
- Siapa yang paling banyak menghabiskan waktu bermain?
- Siapa yang biasanya rutin datang tetapi sekarang mulai jarang?
- Siapa yang memiliki nilai transaksi tinggi?
- Siapa yang perlu dihubungi agar kembali bermain?
- Kelompok pelanggan mana yang memberikan kontribusi terbesar bagi bisnis?

**Tujuan akhirnya adalah membantu Fit City mempertahankan pelanggan lama, meningkatkan frekuensi kunjungan, dan mendorong pertumbuhan pendapatan.**

## 1.2 Ruang Lingkup

Rancangan CRM ini memiliki batasan:

1. Data pelanggan hanya berasal dari venue Fit City yang sedang dikelola.
2. Tidak mengakses atau menggabungkan data pelanggan dari venue lain.
3. Analisis berdasarkan data pemesanan, kunjungan, durasi bermain, transaksi, dan coaching yang tersedia.
4. Fitur komunikasi digunakan untuk membantu pengelola melakukan tindak lanjut kepada pelanggan.
5. Informasi yang belum tersedia di API atau database tidak boleh ditampilkan seolah-olah sudah diketahui sistem.

---

# 2. Susunan Menu CRM

Menu CRM yang disarankan:

1. Ringkasan Pelanggan
2. Daftar Pelanggan
3. Analisis Kebiasaan Bermain
4. Kelompok Pelanggan
5. Pelanggan yang Perlu Dihubungi
6. Aktivitas dan Kampanye

Profil pelanggan dapat dibuka dari Daftar Pelanggan maupun dari hasil analisis lainnya.

Fitur Tanya AI dapat digunakan untuk menganalisis data CRM tanpa harus membuat terlalu banyak menu tambahan.

---

# 3. Breakdown Fitur

## A. Ringkasan Pelanggan

### Tujuan

Memberikan gambaran umum mengenai kondisi dan perkembangan pelanggan Fit City dalam periode tertentu.

Pengelola dapat mengetahui apakah jumlah pelanggan bertambah, apakah pelanggan lama masih aktif, dan bagaimana perkembangan aktivitas bermain mereka.

### Informasi yang ditampilkan

| Informasi | Fungsi |
|---|---|
| Total pelanggan | Mengetahui jumlah pelanggan yang tercatat |
| Pelanggan baru | Mengetahui jumlah pelanggan yang baru pertama kali tercatat |
| Pelanggan aktif | Mengetahui pelanggan yang melakukan kunjungan dalam periode tertentu |
| Pelanggan kembali | Mengetahui pelanggan yang melakukan kunjungan berulang |
| Pelanggan mulai jarang bermain | Menemukan pelanggan yang frekuensi kunjungannya menurun |
| Total kunjungan | Mengetahui jumlah kunjungan yang terlaksana |
| Total jam bermain | Mengetahui akumulasi durasi penggunaan lapangan oleh pelanggan |
| Rata-rata durasi bermain | Mengetahui rata-rata lama sesi bermain |
| Total transaksi | Mengetahui nilai transaksi pelanggan dalam periode tersebut |

### Filter periode

Pengelola dapat memilih:
- 7 hari terakhir
- 30 hari terakhir
- Bulan ini
- Bulan sebelumnya
- 3 bulan terakhir
- Rentang tanggal sendiri

### Contoh wireframe

```text
RINGKASAN PELANGGAN

Periode: [ 30 Hari Terakhir ▼ ]

+----------------------+----------------------+
| Total Pelanggan      | Pelanggan Baru       |
| 1.250                | 86                   |
+----------------------+----------------------+

+----------------------+----------------------+
| Pelanggan Aktif      | Mulai Jarang Bermain |
| 320                  | 74                   |
+----------------------+----------------------+

+----------------------+----------------------+
| Total Kunjungan      | Total Jam Bermain    |
| 1.450                | 3.480 jam             |
+----------------------+----------------------+

+----------------------+----------------------+
| Rata-rata Durasi     | Total Transaksi      |
| 2,4 jam              | Rp 125.000.000       |
+----------------------+----------------------+

TREN PELANGGAN
[ Grafik perkembangan pelanggan ]

AKTIVITAS BERMAIN
[ Grafik jumlah kunjungan dan jam bermain ]

TEMUAN
- Jumlah pelanggan aktif meningkat.
- Pelanggan yang mulai jarang bermain perlu diperhatikan.
- Total jam bermain mengalami perubahan dibanding periode lalu.
```

*Seluruh angka pada wireframe merupakan contoh, bukan data aktual Fit City.*

---

## B. Daftar Pelanggan

### Tujuan

Menjadi pusat data pelanggan Fit City yang memudahkan pengelola mencari, melihat, dan mengelompokkan pelanggan.

### Informasi pada daftar

| Informasi | Keterangan |
|---|---|
| Nama pelanggan | Nama yang tercatat |
| Nomor WhatsApp | Nomor kontak jika tersedia |
| Terakhir bermain | Tanggal kunjungan terakhir |
| Total kunjungan | Jumlah kunjungan dalam periode terpilih |
| Total jam bermain | Akumulasi durasi bermain |
| Total transaksi | Nilai transaksi pelanggan |
| Status pelanggan | Kondisi aktivitas pelanggan |

### Fungsi yang dibutuhkan

- Pencarian berdasarkan nama atau nomor telepon.
- Filter status pelanggan.
- Filter periode kunjungan.
- Filter frekuensi bermain.
- Filter total jam bermain.
- Urutkan berdasarkan kunjungan, durasi, atau transaksi.
- Buka profil pelanggan.

### Contoh wireframe

```text
DAFTAR PELANGGAN

Cari pelanggan...
[ Nama atau nomor WhatsApp ]

Filter:
[ Status ▼ ] [ Periode ▼ ] [ Aktivitas ▼ ]

Urutkan:
[ Terakhir bermain ▼ ]

-------------------------------------------------------
Nama             Kunjungan    Jam Bermain    Transaksi
-------------------------------------------------------
Andi Pratama     2 kali       6 jam          Rp 900.000
Budi Santoso     15 kali      15 jam         Rp 2.500.000
Citra Dewi       8 kali       20 jam         Rp 3.200.000
Dewi Anggraini   4 kali       12 jam         Rp 1.400.000
-------------------------------------------------------

Klik nama pelanggan untuk melihat profil lengkap.
```

---

## C. Profil Pelanggan

### Tujuan

Menampilkan informasi dan riwayat aktivitas setiap pelanggan secara lengkap.

Pengelola tidak perlu mencari informasi dari beberapa halaman karena data penting pelanggan dikumpulkan dalam satu tampilan.

### Bagian profil pelanggan

**1. Informasi pelanggan**
- Nama.
- Nomor WhatsApp.
- Tanggal pertama kali tercatat.
- Catatan khusus dari pengelola.

**2. Ringkasan aktivitas**
- Terakhir bermain.
- Total kunjungan.
- Rata-rata kunjungan per bulan.
- Rata-rata durasi setiap sesi.
- Total jam bermain.
- Perubahan aktivitas dibanding periode sebelumnya.

**3. Riwayat pemesanan**
- Tanggal bermain.
- Lapangan yang digunakan.
- Waktu mulai dan selesai.
- Durasi sesi.
- Status pemesanan.

**4. Riwayat transaksi**
- Total transaksi.
- Rata-rata transaksi.
- Riwayat pembayaran.
- Pembelian paket jika tersedia.

**5. Riwayat coaching**
- Paket coaching.
- Sesi yang sudah digunakan.
- Sisa sesi.
- Riwayat jadwal coaching.

**6. Catatan komunikasi**
- Tanggal terakhir dihubungi.
- Tujuan menghubungi.
- Hasil komunikasi.
- Jadwal tindak lanjut berikutnya.

### Contoh wireframe

```text
PROFIL PELANGGAN

Andi Pratama
0812xxxxxxx

Status: Pelanggan Aktif

+----------------------+----------------------+
| Total Kunjungan      | Total Jam Bermain    |
| 18 kali              | 42 jam               |
+----------------------+----------------------+

+----------------------+----------------------+
| Total Transaksi      | Terakhir Bermain     |
| Rp 4.500.000         | 25 Nov 2026          |
+----------------------+----------------------+

KEBIASAAN BERMAIN

Rata-rata kunjungan : 3 kali/bulan
Rata-rata durasi    : 2,3 jam/sesi
Total jam bermain   : 42 jam

[ Grafik aktivitas bermain bulanan ]

RIWAYAT PEMESANAN
[ Daftar riwayat sesi ]

RIWAYAT TRANSAKSI
[ Daftar transaksi ]

RIWAYAT COACHING
[ Daftar coaching ]

CATATAN PENGELOLA
[ Tambahkan catatan ]

[ Hubungi via WhatsApp ]
```

---

## D. Analisis Kebiasaan Bermain Pelanggan

### Tujuan

Mengetahui pola dan kebiasaan bermain pelanggan berdasarkan frekuensi kunjungan, durasi sesi, dan total waktu penggunaan lapangan.

Bagian ini penting karena pelanggan tidak bisa dinilai hanya dari seberapa sering mereka datang.

Contohnya:
- Ada pelanggan yang hanya datang 2 kali sebulan, tetapi setiap bermain selama 3 jam.
- Ada pelanggan yang datang 10–15 kali sebulan, tetapi setiap sesi hanya 1 jam.

Kedua pelanggan tersebut memiliki kebiasaan bermain yang berbeda.

### 1. Parameter analisis

| Parameter | Fungsi |
|---|---|
| Frekuensi kunjungan | Menghitung berapa kali pelanggan datang dalam sebulan |
| Rata-rata durasi sesi | Menghitung rata-rata lama pelanggan bermain setiap kunjungan |
| Total jam bermain | Menghitung akumulasi waktu bermain dalam sebulan |
| Rata-rata jarak kunjungan | Mengetahui jarak waktu antara satu kunjungan dan kunjungan berikutnya |
| Perubahan frekuensi | Membandingkan jumlah kunjungan dengan periode sebelumnya |
| Perubahan durasi | Mengetahui apakah sesi bermain semakin panjang atau pendek |

### 2. Pengelompokan kebiasaan bermain

Pelanggan dikelompokkan berdasarkan dua dimensi utama: frekuensi kunjungan dan durasi bermain.

| Kelompok | Karakteristik |
|---|---|
| Sering datang, sesi panjang | Frekuensi tinggi dan durasi setiap sesi panjang |
| Sering datang, sesi singkat | Sering berkunjung tetapi durasi bermain relatif pendek |
| Jarang datang, sesi panjang | Tidak sering datang tetapi setiap sesi cukup lama |
| Jarang datang, sesi singkat | Frekuensi dan durasi bermain relatif rendah |

Batas kategori sering, jarang, panjang, dan singkat perlu ditentukan berdasarkan pola data historis Fit City. Jangan langsung menetapkan batas yang sama untuk semua venue atau semua periode tanpa evaluasi.

### 3. Contoh perbandingan pelanggan

| Informasi | Pelanggan A | Pelanggan B |
|---|---:|---:|
| Kunjungan per bulan | 2 kali | 15 kali |
| Durasi per sesi | 3 jam | 1 jam |
| Total jam bermain | 6 jam | 15 jam |
| Karakteristik | Jarang, sesi panjang | Sering, sesi singkat |

Dari contoh tersebut:
- Pelanggan A memiliki frekuensi rendah tetapi sesi bermain lebih panjang.
- Pelanggan B lebih sering datang dan memiliki total jam bermain lebih besar.
- Pelanggan B menggunakan lapangan 2,5 kali lebih lama dalam sebulan.

### 4. Contoh wireframe

```text
ANALISIS KEBIASAAN BERMAIN

Periode: [ November 2026 ▼ ]

RINGKASAN

+----------------------+----------------------+
| Rata-rata Kunjungan  | Rata-rata Durasi     |
| 4,2 kali/bulan       | 2,4 jam/sesi         |
+----------------------+----------------------+

+----------------------+----------------------+
| Total Jam Bermain    | Pelanggan Dianalisis |
| 3.480 jam            | 1.250                |
+----------------------+----------------------+

KELOMPOK KEBIASAAN BERMAIN

[ Sering datang, sesi panjang       ]
[ 120 pelanggan                     ]

[ Sering datang, sesi singkat       ]
[ 380 pelanggan                     ]

[ Jarang datang, sesi panjang       ]
[ 210 pelanggan                     ]

[ Jarang datang, sesi singkat       ]
[ 540 pelanggan                     ]

DAFTAR PELANGGAN

Nama             Kunjungan   Durasi/Sesi   Total Jam
Andi             2 kali      3 jam         6 jam
Budi             15 kali     1 jam         15 jam
Citra            8 kali      2,5 jam       20 jam

[ Lihat semua pelanggan ]
```

### 5. Analisis perubahan kebiasaan

Sistem juga perlu membandingkan kebiasaan pelanggan antarperiode.

Contoh temuan:
- Pelanggan yang biasanya datang 12 kali sebulan, sekarang hanya 4 kali.
- Pelanggan yang biasanya bermain 2 jam per sesi, sekarang rata-rata hanya 1 jam.
- Pelanggan yang frekuensi kunjungannya tetap, tetapi total jam bermain meningkat.
- Pelanggan yang sebelumnya jarang datang mulai rutin bermain.

Perubahan seperti ini lebih berguna daripada hanya melihat jumlah kunjungan pada satu bulan.

### 6. Pertanyaan yang bisa dijawab

- Siapa pelanggan yang paling sering bermain bulan ini?
- Siapa pelanggan dengan total jam bermain terbanyak?
- Siapa yang jarang datang tetapi memiliki durasi bermain panjang?
- Siapa yang sering datang tetapi durasi bermainnya pendek?
- Siapa yang mengalami penurunan frekuensi kunjungan?
- Siapa yang durasi bermainnya semakin pendek?
- Pelanggan mana yang mengalami peningkatan aktivitas?
- Berapa rata-rata durasi bermain pelanggan setiap bulan?

---

## E. Kelompok Pelanggan

### Tujuan

Membantu pengelola memahami karakteristik pelanggan dan memudahkan penentuan tindakan yang tepat untuk setiap kelompok.

Pengelompokan tidak hanya berdasarkan frekuensi kunjungan, tetapi juga durasi bermain, nilai transaksi, dan aktivitas pelanggan.

### Kelompok yang disarankan

| Kelompok | Karakteristik |
|---|---|
| Pelanggan Baru | Baru pertama kali melakukan kunjungan |
| Pelanggan Rutin | Memiliki kebiasaan bermain secara berulang |
| Pelanggan Bernilai Tinggi | Memiliki nilai transaksi relatif tinggi |
| Sering Bermain | Frekuensi kunjungan tinggi |
| Sesi Bermain Panjang | Durasi rata-rata sesi tinggi |
| Mulai Jarang Bermain | Frekuensi kunjungan menurun |
| Tidak Aktif | Sudah lama tidak melakukan kunjungan |
| Pelanggan Coaching | Memiliki aktivitas pembelian atau penggunaan coaching |

Satu pelanggan boleh masuk ke beberapa kelompok sekaligus.

Contohnya, seorang pelanggan bisa termasuk Pelanggan Rutin, Bernilai Tinggi, dan Sesi Bermain Panjang.

### Contoh wireframe

```text
KELOMPOK PELANGGAN

+-----------------------------+
| Pelanggan Baru              |
| 86 pelanggan                |
+-----------------------------+

+-----------------------------+
| Pelanggan Rutin             |
| 320 pelanggan               |
+-----------------------------+

+-----------------------------+
| Bernilai Tinggi              |
| 45 pelanggan                |
+-----------------------------+

+-----------------------------+
| Sering Bermain               |
| 380 pelanggan               |
+-----------------------------+

+-----------------------------+
| Sesi Bermain Panjang         |
| 210 pelanggan               |
+-----------------------------+

+-----------------------------+
| Mulai Jarang Bermain         |
| 74 pelanggan                |
+-----------------------------+

Pilih kelompok untuk melihat daftar pelanggan.
```

---

## F. Pelanggan yang Perlu Dihubungi

### Tujuan

Membantu pengelola menemukan pelanggan yang perlu ditindaklanjuti agar memiliki peluang untuk kembali bermain.

Sistem tidak hanya menampilkan daftar pelanggan yang lama tidak datang, tetapi juga memperhatikan perubahan kebiasaan bermain mereka.

### Kondisi yang perlu diperhatikan

1. Pelanggan rutin yang mulai jarang bermain.
2. Pelanggan yang total jam bermainnya menurun.
3. Pelanggan yang durasi sesi bermainnya semakin pendek.
4. Pelanggan baru yang belum kembali melakukan kunjungan.
5. Pelanggan yang sudah lama tidak bermain.
6. Pelanggan yang sebelumnya memiliki aktivitas tinggi tetapi sekarang menurun.

### Informasi yang ditampilkan

- Nama pelanggan.
- Terakhir bermain.
- Kebiasaan bermain sebelumnya.
- Aktivitas saat ini.
- Perubahan yang terjadi.
- Alasan direkomendasikan untuk dihubungi.
- Tombol WhatsApp.
- Status tindak lanjut.

### Contoh wireframe

```text
PELANGGAN YANG PERLU DIHUBUNGI

Prioritas tindak lanjut

------------------------------------------------
Andi Pratama

Terakhir bermain: 25 Oktober 2026

Kebiasaan sebelumnya:
Rata-rata 4 kali bermain/bulan.

Aktivitas sekarang:
Baru 1 kali bermain bulan ini.

Alasan:
Frekuensi bermain mengalami penurunan.

[ Hubungi WhatsApp ]
------------------------------------------------

Budi Santoso

Terakhir bermain: 10 September 2026

Kebiasaan sebelumnya:
Rutin bermain setiap minggu.

Aktivitas sekarang:
Belum ada kunjungan dalam periode ini.

Alasan:
Pelanggan yang sebelumnya rutin sudah lama
tidak melakukan kunjungan.

[ Hubungi WhatsApp ]
------------------------------------------------

Citra Dewi

Terakhir bermain: 20 November 2026

Kebiasaan sebelumnya:
Pelanggan baru.

Aktivitas sekarang:
Belum melakukan kunjungan kedua.

Alasan:
Perlu tindak lanjut untuk mendorong kunjungan berikutnya.

[ Hubungi WhatsApp ]
------------------------------------------------
```

Rekomendasi harus menyertakan alasan dan data pendukung. Sistem tidak boleh menganggap semua pelanggan yang jarang datang sebagai pelanggan yang bermasalah.

---

## G. Aktivitas dan Kampanye Pelanggan

### Tujuan

Membantu pengelola melakukan tindak lanjut kepada pelanggan dan mencatat hasil komunikasi.

Fitur ini menjadi penghubung antara hasil analisis CRM dengan tindakan nyata.

### Fungsi utama

- Membuat daftar pelanggan sasaran.
- Memilih kelompok pelanggan.
- Menyiapkan pesan WhatsApp.
- Mencatat pelanggan yang sudah dihubungi.
- Mencatat respons pelanggan.
- Menjadwalkan tindak lanjut.
- Melihat hasil aktivitas komunikasi.

### Contoh penggunaan

Pengelola ingin menghubungi pelanggan yang biasanya rutin bermain tetapi dalam bulan ini mulai jarang datang.

Langkahnya:
1. Pilih kelompok pelanggan yang mulai jarang bermain.
2. Lihat daftar pelanggan yang direkomendasikan.
3. Pilih pelanggan yang akan dihubungi.
4. Hubungi melalui WhatsApp.
5. Catat hasil komunikasi.
6. Pantau apakah pelanggan kembali melakukan booking.

### Status tindak lanjut

| Status | Keterangan |
|---|---|
| Belum dihubungi | Belum ada komunikasi |
| Sudah dihubungi | Pesan atau komunikasi sudah dilakukan |
| Merespons | Pelanggan memberikan tanggapan |
| Berminat kembali | Pelanggan menyatakan ingin bermain lagi |
| Sudah booking | Pelanggan kembali melakukan pemesanan |
| Tidak berminat | Pelanggan belum tertarik |
| Perlu dihubungi kembali | Membutuhkan tindak lanjut berikutnya |

### Contoh wireframe

```text
AKTIVITAS PELANGGAN

Kampanye: Ajak Pelanggan Kembali

Target:
Pelanggan yang mulai jarang bermain

Jumlah pelanggan: 24

STATUS TINDAK LANJUT

Sudah dihubungi       10
Belum dihubungi       14
Merespons              6
Kembali booking        3

[ Lihat daftar pelanggan ]

[ Buat aktivitas baru ]
```

Pesan WhatsApp sebaiknya dibuka dan dikirim oleh pengelola. Pengiriman otomatis atau massal hanya dilakukan jika integrasi dan persetujuannya memang tersedia.

---

# 4. Integrasi dengan Tanya AI

CRM perlu terhubung dengan fitur Tanya AI yang sudah tersedia di Fit City.

Tujuannya agar pengelola bisa bertanya menggunakan bahasa sehari-hari tanpa harus membuka dan membandingkan banyak laporan.

AI harus mampu memberikan:
- Jawaban langsung.
- Angka pendukung.
- Perbandingan periode jika relevan.
- Penjelasan mengapa temuan tersebut terjadi berdasarkan data.
- Saran tindakan yang bisa dilakukan.

## A. Pertanyaan tentang pelanggan

- Berapa jumlah pelanggan aktif bulan ini?
- Berapa pelanggan baru yang pertama kali bermain bulan ini?
- Siapa pelanggan yang paling sering bermain?
- Siapa 20 pelanggan dengan nilai transaksi tertinggi?
- Siapa pelanggan yang memiliki total jam bermain terbanyak?

## B. Pertanyaan tentang kebiasaan bermain

- Siapa pelanggan yang jarang datang tetapi bermain dalam durasi panjang?
- Siapa pelanggan yang sering datang tetapi durasi bermainnya pendek?
- Kelompok pelanggan mana yang paling banyak menggunakan jam lapangan?
- Berapa rata-rata durasi bermain pelanggan bulan ini?
- Apakah rata-rata durasi bermain meningkat dibanding bulan lalu?
- Siapa pelanggan yang frekuensi bermainnya meningkat?
- Siapa yang mengalami penurunan durasi bermain?

## C. Pertanyaan tentang retensi

- Pelanggan mana yang harus dihubungi kembali?
- Siapa pelanggan rutin yang sekarang mulai jarang bermain?
- Berapa banyak pelanggan yang kembali bermain setelah lama tidak aktif?
- Berapa persentase pelanggan yang melakukan kunjungan berulang?
- Kelompok pelanggan mana yang paling banyak mengalami penurunan aktivitas?

## D. Pertanyaan tentang pendapatan

- Kelompok pelanggan mana yang memberikan kontribusi transaksi terbesar?
- Apakah pelanggan yang sering bermain juga memiliki transaksi lebih tinggi?
- Berapa rata-rata nilai transaksi setiap pelanggan?
- Siapa pelanggan dengan nilai transaksi tertinggi tetapi frekuensi bermain rendah?
- Apakah total jam bermain sejalan dengan nilai transaksi?

AI tidak boleh menyimpulkan bahwa pelanggan yang menggunakan jam lapangan paling banyak pasti menghasilkan pendapatan terbesar. Nilai transaksi dan durasi penggunaan lapangan merupakan dua ukuran yang berbeda dan harus dianalisis secara terpisah.

---

# 5. Alur Penggunaan CRM

Alur utama penggunaan CRM:

```text
DATA PEMESANAN, KUNJUNGAN,
DURASI BERMAIN & TRANSAKSI
             |
             v
       DAFTAR PELANGGAN
             |
             v
       PROFIL PELANGGAN
             |
             v
     ANALISIS KEBIASAAN
          BERMAIN
             |
             v
     KELOMPOK PELANGGAN
             |
             v
   PELANGGAN PERLU DIHUBUNGI
             |
             v
      HUBUNGI PELANGGAN
             |
             v
      CATAT HASILNYA
             |
             v
   PANTAU KUNJUNGAN KEMBALI
             |
             v
      ANALISIS HASIL
```

Alur ini harus terhubung dengan data yang sudah tersedia di sistem Fit City, bukan menjadi sistem pencatatan terpisah.

---

# 6. Indikator Keberhasilan CRM

Keberhasilan CRM tidak hanya diukur dari jumlah pelanggan yang tersimpan, tetapi juga dari perubahan aktivitas pelanggan.

| Indikator | Tujuan |
|---|---|
| Repeat Booking Rate | Mengukur pelanggan yang melakukan pemesanan berulang |
| Customer Retention Rate | Mengukur kemampuan mempertahankan pelanggan |
| Reactivation Rate | Mengukur pelanggan lama yang kembali bermain |
| Rata-rata kunjungan | Mengukur frekuensi bermain pelanggan |
| Rata-rata durasi sesi | Mengukur lama bermain setiap kunjungan |
| Total jam bermain | Mengukur akumulasi waktu penggunaan lapangan |
| Rata-rata transaksi pelanggan | Mengukur nilai transaksi per pelanggan |
| Perubahan aktivitas | Mengetahui peningkatan atau penurunan kebiasaan bermain |

Pengukuran perlu menggunakan periode dan definisi yang konsisten agar perbandingan tidak menyesatkan.

---

# 7. Data yang Perlu Diperiksa Sebelum Pengembangan

Sebelum fitur CRM dikembangkan, periksa terlebih dahulu API dan database Fit City.

Jangan langsung membuat asumsi bahwa seluruh informasi sudah tersedia.

| Data | Kegunaan |
|---|---|
| ID pelanggan | Identitas unik pelanggan |
| Nama pelanggan | Menampilkan identitas |
| Nomor WhatsApp | Sarana komunikasi |
| ID pemesanan | Menghubungkan pelanggan dengan booking |
| Tanggal pemesanan | Mengetahui kapan booking dibuat |
| Tanggal bermain | Menghitung kunjungan sebenarnya |
| Waktu mulai sesi | Menghitung durasi bermain |
| Waktu selesai sesi | Menghitung durasi bermain |
| Status pemesanan | Membedakan booking selesai, batal, dan lainnya |
| ID transaksi | Menghubungkan pemesanan dengan pembayaran |
| Nilai transaksi | Menghitung kontribusi pelanggan |
| Data coaching | Mengetahui aktivitas coaching pelanggan |
| Identitas pemain | Membedakan pemesan dan pemain jika tersedia |

## Hal yang wajib diperhatikan

### 1. Pemesan tidak selalu sama dengan pemain

Satu orang bisa melakukan booking untuk beberapa pemain.

Sistem perlu membedakan:
- Orang yang melakukan pemesanan.
- Orang yang benar-benar bermain.
- Orang yang melakukan pembayaran.

Jangan otomatis menganggap semua pemain dalam satu booking adalah pelanggan yang sama dengan pemesan.

### 2. Satu booking tidak selalu berarti satu kunjungan pelanggan

Satu sesi bisa melibatkan beberapa pemain. Jika data pemain tersedia, sistem harus menghitung kunjungan berdasarkan identitas pemain, bukan hanya jumlah booking.

Jika data pemain tidak tersedia, hasil analisis harus dijelaskan sebagai aktivitas pemesanan, bukan jumlah kunjungan individu yang terverifikasi.

### 3. Durasi bermain harus akurat

Jika waktu mulai dan selesai aktual tersedia, gunakan data tersebut.

Jika hanya tersedia jadwal booking, tampilkan sebagai durasi terjadwal. Jangan menyebutnya durasi aktual.

### 4. Booking batal tidak dihitung sebagai kunjungan

Pemesanan yang dibatalkan tidak boleh masuk dalam perhitungan kunjungan dan jam bermain aktual.

### 5. Identitas pelanggan harus konsisten

Satu pelanggan yang sama tidak boleh dihitung sebagai beberapa pelanggan hanya karena terdapat perbedaan penulisan nama atau nomor kontak.

---

# 8. Prioritas Pengembangan

Pengembangan dapat dilakukan secara bertahap agar fitur utama bisa digunakan lebih dahulu.

| Prioritas | Fitur | Fokus |
|---|---|---|
| P1 | Daftar Pelanggan | Pencarian dan pengelolaan data |
| P1 | Profil Pelanggan | Riwayat dan informasi pelanggan |
| P1 | Ringkasan Pelanggan | Gambaran kondisi pelanggan |
| P1 | Analisis Kebiasaan Bermain | Frekuensi, durasi, dan total jam bermain |
| P2 | Kelompok Pelanggan | Pengelompokan berdasarkan aktivitas |
| P2 | Pelanggan yang Perlu Dihubungi | Menemukan pelanggan yang perlu ditindaklanjuti |
| P2 | Aktivitas dan Kampanye | Mencatat komunikasi dan hasilnya |
| P3 | Analisis AI | Analisis lanjutan dan rekomendasi |

Prioritas ini bukan berarti seluruh data harus dibuat dari awal. Periksa dahulu fitur dan data yang sudah tersedia agar tidak terjadi duplikasi.

---

# 9. Prinsip Desain dan Pengalaman Pengguna

Agar CRM mudah digunakan oleh pengelola Fit City:

1. Gunakan bahasa Indonesia yang natural dan mudah dipahami.
2. Hindari istilah teknis yang tidak dibutuhkan pengelola.
3. Utamakan informasi penting sebelum tabel atau detail yang panjang.
4. Setiap angka harus memiliki keterangan dan periode yang jelas.
5. Grafik harus membantu pengelola memahami perubahan, bukan hanya menjadi hiasan.
6. Setiap temuan analisis sebaiknya memiliki penjelasan dan tindakan yang bisa dilakukan.
7. Gunakan filter periode secara konsisten di seluruh halaman.
8. Sediakan akses menuju profil pelanggan dari setiap daftar atau hasil analisis.
9. Jangan menampilkan data yang belum tersedia atau belum dapat dipastikan.
10. Hindari terlalu banyak menu yang memiliki fungsi serupa.

---

# 10. Rekomendasi Akhir

CRM Fit City sebaiknya dibangun dengan empat kemampuan utama:

**1. Mengenali pelanggan**

Mengetahui siapa pelanggan, riwayat bermain, transaksi, dan aktivitasnya.

**2. Memahami kebiasaan bermain**

Mengetahui seberapa sering pelanggan datang, berapa lama mereka bermain, total jam bermain, serta perubahan kebiasaannya.

**3. Menemukan peluang**

Mengetahui pelanggan yang berpotensi meningkatkan frekuensi bermain, pelanggan yang mulai jarang datang, dan pelanggan yang perlu diperhatikan.

**4. Melakukan tindak lanjut**

Membantu pengelola menghubungi pelanggan, mencatat hasil komunikasi, dan memantau apakah mereka kembali melakukan pemesanan.

**Prinsip utama CRM Fit City: jangan hanya menghitung berapa kali pelanggan datang. Pahami juga berapa lama mereka bermain, bagaimana kebiasaan mereka berubah, dan bagaimana aktivitas tersebut berkontribusi terhadap bisnis venue.**

Dengan demikian, CRM bukan sekadar database pelanggan, melainkan alat bantu pengelola untuk memahami perilaku pelanggan dan meningkatkan aktivitas bisnis Fit City.