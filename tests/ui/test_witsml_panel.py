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
    assert panel.tree.topLevelItem(0).text(0) == "Pozo uno"


def test_expand_well_shows_wellbores_and_groups(setup):
    app, port, controller, panel = setup
    port.objects[ObjectType.WELLBORE]["B1"] = ("W1", "")
    connect(setup)
    well = panel.tree.topLevelItem(0)
    well.setExpanded(True)
    settle(app, controller)
    wb = well.child(0)
    assert wb.toolTip(0) == "UID: B1"
    assert [wb.child(i).text(0) for i in range(wb.childCount())] == ["Logs", "Trayectorias", "MudLogs"]


def test_save_well_and_refresh(setup):
    connect(setup)
    app, port, controller, panel = setup
    controller.save_well("W2", "Pozo dos", "-06:00")
    settle(app, controller)
    assert "W2" in port.objects[ObjectType.WELL]
    assert "creado" in panel.message.text.text()
    assert panel.tree.topLevelItemCount() == 2


def test_delete_with_dependents_shows_error_and_keeps_object(setup):
    app, port, controller, panel = setup
    port.objects[ObjectType.WELLBORE]["B1"] = ("W1", "")
    connect(setup)
    panel.tree.setCurrentItem(panel.tree.topLevelItem(0))
    settle(app, controller)
    controller.delete(panel._selected)
    settle(app, controller)
    assert "W1" in port.objects[ObjectType.WELL]
    assert "Bórralos primero" in panel.message.text.text()


def test_selection_shows_details_and_enables_actions(setup):
    connect(setup)
    app, port, controller, panel = setup
    panel.tree.setCurrentItem(panel.tree.topLevelItem(0))
    settle(app, controller)
    assert panel.edit_btn.isEnabled() and panel.new_wellbore_btn.isEnabled()
    assert panel.summary.item(0, 1).text() == "W1"


def test_main_window_builds(app):
    import main
    window = main.build_window()
    assert window.nav.count() == 6 and window.nav.item(0).text() == "Servidor WMLS"
