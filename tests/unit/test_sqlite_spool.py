import sqlite3
import threading

from features.transmission_queue.adapters.sqlite_spool import SegmentHeader, SpoolStore

H = SegmentHeader("W", "B", "L", ("TIME", "ROPA"), ("s", "m/h"))
H2 = SegmentHeader("W", "B", "L", ("TIME", "ROPA", "HKLA"), ("s", "m/h", "klbf"))


def rows(a, b):
    return [[f"{i}", f"{i * 0.5}"] for i in range(a, b)]


def test_rows_round_trip_exactly_and_payload_is_gzip(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    s.append("d", H, [["2026-12-15T10:00:00.500Z", "1.0"], ["2026-12-15T10:00:01.500Z", ""]])
    seg = s.pending("d", 100)[0]
    assert seg.rows == [["2026-12-15T10:00:00.500Z", "1.0"], ["2026-12-15T10:00:01.500Z", ""]]
    assert (seg.first_index, seg.last_index, seg.header) == ("2026-12-15T10:00:00.500Z", "2026-12-15T10:00:01.500Z", H)
    blob = sqlite3.connect(tmp_path / "cola.db").execute("select payload from segments").fetchone()[0]
    assert blob[:2] == b"\x1f\x8b"


def test_empty_append_is_ignored(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    assert s.append("d", H, []) == 0 and s.pending("d", 10) == []


def test_pending_keeps_order_does_not_mix_headers_and_respects_max(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    s.append("d", H, rows(0, 5))
    s.append("d", H, rows(5, 10))
    s.append("d", H2, [["10", "1", "2"]])
    s.append("otro", H, rows(0, 3))
    first = s.pending("d", 7)
    assert [seg.first_index for seg in first] == ["0", "5"]  # el segundo cabe parcialmente: se incluye entero
    assert s.pending("d", 3)[0].first_index == "0" and len(s.pending("d", 3)) == 1
    all_h = s.pending("d", 100)
    assert len(all_h) == 2 and all(seg.header == H for seg in all_h)


def test_delete_quarantine_and_summary(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    a = s.append("d", H, rows(0, 5))
    b = s.append("d", H, rows(5, 10))
    s.quarantine([a], "-1056")
    assert [seg.id for seg in s.pending("d", 100)] == [b]
    q = s.summary("d")
    assert (q.rows, q.segments, q.quarantined_rows) == (5, 1, 5) and q.bytes > 0 and q.oldest
    s.delete([b])
    assert s.summary("d").rows == 0


def test_fail_counts_attempts_and_keeps_rows(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    a = s.append("d", H, rows(0, 2))
    s.fail([a], "ConnectError")
    seg = s.pending("d", 10)[0]
    assert (seg.attempts, seg.last_error) == (1, "ConnectError")


def test_replace_rows_rewrites_or_deletes(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    a = s.append("d", H, rows(0, 5))
    s.replace_rows(a, rows(3, 5))
    assert s.pending("d", 10)[0].first_index == "3"
    s.replace_rows(a, [])
    assert s.pending("d", 10) == []


def test_reopen_keeps_everything(tmp_path):
    SpoolStore(tmp_path / "cola.db").append("d", H, rows(0, 30))
    assert SpoolStore(tmp_path / "cola.db").summary("d").rows == 30


def test_unreadable_segment_goes_to_quarantine(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    s.append("d", H, rows(0, 2))
    b = s.append("d", H, rows(2, 4))
    con = sqlite3.connect(tmp_path / "cola.db")
    con.execute("update segments set payload=? where id=(select min(id) from segments)", (b"basura",))
    con.commit()
    con.close()
    assert [seg.id for seg in s.pending("d", 10)] == [b]
    assert s.summary("d").quarantined_rows == 2


def test_discard_and_vacuum(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")
    for i in range(200):
        s.append("d", H, [[str(i), "x" * 2000]])
    big = s.size_bytes()
    assert s.discard("d") == 200
    assert s.vacuum_if_empty() and s.size_bytes() < big


def test_concurrent_appends(tmp_path):
    s = SpoolStore(tmp_path / "cola.db")

    def work(key):
        for i in range(500):
            s.append(key, H, [[str(i), "1"]])
    threads = [threading.Thread(target=work, args=(k,)) for k in ("a", "b")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert s.summary("a").segments == 500 and s.summary("b").segments == 500


def test_damaged_queue_file_is_set_aside_and_a_new_one_starts(tmp_path):
    from features.transmission_queue.adapters.sqlite_spool import SpoolStore
    path = tmp_path / "cola.db"
    path.write_bytes(b"basura" * 100)
    s = SpoolStore(path)
    assert s.recovered_from is not None and s.recovered_from.read_bytes().startswith(b"basura")
    assert s.summary("k").rows == 0
