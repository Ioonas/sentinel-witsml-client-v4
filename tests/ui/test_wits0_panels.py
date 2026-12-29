import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.channel_mapping.presentation.mapping_panel import (  # noqa: E402
    COL_ARRIVES, COL_CODE, COL_MNEMONIC, COL_SENDS, MappingPanel,
)
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourceDialog, SourcesPanel  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from tests.ui.test_witsml_panel import settle  # noqa: E402
from tests.unit.fakes import FakeWmls  # noqa: E402
from tests.unit.test_pipeline import FakeTransport  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def env(app, tmp_path):
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    wmls = WitsmlController(lambda u, n, p: port)
    transports = []

    def factory(cfg):
        t = FakeTransport()
        transports.append(t)
        return t

    store = ConfigStore(tmp_path / "config.json")
    ctrl = Wits0Controller(store, wmls, transport_factory=factory)
    return app, port, wmls, ctrl, transports, store


def spin(app, ctrl, wmls, n=30):
    for _ in range(n):
        ctrl.wait()
        wmls.wait()
        app.processEvents()


# ---- mapeo ---------------------------------------------------------------------

def test_profile_from_template_is_listed_and_saved(env):
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_from_service("Depth_RN", "0110")
    assert panel.profiles.count() == 1 and panel.channels.rowCount() == 30
    assert panel.save_btn.isEnabled()
    panel.save_btn.click()
    assert store.load().profiles[0].index_mnemonic == "DMEA"


def test_duplicate_mnemonic_blocks_save(env):
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_from_service("Depth_RN", "0110")
    panel.channels.item(0, COL_MNEMONIC).setText("DMEA")
    assert not panel.save_btn.isEnabled() and "repetido" in panel.errors.text()


def test_typing_a_code_autofills_from_catalog(env):
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_blank("Vacío")
    panel.add_channel_btn.click()
    row = panel.channels.rowCount() - 1
    panel.channels.item(row, COL_CODE).setText("0113")
    assert panel.channels.item(row, COL_MNEMONIC).text() == "ROPA" and panel.channels.item(row, COL_SENDS).text() == "m/h"
    assert panel.channels.item(row, COL_ARRIVES).text() == ""  # llega en la misma unidad: sin conversión


# ---- fuentes -------------------------------------------------------------------

def add_source(ctrl, profile="Depth_RN"):
    ctrl.save_source(SourceConfig("Equipo 1", TransportKind.UDP, port=1153, profile_name=profile,
                                  target_well="W", target_wellbore="B", target_log="L", target_log_name="RT"))


def test_source_dialog_validates(app):
    dlg = SourceDialog(None, profiles=["Depth_RN"])
    dlg.name.setText("")
    assert not dlg.save_button().isEnabled()
    dlg.name.setText("Equipo")
    dlg.kind.setCurrentIndex(3)  # serie
    assert not dlg.serial_port.isHidden() and not dlg.save_button().isEnabled()
    dlg.serial_port.setText("COM3")
    assert dlg.save_button().isEnabled() and dlg.config().kind == TransportKind.SERIAL


def test_monitor_only_without_server_connection(env):
    app, port, wmls, ctrl, transports, store = env
    MappingPanel(ctrl).create_from_service("Depth_RN", "0110")
    ctrl.save_profile_by_name("Depth_RN")
    add_source(ctrl)
    panel = SourcesPanel(ctrl)
    panel.sources.setCurrentRow(0)
    panel.start_btn.click()
    spin(app, ctrl, wmls)
    transports[-1].on_bytes(b"&&\r\n0110 100\r\n0113 5\r\n0999 7\r\n!!")
    spin(app, ctrl, wmls)
    assert "0110 100" in panel.console.toPlainText()
    model = panel.frame_model
    assert model.rowCount() == 3
    labels = {model.index(r, 0).data(): model.index(r, 1).data() for r in range(model.rowCount())}
    assert labels["0110"] == "DMEA" and labels["0999"] == "(sin mapear)"
    assert "solo monitoreo" in panel.send_status.text().lower()


