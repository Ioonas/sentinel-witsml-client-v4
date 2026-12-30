import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.settings.presentation.settings_panel import SettingsPanel  # noqa: E402
from tests.ui.test_wits0_panels import env  # noqa: E402,F401
from tests.ui.test_witsml_panel import settle  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_settings_panel_saves_and_applies(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    applied = []
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=applied.append)
    panel.url.setText("https://www.witsml.sentinel.com.mx/witsml")
    panel.user.setText("wcat")
    panel.timeout.setValue(45)
    panel.interval.setValue(2500)
    panel.reconnect.setValue(7)
    panel.theme.setCurrentIndex(1)
    panel.save_btn.click()
    saved = store.load()
    assert saved.server_url.endswith("/witsml") and saved.server_user == "wcat"
    assert (saved.settings.request_timeout_s, saved.settings.send_interval_ms, saved.settings.reconnect_s,
            saved.settings.theme) == (45, 2500, 7, "light")
    assert applied == ["light"] and ctrl._timer.interval() == 2500
    assert "Guardado" in panel.status.text()


def test_settings_panel_rejects_http_url(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None)
    panel.url.setText("http://inseguro/witsml")
    assert not panel.save_btn.isEnabled() and "HTTPS" in panel.errors.text()


def test_witsml_panel_uses_saved_defaults_and_remembers_on_connect(env):  # noqa: F811
    from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel
    app, port, wmls, ctrl, transports, store = env
    ctrl.config.server_url, ctrl.config.server_user = "https://guardado/witsml", "svc"
    panel = WitsmlPanel(wmls, defaults=ctrl)
    assert panel.url.text() == "https://guardado/witsml" and panel.user.text() == "svc"
    panel.url.setText("https://nuevo/witsml")
    panel.password.setText("x")
    panel.connect_btn.click()
    settle(app, wmls)
    assert store.load().server_url == "https://nuevo/witsml"
    assert "x" not in store.path.read_text(encoding="utf-8").split("server_user")[1][:20]


def test_transport_factory_uses_reconnect_setting(tmp_path):
    from features.wits0_ingestion.adapters.transports import TcpClientTransport, make_transport
    from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
    t = make_transport(SourceConfig("a", TransportKind.TCP_CLIENT), reconnect_seconds=9)
    assert isinstance(t, TcpClientTransport) and t.reconnect == 9


def test_numeric_fields_have_no_broken_arrows_and_aligned_labels(env):  # noqa: F811
    from PySide6.QtWidgets import QAbstractSpinBox
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None)
    for spin in (panel.timeout, panel.interval, panel.reconnect):
        assert spin.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.NoButtons
    widths = {lbl.minimumWidth() for lbl in panel.form_labels}
    assert widths == {230}


def test_rows_hold_widgets_not_loose_layouts(env):  # noqa: F811
    """Un layout suelto en addRow() se liberaba dos veces al cerrar la app (fallo de PySide)."""
    from PySide6.QtWidgets import QFormLayout
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None)
    for form in panel.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            field = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            assert field is None or field.layout() is None, f"fila {row} con layout suelto"


def test_dls_threshold_is_saved(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None)
    assert panel.dls_threshold.value() == 10.0 and "30 m" in panel.dls_threshold.suffix()
    panel.dls_threshold.setValue(6.5)
    panel.save_btn.click()
    assert store.load().settings.dls_warn_per_30m == 6.5


def test_recording_and_windows_start_are_saved(env):  # noqa: F811
    from shared.autostart import RUN_KEY, VALUE_NAME, Autostart
    from tests.unit.test_autostart import FakeRegistry
    app, port, wmls, ctrl, transports, store = env
    reg = FakeRegistry()
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None,
                          autostart=Autostart(reg, command="C:\\Sentinel.exe"))
    assert panel.recording_days.value() == 14
    panel.recording_days.setValue(30)
    panel.recording_mb.setValue(4096)
    panel.start_with_windows.setChecked(True)
    panel.save_btn.click()
    st = store.load().settings
    assert (st.recording_days, st.recording_max_mb, st.start_with_windows) == (30, 4096, True)
    assert (RUN_KEY, VALUE_NAME) in reg.values


def test_windows_start_is_disabled_off_windows(env):  # noqa: F811
    from shared.autostart import Autostart
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None, autostart=Autostart(None, "x"))
    assert not panel.start_with_windows.isEnabled() and "Windows" in panel.start_with_windows.toolTip()


def test_save_button_and_errors_stay_visible_at_720_high(env):  # noqa: F811
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QScrollArea
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None)
    panel.resize(1046, 720)
    panel.show()
    for _ in range(3):
        app.processEvents()
    # Guardar y los errores van en una barra fija, fuera del área con desplazamiento.
    scrolls = panel.findChildren(QScrollArea)
    assert not any(s.isAncestorOf(panel.save_btn) or s.isAncestorOf(panel.errors) for s in scrolls)
    bottom = panel.save_btn.mapTo(panel, QPoint(0, panel.save_btn.height())).y()
    assert bottom <= panel.height()


def test_empty_servers_table_says_the_next_step(env):  # noqa: F811
    from features.settings.presentation.servers_group import ServersGroup
    app, port, wmls, ctrl, transports, store = env
    panel = SettingsPanel(ctrl, data_dir=store.path.parent, on_theme=lambda t: None)
    group = panel.findChild(ServersGroup)
    group.reload()
    assert not group.table.rowCount() and not group.empty_hint.isHidden()
    assert "Agregar" in group.empty_hint.text()
