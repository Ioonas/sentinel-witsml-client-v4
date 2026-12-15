import dataclasses
import gzip
import json
from datetime import datetime, timedelta, timezone

from features.audit.adapters.archive import compress_older_than, read_archives
from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.audit_xml_store import AuditXmlStore
from tests.unit.test_audit import entry

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone(timedelta(hours=-6)))


def at(days_ago, i=0):
    return dataclasses.replace(entry(i), time=(NOW - timedelta(days=days_ago)).isoformat(timespec="seconds"))


def test_old_entries_move_to_monthly_gz_and_recent_stay(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    for e in (at(40, 1), at(10, 2), at(2, 3)):
        log.append(e)
    assert log.compress(7, NOW) == 2
    live = [json.loads(x)["uid"] for x in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert live == ["W3"]
    assert sorted(p.name for p in tmp_path.glob("*.gz")) == ["audit-2026-11.jsonl.gz", "audit-2026-12.jsonl.gz"]
    assert sorted(e.uid for e in log.archived()) == ["W1", "W2"]


def test_repeating_does_not_duplicate_and_appends_to_the_month(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    log.append(at(10, 1))
    log.compress(7, NOW)
    log.compress(7, NOW)
    log.append(at(9, 2))
    log.compress(7, NOW)
    assert sorted(e.uid for e in log.archived()) == ["W1", "W2"]


def test_rotated_files_are_compressed_too_and_corrupt_lines_stay(tmp_path):
    (tmp_path / "audit.jsonl.1").write_text(json.dumps(dataclasses.asdict(at(30, 7))) + "\n", encoding="utf-8")
    (tmp_path / "audit.jsonl").write_text("{no es json\n", encoding="utf-8")
    assert compress_older_than(tmp_path / "audit.jsonl", 7, NOW, "audit") == 1
    assert not (tmp_path / "audit.jsonl.1").exists()
    assert (tmp_path / "audit.jsonl").read_text() == "{no es json\n"


def test_truncated_gz_is_read_as_far_as_possible(tmp_path):
    good = gzip.compress((json.dumps(dataclasses.asdict(at(30, 1))) + "\n").encode())
    (tmp_path / "audit-2026-11.jsonl.gz").write_bytes(good + gzip.compress(b'{"x": 1}\n' * 50)[:-12])
    rows = list(read_archives(tmp_path, "audit"))
    assert rows[0]["uid"] == "W1"


def test_xml_store_finds_archived_errors(tmp_path):
    store = AuditXmlStore(tmp_path / "audit-xml.jsonl")
    store.put("viejo", xml_in="<a/>", options_in="", response="<r/>", error="", time=(NOW - timedelta(days=20)))
    store.put("nuevo", xml_in="<b/>", options_in="", response="", error="", time=NOW)
    assert store.compress(7, NOW) == 1
    assert (tmp_path / "audit-xml-2026-11.jsonl.gz").exists()
    assert store.get("viejo")["xml_in"] == "<a/>" and store.get("nuevo")["xml_in"] == "<b/>"


def test_audit_archive_does_not_pick_up_xml_archives(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    (tmp_path / "audit-xml-2026-11.jsonl.gz").write_bytes(gzip.compress(b'{"id": "x"}\n'))
    assert log.archived() == []
