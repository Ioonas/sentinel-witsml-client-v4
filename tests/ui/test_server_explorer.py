import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from tests.ui.test_witsml_panel import app, connect, settle, setup  # noqa: E402,F401


def world(setup):
    app, port, controller, panel = setup
    port.objects[ObjectType.WELL]["W2"] = ("", "")
    port.names["W2"] = "Akal 7"
    port.objects[ObjectType.WELLBORE]["B1"] = ("W1", "")
    port.names["B1"] = "Agujero"
    port.objects[ObjectType.LOG]["L1"] = ("W1", "B1")
    port.names["L1"] = "Tiempo real"
    connect(setup)
    return app, port, controller, panel


def names(panel):
    t = panel.contents
    return [t.item(r, 0).text() for r in range(t.rowCount()) if not t.isRowHidden(r)]


def test_root_folder_lists_wells_with_breadcrumb(setup):
    app, port, controller, panel = world(setup)
    assert names(panel) == ["Akal 7", "Pozo uno"]
    assert panel.crumb_labels() == ["Servidor"]
    assert not panel.back_btn.isEnabled() and not panel.up_btn.isEnabled()


def test_double_click_navigates_and_history_works(setup):
    app, port, controller, panel = world(setup)
    panel.open_row(names(panel).index("Pozo uno"))
    settle(app, controller)
    assert names(panel) == ["Agujero"] and panel.crumb_labels() == ["Servidor", "Pozo uno"]
    panel.open_row(0)
    settle(app, controller)
    assert names(panel) == ["Logs", "Trayectorias", "MudLogs"]
    panel.open_row(0)
    settle(app, controller)
    assert names(panel) == ["Tiempo real"]
    assert panel.crumb_labels() == ["Servidor", "Pozo uno", "Agujero", "Logs"]
    panel.go_back()
    settle(app, controller)
    assert names(panel) == ["Logs", "Trayectorias", "MudLogs"] and panel.fwd_btn.isEnabled()
    panel.go_up()
    settle(app, controller)
    assert panel.crumb_labels() == ["Servidor", "Pozo uno"]
    panel.go_crumb(0)
    settle(app, controller)
    assert names(panel) == ["Akal 7", "Pozo uno"]


def test_selecting_an_object_shows_details_and_enables_actions(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.contents.selectRow(0)
    settle(app, controller)
    assert panel._selected.uid == "L1" and panel.append_btn.isEnabled() and panel.delete_btn.isEnabled()


def test_filter_hides_rows(setup):
    app, port, controller, panel = world(setup)
    panel.filter.setText("akal")
    assert names(panel) == ["Akal 7"]
    panel.filter.setText("W1")  # también por UID
    assert names(panel) == ["Pozo uno"]


def test_context_menu_offers_actions_by_type(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("well", "W1"))  # se recorre la ruta como lo haría el operador
    settle(app, controller)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.contents.selectRow(0)
    texts = [a.text() for a in panel.context_menu().actions() if not a.isSeparator()]
    assert {"Agregar datos…", "Descargar datos…", "Guardar XML…", "Copiar UID", "Copiar ruta", "Borrar…"} <= set(texts)
    panel.copy_uid()
    assert QApplication.clipboard().text() == "L1"
    panel.copy_path()
    assert QApplication.clipboard().text() == "Servidor › Pozo uno › Agujero › Logs › Tiempo real"


def test_download_log_to_csv(setup, tmp_path):
    app, port, controller, panel = world(setup)
    port.update_in_store(ObjectType.LOG, '<logs xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
                         '<log uidWell="W1" uidWellbore="B1" uid="L1"/></logs>')
    from features.witsml_transmission.domain.readers import LogData
    controller.store.read_log = lambda *a, **k: (LogData(["DMEA", "ROPA"], ["m", "m/h"], [["1", "2"], ["2", "3"]]),
                                                 None)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.contents.selectRow(0)
    out = tmp_path / "rt.csv"
    panel.download_to(str(out))
    settle(app, controller)
    assert out.read_text(encoding="utf-8-sig").splitlines() == ["DMEA,ROPA", "m,m/h", "1,2", "2,3"]
    assert "2 filas" in panel.message.text.text()


def test_empty_folder_suggests_creating(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "trajectory", "W1", "B1"))
    settle(app, controller)
    assert panel.contents_empty.isVisibleTo(panel) and "Nuevo" in panel.contents_empty.text()


def test_saving_reloads_the_current_folder(setup):
    app, port, controller, panel = world(setup)
    port.objects[ObjectType.WELL]["W3"] = ("", "")
    port.names["W3"] = "Tercero"
    controller.saved.emit("ok")
    settle(app, controller)
    assert "Tercero" in names(panel)


# ---- refinamiento: visor, conexión plegada, árbol oculto, columnas ----------------------------

