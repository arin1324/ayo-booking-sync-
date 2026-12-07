# Aturan Wajib untuk Setiap Prompt Agen Dashboard

Blok ini **wajib ditempel di awal setiap prompt** yang dikirim ke agen
dashboard. Tujuannya mencegah dua agen menimpa pekerjaan yang sama dan
memastikan status pekerjaan selalu jelas.

## Blok siap tempel

```markdown
## Aturan wajib (baca sebelum mengubah kode)

1. Cek dulu: `git status --short` dan `git log --oneline -5`. Jika ada
   perubahan belum di-commit yang bukan milik Anda, **berhenti dan laporkan**.
   Jangan `git reset`, `git checkout --`, atau menimpa perubahan orang lain.
2. Tulis daftar file yang akan diubah sebelum mulai. Jangan menyentuh file di
   luar daftar.
3. Satu agen, satu working tree. Jangan mengerjakan dua tugas yang menyentuh
   file sama secara paralel.
4. Kerjakan berurutan; satu commit kecil per tujuan. Jangan mencampur tugas.
5. Jangan mengubah kontrak API, payload, rahasia, `.env`, atau token.
6. Selesai: laporkan file yang berubah, commit hash, perintah test + hasil,
   dan bukti (screenshot/log). Jangan klaim selesai tanpa bukti.
7. Ragu atau menemukan perilaku tak terduga: berhenti dan bertanya; jangan
   menebak.
8. Sebelum commit, jalankan `git diff --cached --name-status`. Commit hanya
   bila isinya persis file tugas. Jika ada file lain ter-stage, **hentikan
   dan laporkan**; jangan commit.
```

## Kenapa aturan ini ada

- Pernah terjadi dua tugas berjalan bersamaan dan menyentuh
  `BuatReservasiForm.tsx`; pemilik tidak tahu perubahan mana yang sudah masuk.
- Agen perlu melaporkan state awal dan daftar file, bukan langsung mengedit.
- Perubahan yang belum di-commit tidak boleh di-reset hanya agar pekerjaan
  terlihat bersih.

## Cara memakai

1. Tempel blok di atas setelah judul prompt.
2. Setelah itu baru bagian konteks/tugas.
3. Jika prompt menyentuh file yang juga disentuh prompt lain, tulis urutan
   pengerjaannya secara eksplisit (mis. “kerjakan setelah prompt X selesai”).
