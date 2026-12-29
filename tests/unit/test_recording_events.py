"""Grabación: mensajes del sistema junto a las tramas, exportación completa en orden de tiempo."""
from datetime import datetime, timedelta, timezone

from features.wits0_recording.adapters.recording_store import RecordingStore

T0 = datetime(2026, 12, 29, 10, 0, 0, tzinfo=timezone.utc)


def _store(tmp_path):
    return RecordingStore(tmp_path / "grabacion.db")


def test_export_full_merges_frames_and_system_lines_in_time_order(tmp_path):
    store = _store(tmp_path)
    store.append("Equipo", [(T0, {"0110": "1"}, "&&\r\n0110 1\r\n!!"),
                            (T0 + timedelta(seconds=2), {"0110": "3"}, "&&\r\n0110 3\r\n!!")])
    store.add_event("Equipo", T0 + timedelta(seconds=1), "ok", "conectado: 10.0.0.5:5000")
    out = tmp_path / "todo.txt"
    n = store.export_full("Equipo", out)
    text = out.read_text(encoding="utf-8")
    assert n == 3
    assert text.index("0110 1") < text.index("conectado: 10.0.0.5:5000") < text.index("0110 3")
    assert "[ok] conectado: 10.0.0.5:5000" in text
    store.close()


def test_events_belong_to_their_source(tmp_path):
    store = _store(tmp_path)
    store.add_event("A", T0, "system", "detenida")
    store.add_event("B", T0, "error", "otra")
    assert [kind for _, kind, _ in store.events("A")] == ["system"]
    store.close()


def test_prune_removes_old_events_with_the_frames(tmp_path):
    store = _store(tmp_path)
    store.add_event("Equipo", T0 - timedelta(days=10), "system", "vieja")
    store.add_event("Equipo", T0, "system", "nueva")
    store.prune(T0 + timedelta(hours=1), days=5, max_bytes=10**12)
    assert [text for _, _, text in store.events("Equipo")] == ["nueva"]
    store.close()


def test_delete_and_rename_carry_events_along(tmp_path):
    store = _store(tmp_path)
    store.add_event("Vieja", T0, "system", "detenida")
    store.rename("Vieja", "Nueva")
    assert [text for _, _, text in store.events("Nueva")] == ["detenida"]
    store.delete("Nueva")
    assert store.events("Nueva") == []
    store.close()
