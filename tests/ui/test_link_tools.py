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


# ---- interfaz ------------------------------------------------------------------

from features.wits0_ingestion.adapters.serial_tools import PortInfo, SerialGuess  # noqa: E402
from features.wits0_ingestion.domain.link_check import link_report  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourceDialog, SourcesPanel  # noqa: E402


def test_dialog_tests_the_link_with_unsaved_settings(app):
    seen = []

    def tester(cfg, done):
        seen.append(cfg)
        done(link_report([FRAME, FRAME], 5))
    dlg = SourceDialog(None, [], link_tester=tester)
    dlg.name.setText("Nueva")
    dlg.host.setText("10.0.0.9")
    dlg.test_link_btn.click()
    assert seen[0].host == "10.0.0.9"
    assert "2 tramas" in dlg.link_result.text() and dlg.link_result.objectName() == "Success"


def test_dialog_detects_ports_and_speed(app):
    guess = SerialGuess(19200, 7, "E", 1, link_report([FRAME], 1.5))
    dlg = SourceDialog(None, [], port_lister=lambda: [PortInfo("COM3", "Prolific"), PortInfo("COM7", "USB")],
                       serial_detector=lambda port, done: done(guess))
    dlg.kind.setCurrentIndex(3)  # serie
    dlg.detect_ports_btn.click()
    assert [dlg.port_choices.itemData(i) for i in range(1, dlg.port_choices.count())] == ["COM3", "COM7"]
    dlg.port_choices.setCurrentIndex(2)
    assert dlg.serial_port.text() == "COM7"
    dlg.detect_speed_btn.click()
    assert dlg.baudrate.currentText() == "19200" and dlg.framing.currentText() == "7E1"
    assert "19200" in dlg.link_result.text()


def test_dialog_reports_missing_pyserial(app):
    from features.wits0_ingestion.adapters.serial_tools import SerialUnavailable

    def no_serial():
        raise SerialUnavailable("Falta el paquete pyserial")
    dlg = SourceDialog(None, [], port_lister=no_serial)
    dlg.kind.setCurrentIndex(3)
    dlg.detect_ports_btn.click()
    assert "pyserial" in dlg.link_result.text()


