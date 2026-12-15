from datetime import datetime, timezone

import httpx
import pytest

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.application.fanout import DestinationSender
from features.wits0_ingestion.application.pipeline import Pipeline
from features.wits0_ingestion.domain.destinations import Destination
from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType, WmlsResult
from tests.unit.fakes import FakeWmls
from tests.unit.test_pipeline import FakeTransport

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)
PROFILE = MappingProfile("p", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(name="A", clock=None):
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    feeder = LogFeeder(port, PROFILE, FeederTarget("W", "B", "L"), DataObjectCap(100, 1000))
    sender = DestinationSender(Destination(name, well="W", wellbore="B", log="L"), feeder, clock=clock or Clock())
    return port, sender


def frame(d):
    return {"0110": str(d), "0113": "1"}


def test_first_send_prepares_the_log_then_sends():
    port, s = make()
    s.on_frame(frame(100), NOW)
    assert s.due() and s.send_once() == 1
    assert "L" in port.objects[ObjectType.LOG]
    snap = s.snapshot()
    assert snap["state"] == "ready" and snap["sent_rows"] == 1 and snap["pending"] == 0
    assert snap["latency_ms"] is not None and snap["name"] == "A"


def test_network_failure_backs_off_and_keeps_rows():
    clock = Clock()
    port, s = make(clock=clock)
    s.on_frame(frame(100), NOW)
    s.send_once()
    s.on_frame(frame(101), NOW)

    def down(*a, **k):
        raise httpx.ConnectError("caído")
    original, port.update_in_store = port.update_in_store, down
    assert s.send_once() == 0
    assert s.state == "waiting" and s.snapshot()["errors"] == 1 and s.feeder.pending == 1
    assert not s.due()
    clock.t += 2.1
    port.update_in_store = original
    assert s.due() and s.send_once() == 1 and s.state == "ready"


def test_rejected_password_stops_until_retry():
    port, s = make()
    s.on_frame(frame(100), NOW)
    calls = []

    def denied(*a, **k):
        calls.append(1)
        raise WmlsHttpError(401, "credenciales rechazadas")
    port.get_from_store = denied
    s.send_once()
    s.clock.t += 3600
    assert s.state == "auth" and not s.due() and len(calls) == 1
    assert "contraseña" in s.snapshot()["message"].lower()
    s.retry()
    assert s.due()


def test_wmls_rejection_stops_with_message():
    port, s = make()
    s.on_frame(frame(100), NOW)
    s.send_once()
    s.on_frame(frame(101), NOW)
    port.fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    s.send_once()
    assert s.state == "data_error" and "-1056" in s.snapshot()["message"] and not s.due()


def test_profile_mismatch_on_prepare_is_a_data_error():
    port, s = make()
    port.objects[ObjectType.LOG]["L"] = ("W", "B")  # existe pero sin las curvas del perfil
    s.on_frame(frame(100), NOW)
    s.send_once()
    assert s.state == "data_error" and "curvas" in s.snapshot()["message"]


def test_paused_destination_ignores_frames():
    _, s = make()
    s.destination.enabled = False
    s.on_frame(frame(100), NOW)
    assert s.feeder.pending == 0 and s.state == "paused" and not s.due()


def test_pipeline_fans_out_and_one_failure_does_not_stop_the_other():
    port_a, a = make("A")
    port_b, b = make("B")

    def down(*a_, **k):
        raise httpx.ConnectError("caído")
    port_b.get_from_store = down
    t = FakeTransport()
    p = Pipeline(t, [a, b])
    p.start()
    t.on_bytes(b"&&\r\n0110100\r\n01131\r\n!!")
    p.dispatch()
    assert a.send_once() == 1 and b.send_once() == 0
    assert a.state == "ready" and b.state == "waiting"
    assert p.senders == [a, b]


def test_pipeline_pump_sends_for_all_senders():
    _, a = make("A")
    _, b = make("B")
    t = FakeTransport()
    p = Pipeline(t, [a, b])
    p.start()
    t.on_bytes(b"&&\r\n0110100\r\n01131\r\n!!")
    assert p.pump() == 2


def test_frames_wait_in_an_inbox_until_the_sender_thread_runs():
    _, s = make()
    s.on_frame(frame(100), NOW)
    s.on_frame(frame(101), NOW)
    assert s.feeder.pending == 0 and s.snapshot()["pending"] == 2  # aún en la bandeja
    assert s.due() and s.send_once() == 2


def test_limits_are_loaded_before_preparing():
    _, s = make()
    loaded = []
    s.before_prepare = lambda: loaded.append(1)
    s.on_frame(frame(100), NOW)
    s.send_once()
    assert loaded == [1]
