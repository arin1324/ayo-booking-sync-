"""State sinkronisasi tidak boleh meninggalkan transaksi/lock terbuka."""

from __future__ import annotations

from app import db


def test_set_state_commits_standalone(conn):
    db.set_state(conn, "contoh", "nilai")
    assert conn.in_transaction is False
    assert db.get_state(conn, "contoh") == "nilai"


def test_set_state_releases_write_lock(tmp_path):
    """Setelah set_state, koneksi lain bisa menulis (tidak ``database is locked``)."""

    path = str(tmp_path / "state.db")
    first = db.connect(path)
    db.init_schema(first)
    try:
        db.set_state(first, "a", "1")
        assert first.in_transaction is False

        second = db.connect(path)
        try:
            with second:
                second.execute(
                    "INSERT INTO sync_state (tenant_id, key, value) "
                    "VALUES (1, 'b', '2')"
                )
            assert db.get_state(second, "b") == "2"
        finally:
            second.close()
    finally:
        first.close()


def test_set_state_inside_transaction_defers_commit(conn):
    """Bila pemanggil sudah bertransaksi, set_state tidak commit sendiri."""

    with conn:
        conn.execute(
            "INSERT INTO sync_state (tenant_id, key, value) VALUES (1, 'pre', '0')"
        )
        assert conn.in_transaction is True
        db.set_state(conn, "x", "1")
        assert conn.in_transaction is True
    assert conn.in_transaction is False
    assert db.get_state(conn, "x") == "1"