def test_double_click_on_object_opens_the_view_tab(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.open_row(0)
    settle(app, controller)
    assert panel.tabs.currentWidget() is panel.viewer and panel._view_item.uid == "L1"
    assert panel.viewer.current() in (panel.viewer.log_view, panel.viewer.empty_page)


def test_late_view_result_for_other_object_is_ignored(setup):
    app, port, controller, panel = world(setup)
    from features.witsml_transmission.domain.readers import ObjectId
    panel._view_item = ObjectId("log", "L1", "Tiempo real", "W1", "B1")
    panel.viewer.show_message("esperando")
    controller.view_loaded.emit(ObjectId("log", "OTRO", "", "W1", "B1"), ("message", "tarde"))
    assert panel.viewer.empty.text() == "esperando"


def test_connection_row_folds_when_connected(setup):
    app, port, controller, panel = world(setup)
    assert panel.conn_row.isHidden() and not panel.conn_summary.isHidden()
    assert "svc" in panel.conn_summary_label.text()
    panel.change_conn_btn.click()
    assert not panel.conn_row.isHidden()


def test_tree_hidden_by_default_and_toggles(setup):
    app, port, controller, panel = world(setup)
    assert panel.tree_pane.isHidden()
    panel.tree_btn.setChecked(True)
    assert not panel.tree_pane.isHidden()
    panel.tree_btn.setChecked(False)


def test_contents_have_three_columns_with_uid_in_tooltip(setup):
    app, port, controller, panel = world(setup)
    t = panel.contents
    assert [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())] == ["Nombre", "Tipo", "Rango"]
    assert "W1" in t.item(names(panel).index("Pozo uno"), 0).toolTip()


def test_frequent_actions_are_icon_buttons_with_tooltips(setup):
    app, port, controller, panel = world(setup)
    for b in (panel.refresh_btn, panel.view_btn, panel.append_btn, panel.edit_btn, panel.download_btn,
              panel.back_btn, panel.fwd_btn, panel.up_btn, panel.tree_btn, panel.detail_toggle):
        assert b.text() == "" and " · " in b.toolTip() and b.accessibleName()
    assert panel.delete_btn.text() == "Borrar"  # lo destructivo conserva el texto


def test_follow_reloads_view_on_timer(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.open_row(0)
    settle(app, controller)
    calls = []
    controller.load_view = lambda item, curves=(): calls.append(item.uid)
    panel.viewer.follow.setEnabled(True)  # el falso no marca el log como creciente
    panel.viewer.follow.setChecked(True)
    panel._follow_timer.timeout.emit()
    assert calls == ["L1", "L1"] and panel._follow_timer.isActive()
    panel.viewer.follow.setChecked(False)
    assert not panel._follow_timer.isActive()


def test_follow_disabled_for_objects_that_do_not_grow(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel._rows[0] = panel._rows[0].__class__(**{**panel._rows[0].__dict__, "growing": False})
    panel.open_row(0)
    assert not panel.viewer.follow.isEnabled() and "no está creciendo" in panel.viewer.follow.toolTip()


def test_disconnected_explorer_guides_and_disables_navigation(setup):
    app, port, controller, panel = setup
    assert not panel.back_btn.isEnabled() and not panel.up_btn.isEnabled() and not panel.filter.isEnabled()
    assert "Conéctate" in panel.contents_empty.text()


# ---- flujo de la Vista ------------------------------------------------------------------

def _logs_folder(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    return app, port, controller, panel


def test_view_is_the_default_tab_and_follows_the_selection(setup):
    app, port, controller, panel = _logs_folder(setup)
    assert panel.tabs.currentWidget() is panel.viewer
    calls = []
    controller.load_view = lambda item, curves=(): calls.append(item.uid)
    panel.contents.selectRow(0)
    panel._view_timer.timeout.emit()  # la espera corta que evita leer en cada flecha
    assert calls == ["L1"] and panel._view_item.uid == "L1"


def test_selection_does_not_read_data_while_summary_is_open(setup):
    app, port, controller, panel = _logs_folder(setup)
    panel.tabs.setCurrentWidget(panel.summary)
    calls = []
    controller.load_view = lambda item, curves=(): calls.append(item.uid)
    panel.contents.selectRow(0)
    panel._view_timer.timeout.emit()
    assert calls == []
    panel.tabs.setCurrentWidget(panel.viewer)  # al volver a la Vista se lee lo elegido
    panel._view_timer.timeout.emit()
    assert calls == ["L1"]


def test_view_error_offers_retry_that_reads_again(setup):
    app, port, controller, panel = _logs_folder(setup)
    from features.witsml_transmission.domain.readers import ObjectId
    item = ObjectId("log", "L1", "Tiempo real", "W1", "B1")
    panel._view_item = item
    controller.view_loaded.emit(item, ("error", "Tiempo de espera agotado"))
    assert panel.viewer.retry_btn.isVisibleTo(panel.viewer) and "Tiempo de espera" in panel.viewer.empty.text()
    calls = []
    controller.load_view = lambda it, curves=(): calls.append(it.uid)
    panel.viewer.retry_btn.click()
    assert calls == ["L1"]


def test_progress_reaches_the_view(setup):
    app, port, controller, panel = _logs_folder(setup)
    from features.witsml_transmission.domain.readers import ObjectId
    item = ObjectId("log", "L1", "Tiempo real", "W1", "B1")
    panel._view_item = item
    panel.viewer.show_loading("Tiempo real")
    controller.view_progress.emit(item, 15000)
    assert "15 000" in panel.viewer.empty.text()


def test_focus_mode_hides_the_folder_and_restores_it(setup):
    app, port, controller, panel = _logs_folder(setup)
    panel.viewer.focus_btn.setChecked(True)
    assert panel.contents_pane.isHidden() and panel.tree_pane.isHidden()
    panel.viewer.focus_btn.setChecked(False)
    assert not panel.contents_pane.isHidden()
