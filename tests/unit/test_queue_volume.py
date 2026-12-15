import dataclasses

from features.transmission_queue.domain.volume import QueueLimits, assess, describe
from shared.config_store import Settings

L = QueueLimits(reserve_bytes=10)
MB, GB = 1024 ** 2, 1024 ** 3


def test_levels_follow_share_of_available_space():
    assert (assess(100, 900, L).level, assess(100, 900, L).percent) == ("normal", 10.0)
    assert assess(600, 400, L).level == "aviso"
    assert assess(800, 200, L).level == "alto"
    assert assess(950, 50, L).level == "critico"
    assert all(assess(q, f, L).accepting for q, f in ((100, 900), (950, 50)))


def test_reserve_stops_accepting_and_is_critical():
    r = assess(10, 5, L)
    assert r.accepting is False and r.level == "critico"


def test_empty_queue_on_full_disk_is_still_critical_by_reserve():
    assert assess(0, 0, QueueLimits()).level == "critico"


def test_describe_reads_naturally():
    r = assess(120 * MB, int(5.8 * GB), QueueLimits())
    assert describe(r) == "Cola: 120 MB · 2 % del espacio disponible (5.8 GB libres)"


def test_settings_validate_queue_and_audit_fields():
    assert Settings().errors() == []
    bad = dataclasses.replace(Settings(), queue_warn_pct=80, queue_high_pct=75)
    assert any("niveles de la cola" in e for e in bad.errors())
    assert any("reserva" in e for e in dataclasses.replace(Settings(), queue_reserve_gb=0).errors())
    assert any("comprimir" in e for e in dataclasses.replace(Settings(), audit_compress_days=0).errors())
