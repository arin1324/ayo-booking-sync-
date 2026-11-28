"""Enkripsi rahasia yang dapat dibalik (reversible) dengan master key lokal.

Dipakai untuk menyimpan kredensial per-tenant di database (mis. ``mobile_token``,
``private_key``, ``api_token``, ``webhook_secret``) sehingga nilai aslinya tidak
pernah tersimpan sebagai teks biasa.

Model ancaman (disepakati): master key berada di berkas terpisah
(``/etc/ayo-sync/master.key``, izin ``600``) yang hanya dibaca layanan. Ini
melindungi bila **berkas database** bocor/teralihkan, tetapi **tidak**
melindungi bila penyerang sudah menguasai root server. KMS berada di luar
cakupan.

Format ciphertext: token Fernet (AES-128-CBC + HMAC-SHA256, terautentikasi).
Master key boleh berupa materi acak apa pun minimal 32 byte (mis. keluaran
``openssl rand -hex 32``); kunci Fernet diturunkan dengan SHA-256 sehingga
panjang/format berkas tidak mengikat.

Aturan: nilai rahasia tidak pernah muncul di pesan error atau log.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

DEFAULT_MASTER_KEY_FILE = "/etc/ayo-sync/master.key"
MIN_MASTER_KEY_BYTES = 32


class SecretError(RuntimeError):
    """Master key tidak tersedia/tidak valid, atau ciphertext gagal dibuka."""


def generate_master_key() -> str:
    """Hasilkan materi master key baru (hex 32 byte) untuk ditulis pemilik."""
    return secrets.token_hex(MIN_MASTER_KEY_BYTES)


def _read_material(key_path: str | os.PathLike[str]) -> bytes:
    path = Path(key_path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        raise SecretError(
            f"Master key tidak dapat dibaca dari {path}. "
            "Buat berkas 600 milik user layanan berisi materi acak minimal 32 byte."
        ) from None
    material = raw.strip().encode("utf-8")
    if len(material) < MIN_MASTER_KEY_BYTES:
        raise SecretError(
            f"Master key di {path} terlalu pendek (minimal {MIN_MASTER_KEY_BYTES} byte)."
        )
    return material


def is_configured(key_path: str | os.PathLike[str] = DEFAULT_MASTER_KEY_FILE) -> bool:
    """True bila master key ada dan cukup panjang (tanpa membaca nilainya ke log)."""
    try:
        _read_material(key_path)
    except SecretError:
        return False
    return True


def _fernet(key_path: str | os.PathLike[str]) -> Fernet:
    material = _read_material(key_path)
    derived = hashlib.sha256(material).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(
    plaintext: str, *, key_path: str | os.PathLike[str] = DEFAULT_MASTER_KEY_FILE
) -> str:
    """Enkripsi satu nilai; hasilnya token teks yang aman disimpan di database."""
    return _fernet(key_path).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(
    token: str, *, key_path: str | os.PathLike[str] = DEFAULT_MASTER_KEY_FILE
) -> str:
    """Buka token; gagal dengan :class:`SecretError` bila kunci/salinan salah."""
    try:
        return _fernet(key_path).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, ValueError):
        raise SecretError(
            "Ciphertext tidak dapat dibuka (master key berbeda atau data rusak)."
        ) from None