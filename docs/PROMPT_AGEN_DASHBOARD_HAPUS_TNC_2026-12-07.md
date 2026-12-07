# Prompt Agen Dashboard — Hapus Pengecekan TNC

Dokumen ini **berdiri sendiri**. Tujuannya satu: dashboard **tidak lagi
memeriksa TNC** sebelum membuat payment link.

Latar: TNC venue sudah disetujui. AYO tetap memeriksa TNC saat create. Jadi
dashboard tidak perlu memanggil endpoint TNC dan tidak boleh memblokir create
berdasarkan nilainya.

## Konflik file — wajib dibaca

Pengecekan TNC bisa berada di `BuatReservasiForm.tsx`, dan file itu juga
disentuh prompt **Form UI**.

- **Jangan** menjalankan prompt ini bersamaan dengan prompt Form UI di working
  tree yang sama.
- Urutan yang benar: selesaikan **Form UI** dulu, lalu prompt ini oleh agen
  yang sama; atau gabungkan keduanya dalam satu tugas berurutan.
- Kalau memakai dua agen, pakai worktree/branch terpisah dan merge berurutan,
  bukan bersamaan.

## Yang harus diubah

1. Hapus pemanggilan `GET /payment-links/tnc` dari alur pembuatan payment link.
2. Hapus helper `_pastikan_tnc` (atau nama setara) beserta pemanggilannya.
3. Hapus method klien `payment_link_tnc()` / `tnc()` bila tidak dipakai lagi.
4. Hapus field/tipe TNC dari kontrak internal dan `types.ts` bila ada.
5. Jangan memblokir create karena TNC. Biarkan AYO yang memutuskan.
6. Bila create gagal karena TNC/S&K, tampilkan `error.message` dari layanan
   apa adanya; arahkan operator ke AVM AYO bila perlu.
7. Hapus atau sesuaikan test yang mengharapkan pengecekan TNC.

## Yang tidak boleh diubah

- Jangan mengubah payload create (`amount`/`amounts`, `expired_in`, `confirm`).
- Jangan mengubah endpoint lain.
- Endpoint `GET /payment-links/tnc` **tetap ada di layanan** untuk diagnosis
  manual; hanya dashboard yang tidak memanggilnya.

## Bukti yang diminta

- `grep -R "payment-links/tnc" .` (di repo dashboard) tidak menemukan apa pun
  di kode aplikasi.
- Test suite lulus.
- Satu bukti create link berhasil tanpa ada request TNC (log/test).
