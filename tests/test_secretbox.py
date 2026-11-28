"""Enkripsi kredensial (Langkah 2a/1a): roundtrip, kunci salah, kunci hilang."""

from __future__ import annotations

import os

import pytest

from app import secretbox


def _write_key(path, material: str) -> None:
    path.write_text(material, encoding="utf-8")
    os.chmod(path, 0o600)


def test_roundtrip_hides_plaintext(tmp_path):
    key = tmp_path / "master.key"
    _write_key(key, secretbox.generate_master_key())

    token = secretbox.encrypt_secret("mobile-token-rahasia", key_path=key)

    assert "mobile-token-rahasia" not in token
    assert secretbox.decrypt_secret(token, key_path=key) == "mobile-token-rahasia"


def test_nonce_makes_ciphertext_differ(tmp_path):
    key = tmp_path / "master.key"
    _write_key(key, secretbox.generate_master_key())

    first = secretbox.encrypt_secret("sama", key_path=key)
    second = secretbox.encrypt_secret("sama", key_path=key)

    assert first != second


def test_wrong_key_fails(tmp_path):
    key_one = tmp_path / "one.key"
    key_two = tmp_path / "two.key"
    _write_key(key_one, secretbox.generate_master_key())
    _write_key(key_two, secretbox.generate_master_key())

    token = secretbox.encrypt_secret("rahasia", key_path=key_one)

    with pytest.raises(secretbox.SecretError):
        secretbox.decrypt_secret(token, key_path=key_two)


def test_missing_key_fails(tmp_path):
    with pytest.raises(secretbox.SecretError):
        secretbox.encrypt_secret("x", key_path=tmp_path / "tidak-ada.key")


def test_short_key_rejected(tmp_path):
    key = tmp_path / "short.key"
    _write_key(key, "terlalu-pendek")
    with pytest.raises(secretbox.SecretError):
        secretbox.encrypt_secret("x", key_path=key)


def test_is_configured(tmp_path):
    key = tmp_path / "master.key"
    assert secretbox.is_configured(key) is False
    _write_key(key, secretbox.generate_master_key())
    assert secretbox.is_configured(key) is True


def test_openssl_style_hex_key_accepted(tmp_path):
    # Materi acak apa pun >= 32 byte boleh; kunci Fernet diturunkan via SHA-256.
    key = tmp_path / "openssl.key"
    _write_key(key, "ab" * 32)
    token = secretbox.encrypt_secret("nilai", key_path=key)
    assert secretbox.decrypt_secret(token, key_path=key) == "nilai"


def test_init_creates_600_and_never_overwrites(tmp_path):
    key = tmp_path / "master.key"

    created = secretbox.init_master_key(key)

    assert created == key
    assert key.stat().st_mode & 0o777 == 0o600
    assert secretbox.is_configured(key) is True
    first = key.read_text(encoding="utf-8")

    with pytest.raises(secretbox.SecretError):
        secretbox.init_master_key(key)
    assert key.read_text(encoding="utf-8") == first


def test_cli_init_and_check_never_prints_key(tmp_path, capsys):
    key = tmp_path / "master.key"

    assert secretbox.main(["--init", str(key)]) == 0
    out = capsys.readouterr().out
    assert "OK" in out
    assert key.read_text(encoding="utf-8").strip() not in out

    assert secretbox.main(["--check", str(key)]) == 0
    assert secretbox.main(["--check", str(tmp_path / "tidak-ada")]) == 1
    assert secretbox.main([]) == 2