import threading
from datetime import datetime, timezone

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.application.pipeline import Pipeline
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.fakes import FakeWmls

PROFILE = MappingProfile("p", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])


class FakeTransport:
    def __init__(self):
        self.started = self.stopped = False

    def start(self, on_bytes, on_status):
        self.on_bytes, self.on_status, self.started = on_bytes, on_status, True
        on_status("connected", "simulado")

    def stop(self):
        self.stopped = True

    @property
    def is_running(self):
        return self.started and not self.stopped


def make(feeder=True):
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    f = LogFeeder(port, PROFILE, FeederTarget("W", "B", "L"), DataObjectCap(100, 1000)) if feeder else None
    if f:
        f.prepare()
    t = FakeTransport()
    events = {"raw": [], "frames": [], "status": []}
    p = Pipeline(t, f, on_raw=events["raw"].append, on_frame=events["frames"].append,
                 on_status=lambda s, d: events["status"].append(s))
    return p, t, port, events


def test_bytes_become_frames_and_reach_the_log():
    p, t, port, ev = make()
    p.start()
    t.on_bytes(b"&&\r\n0110 100\r\n0113 5\r\n!!\r\n&&\r\n0110 101\r\n0113 6\r\n!!")
    assert len(ev["frames"]) == 2 and ev["raw"] and ev["status"] == ["connected"]
    assert p.queued == 2
    assert p.pump() == 2 and p.queued == 0
    assert p.feeder.stats.sent_rows == 2


def test_pipeline_without_feeder_only_monitors():
    p, t, port, ev = make(feeder=False)
    p.start()
    t.on_bytes(b"&&\r\n0110 100\r\n!!")
    assert len(ev["frames"]) == 1 and p.pump() == 0 and p.queued == 0


def test_transport_thread_never_waits_for_network():
    p, t, port, ev = make()
    p.start()
    gate = threading.Event()
    original = port.update_in_store
    port.update_in_store = lambda *a: (gate.wait(2), original(*a))[1]
    t.on_bytes(b"&&\r\n0110 100\r\n!!")
    worker = threading.Thread(target=p.pump)
    worker.start()
    t.on_bytes(b"&&\r\n0110 101\r\n!!")  # llega mientras el envío está bloqueado
    assert len(ev["frames"]) == 2
    gate.set()
    worker.join(3)
    p.pump()
    assert p.feeder.stats.sent_rows == 2


def test_stop_stops_transport():
    p, t, port, ev = make()
    p.start()
    p.stop()
    assert t.stopped
