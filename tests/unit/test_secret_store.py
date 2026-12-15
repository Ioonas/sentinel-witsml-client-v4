import sys

from shared.secret_store import DpapiSecretStore, MemorySecretStore, default_secret_store


def fake_protect(data: bytes) -> bytes:  # simula DPAPI: invertible pero no en claro
    return bytes(b ^ 0x5A for b in data)[::-1]


def fake_unprotect(blob: bytes) -> bytes:
    return bytes(b ^ 0x5A for b in blob[::-1])


def test_memory_round_trip():
    s = MemorySecretStore()
    assert s.get("k") is None
    s.put("k", "secreto")
    assert s.get("k") == "secreto"
    s.delete("k")
    assert s.get("k") is None


def test_dpapi_file_never_holds_plain_text(tmp_path):
    path = tmp_path / "secrets.json"
    s = DpapiSecretStore(path, protect=fake_protect, unprotect=fake_unprotect)
    s.put("https://srv/witsml|svc", "Contraseña-Larga-123")
    assert "Contraseña-Larga-123" not in path.read_text(encoding="utf-8")
    again = DpapiSecretStore(path, protect=fake_protect, unprotect=fake_unprotect)
    assert again.get("https://srv/witsml|svc") == "Contraseña-Larga-123"
    again.delete("https://srv/witsml|svc")
    assert DpapiSecretStore(path, protect=fake_protect, unprotect=fake_unprotect).get("https://srv/witsml|svc") is None


def test_unreadable_entry_is_ignored(tmp_path):
    path = tmp_path / "secrets.json"
    DpapiSecretStore(path, protect=fake_protect, unprotect=fake_unprotect).put("k", "v")

    def broken(_blob):
        raise OSError("otro usuario de Windows")
    assert DpapiSecretStore(path, protect=fake_protect, unprotect=broken).get("k") is None


def test_default_store_by_platform(tmp_path):
    store = default_secret_store(tmp_path)
    expected = DpapiSecretStore if sys.platform == "win32" else MemorySecretStore
    assert isinstance(store, expected)
