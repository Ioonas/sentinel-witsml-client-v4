"""Caché con el servidor WMLS caído: lo recibido se guarda en disco, se graba y se envía al volver el servidor.

Servidor simulado (FakeWmls): la caída es una excepción de red en la escritura. Sin servidor real.
"""
import pytest

pytest.importorskip("PySide6")
from features.transmission_queue.adapters.sqlite_spool import SpoolStore  # noqa: E402
from features.wits0_recording.adapters.recording_store import RecordingStore  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.secret_store import MemorySecretStore  # noqa: E402
from tests.ui.test_destinations_ui import _Audit, server  # noqa: E402
from tests.ui.test_recording_ctrl import configure, feed, indexes, monitor_only, run  # noqa: E402
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401  # noqa: E402,F401
from tests.unit.test_pipeline import FakeTransport  # noqa: E402


class _Outage:
    """Envuelve la escritura del servidor simulado: mientras `down`, la conexión falla."""

    def __init__(self, port):
        self.down = False
        original = port.update_in_store

        def flaky(object_type, xml, options_in=""):
            if self.down:
                raise ConnectionError("servidor WMLS no responde")
            return original(object_type, xml, options_in)

        port.update_in_store = flaky


def _build(app, tmp_path, port, outage, secrets, transports):
    wmls = WitsmlController(lambda u, n, p: port)
    recording = RecordingStore(tmp_path / "grabacion.db")
    spool = SpoolStore(tmp_path / "cola.db")

    def transport_factory(cfg):
        transports.append(FakeTransport())
        return transports[-1]

    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), wmls, transport_factory=transport_factory,
                           secrets=secrets, recording=recording, spool=spool)
    ctrl.audit = _Audit()
    return dict(app=app, wmls=wmls, ctrl=ctrl, port=port, sent=[], transports=transports,
                recording=recording, spool=spool, outage=outage)


@pytest.fixture
def outage(app, tmp_path):
    port = server()
    flaky = _Outage(port)
    secrets = MemorySecretStore()
    transports = []
    w = _build(app, tmp_path, port, flaky, secrets, transports)
    sent = w["sent"]
    original = port.update_in_store

    def recorded(object_type, xml, options_in=""):
        result = original(object_type, xml, options_in)  # si falla, no cuenta como enviado
        sent.append(xml)
        return result

    port.update_in_store = recorded
    w["secrets"] = secrets
    yield w
    w["ctrl"].stop_all()
    w["ctrl"].wait()
    w["wmls"].wait()
    w["recording"].close()
    w["spool"].close()


def _transmitting(w):
    """Recibir y transmitir: el destino recibe sus remitentes al empezar a enviar."""
    assert w["ctrl"].transmit("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])


def _sender(w):
    return w["ctrl"]._pipelines["Equipo"].senders[0]


def test_frames_during_outage_wait_in_the_queue_and_go_out_on_recovery(outage):
    w = outage
    monitor_only(w)
    configure(w)
    _transmitting(w)
    feed(w, 100)
    run(w)
    assert indexes(w) == ["100"]

    w["outage"].down = True
    feed(w, 101, 102)
    run(w, 3)
    assert indexes(w) == ["100"]
    assert _sender(w).snapshot()["pending"] >= 2

    w["outage"].down = False
    w["ctrl"].retry_destination("Equipo", "Principal")
    run(w)
    assert indexes(w) == ["100", "101", "102"]  # en orden y sin repetidos


def test_frames_during_outage_are_still_recorded(outage):
    w = outage
    monitor_only(w)
    configure(w)
    _transmitting(w)
    w["outage"].down = True
    feed(w, 101, 102, 103)
    run(w, 3)
    assert w["ctrl"].recording_summary("Equipo").frames == 3


def test_queued_frames_survive_an_application_restart(outage, app, tmp_path):
    w = outage
    monitor_only(w)
    configure(w)
    _transmitting(w)
    feed(w, 100)
    run(w)
    w["outage"].down = True
    feed(w, 101, 102)
    run(w, 3)
    w["ctrl"].stop_all()
    w["ctrl"].wait()
    w["spool"].close()
    w["recording"].close()

    # Reinicio: mismo disco (cola, grabación, configuración) y el servidor vuelve.
    port = server()
    port.objects = w["port"].objects  # el mismo DataStore: objetos y curvas de los logs
    port.log_xml = w["port"].log_xml
    sent = []
    original = port.update_in_store

    def recorded(object_type, xml, options_in=""):
        result = original(object_type, xml, options_in)
        sent.append(xml)
        return result

    port.update_in_store = recorded
    transports = []
    again = _build(app, tmp_path, port, _Outage(port), w["secrets"], transports)
    again["sent"] = sent
    again["wmls"].connect_to("https://panel", "u", "p")
    spin(app, again["ctrl"], again["wmls"])
    again["ctrl"].start("Equipo")  # la configuración (fuente, perfil, destino) ya está en disco
    spin(app, again["ctrl"], again["wmls"])
    assert again["ctrl"].transmit("Equipo")
    run(again)
    assert "101" in indexes(again) and "102" in indexes(again)
    assert indexes(again).count("101") == 1 and indexes(again).count("102") == 1
    again["ctrl"].stop_all()
    again["ctrl"].wait()
    again["wmls"].wait()
    again["recording"].close()