def test_panel_metrics_export_and_injection(world, tmp_path):
    w = world
    w["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    panel = SourcesPanel(w["ctrl"])
    panel.sources.setCurrentRow(0)
    panel.start_btn.click()
    feed(w, 100, 101)
    w["ctrl"].pump_all()
    assert "2 tramas" in panel.metrics_label.text() and "KB/s" in panel.metrics_label.text()
    assert "no se envía" in panel.inject_btn.toolTip().lower()
    panel.inject_btn.click()
    assert "[prueba]" in panel.console.toPlainText()
    out = tmp_path / "consola.txt"
    assert panel.export_console(out) > 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("Consola WITS0 · Mon") and "UTC" in text and "0110 100" in text


def test_dialog_grows_to_fit_its_content(app):
    dlg = SourceDialog(None, [], port_lister=lambda: [PortInfo("COM3", "x")],
                       serial_detector=lambda p, d: d(SerialGuess(9600, 8, "N", 1, link_report([FRAME] * 5, 1.5))))
    dlg.kind.setCurrentIndex(3)
    dlg.serial_port.setText("COM3")
    dlg.show()
    dlg.detect_speed_btn.click()
    for _ in range(3):
        app.processEvents()
    assert dlg.height() >= dlg.minimumSizeHint().height()
    assert dlg.serial_box.height() >= dlg.serial_box.minimumSizeHint().height()
    dlg.close()


def test_link_test_with_a_real_tcp_simulator(world):
    """Transporte TCP real contra un simulador local: tramas en trozos pequeños durante la escucha."""
    import socket
    import threading
    import time
    from features.wits0_ingestion.adapters.transports import make_transport
    w = world
    w["ctrl"]._factory = lambda cfg: make_transport(cfg, reconnect_seconds=5)
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        conn, _ = srv.accept()
        for i in range(6):
            data = f"&&\r\n0110{1000 + i}\r\n0113{20 + i}\r\n!!\r\n".encode()
            for k in range(0, len(data), 5):
                conn.sendall(data[k:k + 5])
            time.sleep(0.05)
        time.sleep(0.5)
        conn.close()
        srv.close()

    threading.Thread(target=serve, daemon=True).start()
    results = []
    w["ctrl"].test_link(SourceConfig("Sim", TransportKind.TCP_CLIENT, host="127.0.0.1", port=port),
                        results.append, seconds=1.0)
    wait_for(w, results)
    assert results[0].verdict == "ok" and results[0].frames == 6 and results[0].codes == ["0110", "0113"]


def test_silence_and_resume_are_audited(world):
    from features.audit.domain.entry import AuditEntry
    w = world
    entries = []
    w["ctrl"].audit = type("A", (), {"append": lambda self, e: entries.append(e)})()
    w["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    w["ctrl"].start("Mon")
    pipe = w["ctrl"]._pipelines["Mon"]
    clock = [100.0]
    pipe.metrics._clock = lambda: clock[0]
    for i in range(4):
        clock[0] = 100.0 + i
        pipe.metrics.on_frame()
    clock[0] = 110.0  # 7 s sin tramas (habitual 1 s, mínimo 5 s)
    w["ctrl"].pump_all()
    w["ctrl"].pump_all()  # sigue callada: no se repite
    clock[0] = 111.0
    pipe.metrics.on_frame()
    w["ctrl"].pump_all()
    ops = [(e.operation, e.uid) for e in entries]
    assert ops == [("SourceSilent", "Mon"), ("SourceResumed", "Mon")]
    assert isinstance(entries[0], AuditEntry) and entries[0].code < 0 and "7 s" in entries[0].message
    assert entries[1].ok


def test_serial_source_with_automatic_speed_detects_before_starting(world, monkeypatch):
    from features.wits0_ingestion.adapters import serial_tools
    w = world
    guess = serial_tools.SerialGuess(19200, 7, "E", 1, None)
    monkeypatch.setattr(serial_tools, "detect_serial", lambda port, *a, **k: guess)
    opened = []
    w["ctrl"]._factory = lambda cfg: opened.append(cfg) or TalkingTransport([])
    w["ctrl"].save_source(SourceConfig("Serie", TransportKind.SERIAL, serial_port="COM3", auto_baud=True))
    w["ctrl"].start("Serie")
    for _ in range(50):
        spin(w["app"], w["ctrl"], w["wmls"], 1)
        if opened:
            break
    assert opened and (opened[0].baudrate, opened[0].bytesize, opened[0].parity) == (19200, 7, "E")
    saved = w["ctrl"].source("Serie")
    assert saved.baudrate == 19200 and saved.auto_baud  # se recuerda lo detectado y sigue en automática


def test_automatic_speed_without_frames_does_not_start(world, monkeypatch):
    from features.wits0_ingestion.adapters import serial_tools
    w = world
    monkeypatch.setattr(serial_tools, "detect_serial", lambda port, *a, **k: None)
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    w["ctrl"].save_source(SourceConfig("Serie", TransportKind.SERIAL, serial_port="COM3", auto_baud=True))
    w["ctrl"].start("Serie")
    for _ in range(50):
        spin(w["app"], w["ctrl"], w["wmls"], 1)
        if errors:
            break
    assert errors and "COM3" in errors[0] and not w["ctrl"].is_running("Serie")


def test_dialog_offers_automatic_speed(app):
    dlg = SourceDialog(None, [])
    dlg.kind.setCurrentIndex(3)
    dlg.serial_port.setText("COM3")
    dlg.baudrate.setCurrentIndex(0)
    assert dlg.baudrate.currentText() == "Automática"
    cfg = dlg.config()
    assert cfg.auto_baud and not dlg.framing.isEnabled()
