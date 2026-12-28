"""Hallazgos de la revisión de UX del 14-dic-2026 (M1–M5, S6–S13)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController, describe_error  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.ui.test_wits0_panels import env  # noqa: E402,F401
from tests.ui.test_witsml_panel import settle  # noqa: E402
from tests.unit.fakes import FakeWmls  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# ---- M1: cambios sin guardar en Mapeo ---------------------------------------------

def test_switching_profile_with_unsaved_changes_asks(env, monkeypatch):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_from_service("Depth_RN", "0110")
    panel.save_btn.click()
    panel.create_blank("Otro")
    panel.save_btn.click()
    panel.profiles.setCurrentRow(0)
    panel.name.setText("Depth_RN editado")
    assert panel.is_dirty and "sin guardar" in panel.dirty_label.text()
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: (asked.append(1), QMessageBox.StandardButton.Cancel)[1])
    panel.profiles.setCurrentRow(1)
    assert asked and panel.name.text() == "Depth_RN editado" and panel.profiles.currentRow() == 0
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Save)
    panel.profiles.setCurrentRow(1)
    assert ctrl.profile("Depth_RN editado") is not None and not panel.is_dirty


def test_leave_check_for_navigation(env, monkeypatch):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_blank("P")
    panel.save_btn.click()
    panel.name.setText("P2")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    assert panel.can_leave() and not panel.is_dirty and panel.name.text() == "P"


# ---- M2, M3, M4: Servidor WMLS ----------------------------------------------------

def connected_panel(app, port):
    c = WitsmlController(lambda u, n, p: port)
    panel = WitsmlPanel(c)
    panel.user.setText("svc")
    panel.password.setText("x")
    return c, panel


def test_no_wells_message_clears_when_wells_appear(app):
    port = FakeWmls()
    c, panel = connected_panel(app, port)
    panel.connect_btn.click()
    settle(app, c)
    assert panel._contents_stack.currentWidget() is panel.contents_empty
    assert "no tiene pozos" in panel.contents_empty.text()
    assert panel.refresh_btn.isEnabled() and panel.new_btn.isEnabled()  # servidor vacío: se puede crear
    port.objects[ObjectType.WELL]["W1"] = ("", "")
    panel.refresh_btn.click()
    settle(app, c)
    assert panel._contents_stack.currentWidget() is panel.contents and panel.message.isHidden()


def test_connection_errors_are_human():
    assert "contraseña" in describe_error(WmlsHttpError(401, "credenciales rechazadas")).lower()
    import httpx
    assert "certificado" in describe_error(httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]")).lower()
    assert "no se encontró" in describe_error(httpx.ConnectError("[Errno -2] Name or service not known")).lower()


def test_connect_controls_locked_while_connecting(app):
    port = FakeWmls()
    c, panel = connected_panel(app, port)
    panel.connect_btn.click()
    assert not panel.connect_btn.isEnabled() and not panel.url.isEnabled()
    settle(app, c)
    assert panel.connect_btn.isEnabled() and panel.connect_btn.text() == "Desconectar"


def test_password_label_and_empty_states(app):
    port = FakeWmls()
    c, panel = connected_panel(app, port)
    assert panel.password.placeholderText() == "Contraseña"
    assert "No hay conexión" in panel.contents_empty.text() and panel.contents_empty.button.text() == "Conectar"
    assert not panel.detail_empty.isHidden()
    port.objects[ObjectType.WELL]["W1"] = ("", "")
    panel.connect_btn.click()
    settle(app, c)
    assert panel._contents_stack.currentWidget() is panel.contents and "No hay objeto" in panel.detail_empty.text()
    panel.contents.selectRow(0)
    settle(app, c)
    assert panel.detail_empty.isHidden()


# ---- M5 y S6: estados vacíos --------------------------------------------------------

def test_audit_empty_state_keeps_header_on_top(app, tmp_path):
    panel = AuditPanel(AuditLog(tmp_path / "a.jsonl"))
    panel.resize(1000, 700)
    panel.show()
    app.processEvents()
    assert panel.search.geometry().top() < 150 and not panel.empty_hint.isHidden()


def test_sources_and_mapping_empty_states(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    sources = SourcesPanel(ctrl)
    assert not sources.empty_state.isHidden() and sources.empty_state.button.text() == "Nueva fuente"
    assert sources.badge.isHidden()
    mapping = MappingPanel(ctrl)
    assert not mapping.empty_state.isHidden() and "No hay perfiles" in mapping.empty_state.text()
    mapping.create_blank("P")
    assert mapping.empty_state.isHidden() and mapping.index_unit.currentText() == "m"
    ctrl.save_source(SourceConfig("S", TransportKind.UDP))
    assert sources.empty_state.isHidden() and not sources.badge.isHidden()


# ---- S7, S9, S11–S13 -----------------------------------------------------------------

def test_badges_are_not_button_like():
    from ui.styles.theme import stylesheet
    css = stylesheet()
    assert 'QLabel#Badge[state="idle"] { background: transparent;' in css.replace("  ", " ")


def test_mapping_sections_have_titles(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    assert panel.profiles_title.text() == "Perfiles" and panel.channels_title.text() == "Canales"


def test_status_bar_summarizes_connection_and_sources(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    assert window.indicators.wmls.text() == "● WMLS Sin conexión"
    assert "UTC" in window.status_label.text()


def test_shortcuts(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    keys = {s.key().toString() for s in window.findChildren(__import__("PySide6.QtGui", fromlist=["QShortcut"]).QShortcut)}
    assert {"F5", "Ctrl+F", "Ctrl+S"} <= keys


def test_close_with_active_sources_asks(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    monkeypatch.setattr(window._wits0, "running_names", lambda: ["Equipo 1"])
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    assert window.confirm_close() is False
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    assert window.confirm_close() is True


def test_profile_column_can_shrink(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    assert panel.profiles.parentWidget().minimumSizeHint().width() < 300


def test_status_text_agrees_in_number():
    from main import plural
    assert plural(1, "fuente enviando", "fuentes enviando") == "1 fuente enviando"
    assert plural(2, "fuente enviando", "fuentes enviando") == "2 fuentes enviando"


def test_text_scales_with_system_font():
    from ui.styles.theme import stylesheet
    from ui.styles.tokens import DARK
    big = stylesheet(DARK, base_pt=14)
    assert "font-size: 14pt" in big and "font-size: 19.6pt" in big  # el título escala 1.4×
    assert "font-size: 10pt" in stylesheet(DARK, base_pt=9)  # nunca menos de 10 pt


def test_label_columns_fit_their_text(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QHeaderView
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    assert window.nav.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert window.nav.width() >= window.nav.sizeHintForColumn(0)
    wmls, sources = window.page("Servidor WMLS"), window.page("Fuentes WITS0")
    assert wmls.summary.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.ResizeToContents
    assert sources.frame_table.horizontalHeader().sectionResizeMode(1) == QHeaderView.ResizeMode.ResizeToContents
