from datetime import datetime, timedelta, timezone

import pytest

from features.wits0_recording.adapters.recording_store import RecordingStore
from features.wits0_recording.application.recorder import Recorder

T0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _frames(n, start=T0, code="0108", base=100.0):
    return [(start + timedelta(seconds=i), {code: f"{base + i:.2f}", "0121": "-999.25"},
             f"&&\n{code}{base + i:.2f}\n!!") for i in range(n)]


@pytest.fixture
def store(tmp_path):
    s = RecordingStore(tmp_path / "grabacion.db")
    yield s
    s.close()


def test_append_and_read_in_order(store):
    store.append("Equipo", _frames(3))
    store.append("Equipo", _frames(2, start=T0 + timedelta(seconds=3), base=103))
    got = list(store.frames("Equipo"))
    assert [f["0108"] for _, f in got] == ["100.00", "101.00", "102.00", "103.00", "104.00"]
    assert got[0][0] == T0


def test_sources_are_separate(store):
    store.append("A", _frames(2))
    store.append("B", _frames(1))
    assert store.summary("A").frames == 2
    assert store.summary("B").frames == 1


def test_since_until_filter(store):
    store.append("Equipo", _frames(10))
    got = list(store.frames("Equipo", since=T0 + timedelta(seconds=3), until=T0 + timedelta(seconds=6)))
    assert [t for t, _ in got] == [T0 + timedelta(seconds=s) for s in (3, 4, 5)]
    assert store.count("Equipo", T0 + timedelta(seconds=3), T0 + timedelta(seconds=6)) == 3


def test_summary_counts(store):
    assert store.summary("Equipo").frames == 0
    store.append("Equipo", _frames(4))
    s = store.summary("Equipo")
    assert (s.frames, s.first_at, s.last_at) == (4, T0, T0 + timedelta(seconds=3))
    assert s.bytes > 0


def test_last_frame_accumulates(store):
    store.append("Equipo", [(T0, {"0108": "1"}, ""), (T0 + timedelta(seconds=1), {"0121": "5"}, "")])
    assert store.last_frame("Equipo") == {"0108": "1", "0121": "5"}
    assert store.last_frame("Nadie") == {}


def test_prune_by_days(store):
    store.append("Equipo", _frames(2, start=T0 - timedelta(days=20)))
    store.append("Equipo", _frames(2))
    removed = store.prune(T0, days=14, max_bytes=10 ** 9)
    assert removed == 2
    assert store.summary("Equipo").frames == 2


def test_prune_by_size_drops_oldest_first(store):
    for k in range(5):
        store.append("Equipo", _frames(50, start=T0 + timedelta(hours=k)))
    one = store.total_bytes() // 5
    store.prune(T0, days=365, max_bytes=one * 2 + 1)
    s = store.summary("Equipo")
    assert s.frames == 100
    assert s.first_at == T0 + timedelta(hours=3)


def test_export_raw(store, tmp_path):
    store.append("Equipo", _frames(2))
    out = tmp_path / "x.txt"
    assert store.export_raw("Equipo", out) == 2
    text = out.read_text(encoding="utf-8")
    assert "0108100.00" in text and "2026-12-18T10:00:00" in text


def test_delete_and_rename(store):
    store.append("A", _frames(2))
    store.rename("A", "B")
    assert store.summary("A").frames == 0 and store.summary("B").frames == 2
    store.delete("B")
    assert store.summary("B").frames == 0


def test_recorder_flush_groups_by_source(store):
    rec = Recorder(store)
    rec.add("A", T0, {"0108": "1"}, "raw")
    rec.add("B", T0, {"0108": "2"}, "raw")
    rec.add("A", T0 + timedelta(seconds=1), {"0108": "3"}, "raw")
    assert rec.flush() == 3
    assert rec.flush() == 0
    assert store.summary("A").frames == 2


def test_recorder_disabled_keeps_nothing(store):
    rec = Recorder(store)
    rec.enabled = False
    rec.add("A", T0, {"0108": "1"}, "")
    assert rec.flush() == 0


def test_recorder_disk_error_disables_and_reports(store):
    rec = Recorder(store)

    def boom(*a, **k):
        raise OSError("disco lleno")

    store.append = boom
    rec.add("A", T0, {"0108": "1"}, "")
    assert rec.flush() == 0
    assert "disco lleno" in rec.failed
    rec.add("A", T0, {"0108": "1"}, "")  # no crece en memoria mientras falla
    assert rec.pending == 0


def test_damaged_recording_file_is_set_aside_and_a_new_one_starts(tmp_path):
    path = tmp_path / "grabacion.db"
    path.write_bytes(b"esto no es sqlite" * 50)
    s = RecordingStore(path)
    assert s.recovered_from is not None and s.recovered_from.exists()
    assert s.summary("A").frames == 0
    s.append("A", _frames(1))
    assert s.summary("A").frames == 1
    s.close()


def test_an_unreadable_block_is_skipped(store):
    store.append("A", _frames(2))
    store._db.execute("update blocks set payload=? where id=1", (b"roto",))
    store.append("A", _frames(1, start=T0 + timedelta(seconds=5)))
    assert len(list(store.frames("A"))) == 1 and store.last_frame("A")
