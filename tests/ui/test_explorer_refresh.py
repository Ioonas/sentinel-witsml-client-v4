"""Explorador sin árbol: actualizar en su lugar y ruta con desplegables (18-dic-2026)."""
import pytest

pytest.importorskip("PySide6")
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from tests.ui.test_server_explorer import names, world  # noqa: E402
from tests.ui.test_witsml_panel import app, connect, settle, setup  # noqa: E402,F401


def many_logs(port, n=40):
    port.objects[ObjectType.WELLBORE]["B1"] = ("W1", "")
    for i in range(n):
        uid = f"L{i:02d}"
        port.objects[ObjectType.LOG][uid] = ("W1", "B1")
        port.names[uid] = f"Log {i:02d}"


def test_the_tree_is_gone(setup):
    app, port, controller, panel = world(setup)
    assert not hasattr(panel, "tree") and not hasattr(panel, "tree_btn")


def test_refresh_keeps_selection_and_scroll_without_loading_state(setup):
    app, port, controller, panel = world(setup)
    many_logs(port)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.resize(1280, 500)
    target = names(panel).index("Log 30")
    panel.contents.selectRow(target)
    bar = panel.contents.verticalScrollBar()
    bar.setValue(bar.maximum())
    keep = bar.value()
    loading = []
    panel.refresh_folder()
    loading.append(panel._contents_stack.currentWidget() is panel.contents)
    settle(app, controller)
    assert loading == [True]                                  # la tabla no se vacía mientras actualiza
    assert panel._selected.uid == "L30"
    rows = panel.contents.selectionModel().selectedRows()
    assert rows and names(panel)[rows[0].row()] == "Log 30"
    assert abs(bar.value() - keep) <= 2
    assert "actualizado" in panel.folder_status.text()


def test_refresh_shows_new_objects_and_drops_deleted_selection(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.contents.selectRow(0)
    settle(app, controller)
    assert panel._selected.uid == "L1"
    del port.objects[ObjectType.LOG]["L1"]
    port.objects[ObjectType.LOG]["L9"] = ("W1", "B1")
    port.names["L9"] = "Nuevo"
    panel.refresh_folder()
    settle(app, controller)
    assert names(panel) == ["Nuevo"]
    assert panel._selected is None and panel._detail_stack.currentWidget() is panel.detail_empty


def test_saving_refreshes_in_place(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("well", "W1"))
    settle(app, controller)
    panel.contents.selectRow(0)
    panel._on_saved("Wellbore guardado.")
    assert panel._contents_stack.currentWidget() is panel.contents  # sin «Cargando…»
    settle(app, controller)
    assert panel._selected is not None and panel._selected.uid == "B1"


def test_reload_node_from_other_sections_updates_the_current_folder(setup):
    app, port, controller, panel = world(setup)
    port.objects[ObjectType.WELL]["W3"] = ("", "")
    port.names["W3"] = "Nuevo pozo"
    panel.reload_node(("root",))
    settle(app, controller)
    assert "Nuevo pozo" in names(panel)


def test_crumb_dropdown_lists_siblings_and_jumps(setup):
    app, port, controller, panel = world(setup)
    port.objects[ObjectType.WELLBORE]["B2"] = ("W2", "")
    port.names["B2"] = "Agujero dos"
    panel.navigate(("well", "W1"))
    settle(app, controller)
    panel.navigate(("wellbore", "W1", "B1"))
    settle(app, controller)
    menu = panel.crumb_menu(0)  # tras «Servidor»: los pozos
    labels = [a.text() for a in menu.actions()]
    assert labels == ["Akal 7", "Pozo uno"]
    assert [a.isChecked() for a in menu.actions()] == [False, True]
    menu.actions()[0].trigger()
    settle(app, controller)
    assert panel.crumb_labels() == ["Servidor", "Akal 7"] and names(panel) == ["Agujero dos"]


def test_crumb_dropdown_loads_a_level_not_yet_read(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))  # se llega directo: los wellbores de W1 no se leyeron
    settle(app, controller)
    menu = panel.crumb_menu(1)
    settle(app, controller)
    menu = panel.crumb_menu(1)
    assert [a.text() for a in menu.actions()] == ["Agujero"]


def test_last_crumb_dropdown_lists_subfolders(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("wellbore", "W1", "B1"))
    settle(app, controller)
    labels = [a.text() for a in panel.crumb_menu(len(panel.crumb_labels()) - 1).actions()]
    assert labels == ["Logs", "Trayectorias", "MudLogs"]
