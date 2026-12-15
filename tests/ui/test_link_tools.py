import pytest

pytest.importorskip("PySide6")
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, feed, run, source, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401

FRAME = b"&&\r\n0110 100\r\n0113 5\r\n!!\r\n"


class TalkingTransport:
    def __init__(self, payload):
        self.payload, self.stopped = payload, False

    def start(self, on_bytes, on_status):
        on_status("connected", "simulado")
        for chunk in self.payload:
            on_bytes(chunk)

    def stop(self):
        self.stopped = True


def wait_for(w, results, n=1):
    for _ in range(200):
        spin(w["app"], w["ctrl"], w["wmls"], 1)
        if len(results) >= n:
            return
    raise AssertionError("sin respuesta")


def test_injected_frame_reaches_console_but_not_destinations(world):
    w = world
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    raws, frames = [], []
    w["ctrl"].raw.connect(lambda n, t: raws.append(t))
    w["ctrl"].frame.connect(lambda n, f: frames.append(f))
    w["ctrl"].save_source(source(PRINCIPAL))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["ctrl"].inject_test_frame("Equipo")
    run(w)
    assert frames and "[prueba]" in raws[-1]
    snap = w["ctrl"]._pipelines["Equipo"].senders[0].snapshot()
    assert snap["pending"] == 0 and snap["sent_rows"] == 0  # el log se prepara, pero no recibe la trama de prueba
    assert w["ctrl"]._pipelines["Equipo"].metrics.snapshot()["frames"] == 0


def test_injection_without_running_source_still_feeds_the_console(world):
    w = world
    w["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    frames = []
    w["ctrl"].frame.connect(lambda n, f: frames.append((n, f)))
    w["ctrl"].inject_test_frame("Mon")
    assert frames and frames[0][0] == "Mon" and "0110" in frames[0][1]
    assert w["ctrl"].last_frame("Mon")


def test_link_test_reports_frames(world):
    w = world
    w["ctrl"]._factory = lambda cfg: TalkingTransport([FRAME, FRAME])
    results = []
    w["ctrl"].test_link(SourceConfig("Nueva", TransportKind.TCP_CLIENT, host="10.0.0.5"), results.append, seconds=0.05)
    wait_for(w, results)
    assert results[0].verdict == "ok" and results[0].frames == 2


def test_link_test_refuses_a_port_in_use(world):
    w = world
    w["ctrl"].save_source(SourceConfig("Viva", TransportKind.UDP, port=1153))
    w["ctrl"].start("Viva")
    opened = []
    w["ctrl"]._factory = lambda cfg: opened.append(cfg) or TalkingTransport([])
    results = []
    w["ctrl"].test_link(SourceConfig("Otra", TransportKind.UDP, port=1153), results.append, seconds=0.05)
    wait_for(w, results)
    assert results[0].verdict == "busy" and "Viva" in results[0].message and opened == []


def test_metrics_are_emitted_on_each_pulse(world):
    w = world
    w["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    w["ctrl"].start("Mon")
    got = []
    w["ctrl"].metrics.connect(lambda n, m: got.append((n, m)))
    feed(w, 100, 101)
    w["ctrl"].pump_all()
    assert got and got[-1][0] == "Mon" and got[-1][1]["frames"] == 2 and got[-1][1]["bytes"] > 0
    assert w["ctrl"]._timer.isActive()  # también en solo monitoreo