def test_sends_to_log_when_connected(env):
    app, port, wmls, ctrl, transports, store = env
    MappingPanel(ctrl).create_from_service("Depth_RN", "0110")
    ctrl.save_profile_by_name("Depth_RN")
    add_source(ctrl)
    wmls.connect_to("https://x", "u", "p")
    spin(app, ctrl, wmls)
    panel = SourcesPanel(ctrl)
    panel.sources.setCurrentRow(0)
    panel.start_btn.click()
    spin(app, ctrl, wmls)
    transports[-1].on_bytes(b"&&\r\n0110 100\r\n0113 5\r\n!!&&\r\n0110 101\r\n0113 6\r\n!!")
    ctrl.pump_all()
    spin(app, ctrl, wmls)
    assert "L" in port.objects[ObjectType.LOG]
    assert "2 filas enviadas" in panel.send_status.text()
    panel.stop_btn.click()
    spin(app, ctrl, wmls)
    assert transports[-1].stopped


def test_main_window_has_wits0_sections(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    names = [window.nav.item(i).text() for i in range(window.nav.count())]
    assert names[:4] == ["Fuentes WITS0", "Mapeo de canales", "Transmisión", "Auditoría"]
    assert names[4:] == ["Servidor WMLS", "Configuración"]
    assert isinstance(window.page("Fuentes WITS0"), SourcesPanel)
    assert isinstance(window.page("Mapeo de canales"), MappingPanel)
    from features.audit.presentation.audit_panel import AuditPanel
    assert isinstance(window.page("Auditoría"), AuditPanel)


def test_source_list_wraps_instead_of_scrolling(env):
    app, port, wmls, ctrl, transports, store = env
    add_source(ctrl)
    panel = SourcesPanel(ctrl)
    from PySide6.QtCore import Qt
    assert panel.sources.wordWrap()
    assert panel.sources.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert "L" in panel.sources.item(0).toolTip()


def test_panel_warns_when_frame_time_looks_like_local_time(env):
    from datetime import datetime, timedelta, timezone

    from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
    app, port, wmls, ctrl, transports, store = env
    ctrl.put_profile(MappingProfile("Tiempo", "time", "0106", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                                    time_source=TimeSource.DATE_TIME_CODES, date_code="0105"))
    ctrl.save_source(SourceConfig("Equipo T", TransportKind.UDP, port=1153, profile_name="Tiempo"))
    panel = SourcesPanel(ctrl)
    panel.sources.setCurrentRow(0)
    local = datetime.now(timezone.utc) - timedelta(hours=6)  # equipo que envía hora local UTC-6
    panel._on_frame("Equipo T", {"0105": local.strftime("%y%m%d"), "0106": local.strftime("%H%M%S"), "0113": "1"})
    assert "6 h" in panel.clock_hint.text() and "zona" in panel.clock_hint.text()
    now = datetime.now(timezone.utc)
    panel._on_frame("Equipo T", {"0105": now.strftime("%y%m%d"), "0106": now.strftime("%H%M%S"), "0113": "1"})
    assert "zona" not in panel.clock_hint.text() and "Hora de la trama" in panel.clock_hint.text()


def test_controller_remembers_last_frame_per_source(env):
    app, port, wmls, ctrl, transports, store = env
    assert ctrl.frame_sources() == [] and ctrl.last_frame("Equipo") == {}
    add_source(ctrl)
    ctrl.start(ctrl.sources[0].name)
    spin(app, ctrl, wmls)
    transports[-1].on_bytes(b"&&\r\n0110 100\r\n0113 5\r\n!!")
    transports[-1].on_bytes(b"&&\r\n0110 101\r\n0121 9\r\n!!")
    spin(app, ctrl, wmls)
    name = ctrl.sources[0].name
    assert ctrl.frame_sources() == [name]
    # Se acumulan los códigos vistos y se queda con el último valor de cada uno.
    assert ctrl.last_frame(name) == {"0110": "101", "0113": "5", "0121": "9"}
