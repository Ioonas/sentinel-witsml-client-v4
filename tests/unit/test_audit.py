import threading

import httpx
import pytest

from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.auditing_port import AuditingWmlsPort
from features.audit.domain.entry import AuditEntry, summarize_xml
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType, WmlsResult
from tests.unit.fakes import FakeWmls


def entry(i=0, code=1):
    return AuditEntry(time="2026-12-14T18:00:00-06:00", operation="AddToStore", object_type="well",
                      uid_well="", uid_wellbore="", uid=f"W{i}", code=code, message="", detail="", duration_ms=5,
                      server="https://x")


def test_log_appends_and_reads_back_newest_first(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    for i in range(3):
        log.append(entry(i))
    assert [e.uid for e in log.recent()] == ["W2", "W1", "W0"]
    assert [e.uid for e in AuditLog(tmp_path / "audit.jsonl").recent()] == ["W2", "W1", "W0"]  # persiste


def test_log_rotates_when_too_big(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl", max_bytes=600, keep=2)
    for i in range(20):
        log.append(entry(i))
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == ["audit.jsonl", "audit.jsonl.1", "audit.jsonl.2"]
    assert log.recent()[0].uid == "W19"


def test_log_is_thread_safe(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    threads = [threading.Thread(target=lambda k=k: [log.append(entry(k * 100 + i)) for i in range(50)])
               for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(log.recent(limit=1000)) == 200
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 200


def test_corrupt_lines_are_skipped(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.append(entry(1))
    with path.open("a", encoding="utf-8") as f:
        f.write("{roto\n")
    log.append(entry(2))
    assert [e.uid for e in AuditLog(path).recent()] == ["W2", "W1"]


def test_summarize_xml_extracts_uids_and_counts():
    xml = o.log_append_xml("W", "B", "L", ["MD", "ROP"], ["m", "m/h"], [["1", "2"], ["2", "3"]])
    s = summarize_xml(ObjectType.LOG, xml)
    assert (s.uid_well, s.uid_wellbore, s.uid, s.detail) == ("W", "B", "L", "2 filas")
    st = o.trajectory_stations_update_xml("W", "B", "T", [o.TrajectoryStation("S1", 1.0)])
    assert summarize_xml(ObjectType.TRAJECTORY, st).detail == "1 estación"
    assert summarize_xml(ObjectType.LOG, o.log_curve_delete_xml("W", "B", "L", "ROP")).detail == "curva ROP"


def test_auditing_port_records_writes_but_not_reads(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    inner = FakeWmls()
    port = AuditingWmlsPort(inner, log, server="https://srv/witsml")
    port.add_to_store(ObjectType.WELL, o.well_xml("W1", "Pozo"))
    port.get_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL))
    inner.fail_next["update"] = WmlsResult(-433, "no existe")
    r = port.update_in_store(ObjectType.WELL, o.well_xml("W9", "x"))
    assert r.result.code == -433  # la respuesta pasa intacta
    port.delete_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid="W1"))
    rows = log.recent()
    assert [(e.operation, e.uid, e.code) for e in rows] == [
        ("DeleteFromStore", "W1", 1), ("UpdateInStore", "W9", -433), ("AddToStore", "W1", 1)]
    assert rows[1].message == "no existe" and rows[0].server == "https://srv/witsml"


def test_auditing_port_records_network_failures_and_reraises(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")

    class Broken(FakeWmls):
        def add_to_store(self, *a, **k):
            raise httpx.ConnectTimeout("sin red")

    port = AuditingWmlsPort(Broken(), log, server="s")
    with pytest.raises(httpx.ConnectTimeout):
        port.add_to_store(ObjectType.WELL, o.well_xml("W1", "Pozo"))
    e = log.recent()[0]
    assert e.code == 0 and "ConnectTimeout" in e.message


def test_auditing_port_forwards_other_attributes(tmp_path):
    inner = FakeWmls()
    inner.custom = 7
    assert AuditingWmlsPort(inner, AuditLog(tmp_path / "a.jsonl"), server="s").custom == 7


def test_listeners_are_notified(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    seen = []
    log.subscribe(seen.append)
    log.append(entry(1))
    assert seen[0].uid == "W1"
