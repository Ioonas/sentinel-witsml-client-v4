"""Grabación WITS0 en el controlador: recibir primero, mapear después y transmitir lo grabado."""
import re
from datetime import timedelta

import pytest

pytest.importorskip("PySide6")
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from features.wits0_recording.adapters.recording_store import RecordingStore  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.secret_store import MemorySecretStore  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, _Audit, server  # noqa: E402
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from tests.unit.test_pipeline import FakeTransport  # noqa: E402


@pytest.fixture
def world(app, tmp_path):
    port = server()
    sent = []
    original = port.update_in_store
    port.update_in_store = lambda t, x, o="": (sent.append(x), original(t, x, o))[1]
    wmls = WitsmlController(lambda u, n, p: port)
    transports = []

    def transport_factory(cfg):
        transports.append(FakeTransport())
        return transports[-1]

    recording = RecordingStore(tmp_path / "grabacion.db")
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), wmls, transport_factory=transport_factory,
                           secrets=MemorySecretStore(), recording=recording)
    ctrl.audit = audit = _Audit()
    w = dict(app=app, wmls=wmls, ctrl=ctrl, port=port, sent=sent, transports=transports, audit=audit,
             recording=recording)
    yield w
    ctrl.stop_all()
    ctrl.wait()
    wmls.wait()
    recording.close()


def feed(w, *depths):
    for d in depths:
        w["transports"][-1].on_bytes(f"&&\r\n0110 {d}\r\n0113 5\r\n!!".encode())


def run(w, rounds=6):
    for _ in range(rounds):
        w["ctrl"].pump_all()
        spin(w["app"], w["ctrl"], w["wmls"], 5)


def indexes(w):
    return [d.split(",")[0] for x in w["sent"] for d in re.findall(r"<data>([^<]*)</data>", x)]


def ops(w):
    return [e.operation for e in w["audit"].entries]


def monitor_only(w):
    """Recibir primero: una fuente sin perfil ni destino."""
    w["ctrl"].save_source(SourceConfig("Equipo", TransportKind.UDP, port=1153))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])


def configure(w):
    """Mapear después: perfil y destino con la fuente recibiendo."""
    MappingPanel(w["ctrl"]).create_from_service("Depth_RN", "0110")
    w["ctrl"].save_profile_by_name("Depth_RN")
    w["ctrl"].set_profile("Equipo", "Depth_RN")
    w["ctrl"].set_destinations("Equipo", [PRINCIPAL])
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])


def test_monitoring_records_what_arrives(world):
    w = world
    monitor_only(w)
    feed(w, 100, 101, 102)
    run(w, 2)
    s = w["ctrl"].recording_summary("Equipo")
    assert s.frames == 3
    assert w["ctrl"].last_frame("Equipo")["0110"] == "102"
    assert w["sent"] == []


def test_last_frame_falls_back_to_recording_when_stopped(world):
    w = world
    monitor_only(w)
    feed(w, 100)
    run(w, 2)
    w["ctrl"].stop("Equipo")
    w["ctrl"]._last_frames.clear()  # como al abrir la app otra vez
    assert w["ctrl"].last_frame("Equipo")["0110"] == "100"


def test_profile_can_change_while_only_monitoring(world):
    w = world
    monitor_only(w)
    configure(w)
    assert w["ctrl"].source("Equipo").profile_name == "Depth_RN"
    assert w["ctrl"].profile_locked_by("Depth_RN") == []


def test_transmit_from_now_keeps_receiving_and_sends_only_new(world):
    w = world
    monitor_only(w)
    feed(w, 100, 101)
    run(w, 2)
    configure(w)
    assert w["ctrl"].can_transmit("Equipo") == []
    w["ctrl"].transmit("Equipo")
    assert len(w["transports"]) == 1  # no se reinició la recepción
    feed(w, 102, 103)
    run(w)
    assert indexes(w) == ["102", "103"]
    assert w["ctrl"].sending_names() == ["Equipo"]


def test_transmit_from_recording_sends_old_then_live_without_duplicates(world):
    w = world
    monitor_only(w)
    feed(w, 100, 101)
    run(w, 2)
    configure(w)
    since = w["ctrl"].recording_summary("Equipo").first_at
    assert w["ctrl"].backfill_count("Equipo", since) == 2
    w["ctrl"].transmit("Equipo", since=since)
    feed(w, 102)
    run(w)
    assert indexes(w) == ["100", "101", "102"]
    assert "BackfillStarted" in ops(w) and "BackfillDone" in ops(w)
    assert w["ctrl"].recording_summary("Equipo").frames == 3  # lo grabado se conserva


def test_transmit_from_a_later_time_skips_earlier_frames(world):
    w = world
    monitor_only(w)
    feed(w, 100)
    run(w, 2)
    since = w["ctrl"].recording_summary("Equipo").last_at + timedelta(microseconds=1)
    feed(w, 101)
    run(w, 2)
    configure(w)
    w["ctrl"].transmit("Equipo", since=since)
    run(w)
    assert indexes(w) == ["101"]


