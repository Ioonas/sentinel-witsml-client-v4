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
