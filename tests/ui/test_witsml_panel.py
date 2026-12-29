import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.unit.fakes import FakeWmls  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def settle(app, controller):
    for _ in range(50):
        controller.wait()
        app.processEvents()


@pytest.fixture
def setup(app):
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W1"] = ("", "")
    port.names["W1"] = "Pozo uno"
    controller = WitsmlController(lambda u, n, p: port)
    panel = WitsmlPanel(controller)
    return app, port, controller, panel


def connect(setup):
    app, port, controller, panel = setup
    panel.user.setText("svc")
    panel.password.setText("secreto")
    panel.connect_btn.click()
    settle(app, controller)


def folder_names(panel):
    t = panel.contents
    return [t.item(r, 0).text() for r in range(t.rowCount()) if not t.isRowHidden(r)]


def pick(setup, key, name):
    """Abre la carpeta `key` y elige la fila `name`, como lo haría el operador (sin árbol)."""
    app, port, controller, panel = setup
    if getattr(panel, "_folder", None) != tuple(key):
        panel.navigate(tuple(key))
        settle(app, controller)
    panel.contents.selectRow(folder_names(panel).index(name))
    settle(app, controller)


def test_requires_https_and_credentials(setup):
    app, port, controller, panel = setup
    panel.url.setText("http://inseguro/witsml")
    panel.connect_btn.click()
    assert not controller.is_connected and "HTTPS" in panel.message.text.text()


def test_connect_loads_capabilities_and_wells(setup):
    connect(setup)
    app, port, controller, panel = setup
    assert controller.is_connected
    assert panel.badge.text() == "Conectado"
    assert "1.0.3" in panel.server_info.text()
    assert panel.password.text() == ""  # el secreto no se conserva
    assert ("cap", ObjectType.WELL, "dataVersion=1.4.1.1") in port.calls
    assert folder_names(panel) == ["Pozo uno"]


def test_open_well_shows_wellbores_and_groups(setup):
    app, port, controller, panel = setup
    port.objects[ObjectType.WELLBORE]["B1"] = ("W1", "")
    connect(setup)
    panel.open_row(0)
    settle(app, controller)
    assert "B1" in panel.contents.item(0, 0).toolTip()
    panel.open_row(0)
    settle(app, controller)
    assert folder_names(panel) == ["Logs", "Trayectorias", "MudLogs"]


def test_save_well_and_refresh(setup):
    connect(setup)
    app, port, controller, panel = setup
    controller.save_well("W2", "Pozo dos", "-06:00")
    settle(app, controller)
    assert "W2" in port.objects[ObjectType.WELL]
    assert "creado" in panel.message.text.text()
    assert folder_names(panel) == ["Pozo dos", "Pozo uno"]


def test_delete_with_dependents_shows_error_and_keeps_object(setup):
    app, port, controller, panel = setup
    port.objects[ObjectType.WELLBORE]["B1"] = ("W1", "")
    connect(setup)
    pick(setup, ("root",), "Pozo uno")
    controller.delete(panel._selected)
    settle(app, controller)
    assert "W1" in port.objects[ObjectType.WELL]
    assert "Bórralos primero" in panel.message.text.text()


def test_selection_shows_details_and_enables_actions(setup):
    connect(setup)
    app, port, controller, panel = setup
    pick(setup, ("root",), "Pozo uno")
    assert panel.edit_btn.isEnabled() and panel.new_wellbore_btn.isEnabled()
    assert panel.summary.item(0, 1).text() == "W1"


def test_main_window_builds(app):
    import main
    window = main.build_window()
    assert window.nav.count() == 6 and window.nav.item(0).text() == "Fuentes WITS0"


def test_delete_warning_names_the_server_and_the_object(setup, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    app, port, controller, panel = setup
    connect(setup)
    pick(setup, ("root",), "Pozo uno")
    asked = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Cancel)
    panel._delete()
    assert asked and controller.url in asked[0]
    assert "W1" in asked[0] and "no se puede deshacer" in asked[0]


def test_dialog_warnings_name_the_server(app):
    from features.witsml_transmission.presentation.growing_dialogs import DeleteNodesDialog
    dlg = DeleteNodesDialog(None, "Intervalos de X", [("1", "d")], server="https://srv.test/witsml")
    assert "https://srv.test/witsml" in dlg.warning
    assert "no se puede deshacer" in dlg.warning


def test_failure_while_connected_keeps_the_session_and_says_no_answer(setup):
    app, port, controller, panel = setup
    connect(setup)
    controller.error.emit("El servidor no respondió.")
    assert controller.is_connected
    assert panel.badge.text() == "Sin respuesta"
    assert panel.c.is_connected and panel.connect_btn.text() == "Desconectar"


def test_badge_returns_to_connected_after_a_later_success(setup):
    app, port, controller, panel = setup
    connect(setup)
    controller.error.emit("El servidor no respondió.")
    pick(setup, ("root",), "Pozo uno")
    assert panel.badge.text() == "Conectado"