def test_stop_sending_keeps_recording(world):
    w = world
    monitor_only(w)
    configure(w)
    w["ctrl"].transmit("Equipo")
    feed(w, 100)
    run(w)
    w["ctrl"].stop_sending("Equipo")
    assert w["ctrl"].is_running("Equipo") and w["ctrl"].sending_names() == []
    feed(w, 101)
    run(w)
    assert indexes(w) == ["100"]
    assert w["ctrl"].recording_summary("Equipo").frames == 2


def test_profile_is_locked_while_transmitting(world):
    w = world
    monitor_only(w)
    configure(w)
    w["ctrl"].transmit("Equipo")
    assert w["ctrl"].profile_locked_by("Depth_RN") == ["Equipo"]
    with pytest.raises(ValueError):
        w["ctrl"].set_profile("Equipo", "")


def test_transmit_without_profile_reports_what_is_missing(world):
    w = world
    monitor_only(w)
    problems = w["ctrl"].can_transmit("Equipo")
    assert any("perfil" in p for p in problems) and any("destino" in p for p in problems)
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    w["ctrl"].transmit("Equipo")
    assert errors and w["ctrl"].sending_names() == []


def test_transmit_on_a_stopped_source_starts_it(world):
    w = world
    monitor_only(w)
    feed(w, 100)
    run(w, 2)
    w["ctrl"].stop("Equipo")
    configure(w)
    since = w["ctrl"].recording_summary("Equipo").first_at
    w["ctrl"].transmit("Equipo", since=since)
    feed(w, 101)
    run(w)
    assert indexes(w) == ["100", "101"]


def test_recording_disabled_in_settings(world):
    w = world
    w["ctrl"].config.settings.record_wits0 = False
    monitor_only(w)
    feed(w, 100)
    run(w, 2)
    assert w["ctrl"].recording_summary("Equipo").frames == 0


def test_recording_failure_is_audited_once_and_reception_continues(world):
    w = world
    monitor_only(w)

    def boom(*a, **k):
        raise OSError("disco lleno")

    w["recording"].append = boom
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    feed(w, 100)
    run(w, 2)
    feed(w, 101)
    run(w, 2)
    assert ops(w).count("RecordingFailed") == 1
    assert w["ctrl"].is_running("Equipo") and errors


def test_rows_not_sent_are_also_audited_every_hour_when_they_change(world):
    from dataclasses import replace
    w = world
    now = [0.0]
    w["ctrl"]._clock = lambda: now[0]
    monitor_only(w)
    MappingPanel(w["ctrl"]).create_from_service("Depth_RN", "0110")
    w["ctrl"].save_profile_by_name("Depth_RN")
    w["ctrl"].set_profile("Equipo", "Depth_RN")
    w["ctrl"].set_destinations("Equipo", [replace(PRINCIPAL, review_log=False)])
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["ctrl"].transmit("Equipo")
    feed(w, 100, 99)
    run(w)
    assert ops(w).count("RowsNotSent") == 0
    now[0] = 3601
    run(w, 2)
    assert ops(w).count("RowsNotSent") == 1
    now[0] = 7300
    run(w, 2)
    assert ops(w).count("RowsNotSent") == 1   # sin cambios: no se repite
    feed(w, 98)
    run(w)
    now[0] = 11000
    run(w, 2)
    assert ops(w).count("RowsNotSent") == 2


def test_switching_a_time_profile_to_depth_with_rows_in_the_queue_does_not_crash(world, tmp_path):
    """Reporte 18-dic: ValueError al pulsar Transmitir tras cambiar de perfil por tiempo a profundidad."""
    from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
    from features.transmission_queue.adapters.sqlite_spool import SpoolStore
    w = world
    w["ctrl"].spool = SpoolStore(tmp_path / "cola.db")
    monitor_only(w)
    w["ctrl"].put_profile(MappingProfile("Tiempo", "time", "", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")]))
    w["ctrl"].save_profile_by_name("Tiempo")
    w["ctrl"].set_profile("Equipo", "Tiempo")
    w["ctrl"].set_destinations("Equipo", [PRINCIPAL])
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["port"].update_in_store = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("sin red"))
    assert w["ctrl"].transmit("Equipo")
    feed(w, 100, 101)
    run(w)
    w["ctrl"].stop_sending("Equipo")
    w["ctrl"].wait()
    assert w["ctrl"].queued("Equipo") >= 1               # filas por tiempo esperando en la cola
    MappingPanel(w["ctrl"]).create_from_service("Depth_RN", "0110")
    w["ctrl"].save_profile_by_name("Depth_RN")
    w["ctrl"].set_profile("Equipo", "Depth_RN")
    assert w["ctrl"].transmit("Equipo")                   # antes: ValueError: could not convert string to float
    feed(w, 102)
    run(w)
    assert w["ctrl"].is_sending("Equipo")


def test_transmit_reports_unexpected_errors_instead_of_raising(world, monkeypatch):
    w = world
    monitor_only(w)
    configure(w)
    monkeypatch.setattr(w["ctrl"], "_sender", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("falla rara")))
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    assert w["ctrl"].transmit("Equipo") is False
    assert errors and "falla rara" in errors[0] and not w["ctrl"].is_sending("Equipo")
