import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from features.witsml_transmission.domain.capabilities import DataObjectCap  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse, WmlsResult  # noqa: E402
from features.witsml_transmission.domain.readers import ObjectId  # noqa: E402
from features.witsml_transmission.presentation.growing_dialogs import (  # noqa: E402
    DeleteLogDataDialog,
    DeleteNodesDialog,
    MudLogDialog,
    TrajectoryDialog,
)
from features.witsml_transmission.presentation.witsml_panel import WellDialog  # noqa: E402
from tests.ui.test_growing_dialogs import _connected_panel, save_button  # noqa: E402
from tests.ui.test_witsml_panel import settle  # noqa: E402

LIMITS = DataObjectCap(100, 1000)
NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_well_dialog_rejects_bad_time_zone(app):
    dlg = WellDialog(None)
    dlg.uid.setText("W1")
    dlg.name.setText("Pozo")
    dlg.time_zone.setText("CST")
    dlg._accept()
    assert dlg.result() == 0 and "±hh:mm" in dlg.error.text()


def test_trajectory_has_station_type_column_and_paste_without_uid(app):
    dlg = TrajectoryDialog(None, LIMITS)
    dlg.uid.setText("T")
    dlg.name.setText("t")
    assert dlg.headers[dlg.choice_column] == "Tipo de estación"
    dlg.paste_rows("0,0,0,0,tie in point\n100,99,1,45")
    stations = dlg.form().stations()
    assert [s.type_traj_station for s in stations] == ["tie in point", "unknown"]
    assert save_button(dlg).isEnabled()


def test_mudlog_paste_with_source(app):
    dlg = MudLogDialog(None, LIMITS)
    dlg.uid.setText("M")
    dlg.name.setText("m")
    dlg.paste_rows("100,110,cuttings")
    assert dlg.form().intervals()[0].type_lithology == "cuttings"


def test_unit_column_offers_dictionary_units(app):
    from features.witsml_transmission.presentation.growing_dialogs import LogDialog
    dlg = LogDialog(None, LIMITS)
    editor = dlg.curves.itemDelegateForColumn(1).createEditor(dlg.curves, None, dlg.curves.model().index(0, 1))
    items = [editor.itemText(i) for i in range(editor.count())]
    assert "gAPI" in items and "metros" not in items and editor.isEditable()


def test_new_menu_groups_creation_actions(app):
    port, controller, panel, wellbore = _connected_panel(app)
    texts = [a.text() for a in panel.new_menu.actions() if not a.isSeparator()]
    assert texts == ["Pozo", "Wellbore", "Log", "Trayectoria", "MudLog"]
    panel.tree.setCurrentItem(wellbore)
    settle(app, controller)
    assert panel.new_log_btn.isEnabled() and not panel.new_wellbore_btn.isEnabled()


def test_delete_log_data_dialog_by_range_or_curve(app):
    dlg = DeleteLogDataDialog(None, "L1", [("MD", "m", "MD"), ("ROP", "m/h", "ROP")],
                              start="100", end="200", uom="m", time_index=False)
    assert [dlg.curve.itemText(i) for i in range(dlg.curve.count())] == ["ROP"]  # la curva índice no se borra
    dlg.mode_range.setChecked(True)
    dlg.start.setText("150")
    dlg.end.setText("120")
    assert not save_button(dlg).isEnabled()
    dlg.end.setText("180")
    assert save_button(dlg).isEnabled() and dlg.selection() == ("range", "150", "180")
    dlg.mode_curve.setChecked(True)
    assert dlg.selection() == ("curve", "ROP")


def test_delete_nodes_dialog_requires_selection(app):
    dlg = DeleteNodesDialog(None, "Estaciones de T1", [("S1", "0 m"), ("S2", "100 m")])
    assert not save_button(dlg).isEnabled()
    dlg.items.item(1).setCheckState(dlg.items.item(1).checkState().__class__.Checked)
    assert save_button(dlg).isEnabled() and dlg.checked() == ["S2"]


def test_controller_deletes_subnodes(app):
    port, controller, panel, wellbore = _connected_panel(app)
    traj = ObjectId("trajectory", "T1", "t", "W", "B")
    log = ObjectId("log", "L1", "l", "W", "B")
    received = []
    controller.subnodes_ready.connect(lambda item, nodes: received.append(nodes))
    port.scripted = [WmlsResponse(WmlsResult(1), f'<trajectorys {NS}><trajectory uid="T1">'
                                  '<trajectoryStation uid="S1"><md uom="m">0</md></trajectoryStation>'
                                  '</trajectory></trajectorys>')]
    controller.request_subnodes(traj)
    settle(app, controller)
    assert received == [[("S1", "MD 0 m")]]
    controller.delete_subnodes(traj, ["S1"])
    controller.delete_log_range(log, "100", "120", "m", False)
    controller.delete_log_curve(log, "ROP")
    settle(app, controller)
    assert [c for c in port.calls if c[0] == "delete"] == [("delete", ObjectType.TRAJECTORY, "")] + \
        [("delete", ObjectType.LOG, "")] * 2
    assert "borrad" in panel.message.text.text()


def test_wellbore_dialog_accepts_without_time_zone(app):
    from features.witsml_transmission.presentation.witsml_panel import WellboreDialog
    dlg = WellboreDialog(None, well_uid="W1")
    dlg.uid.setText("B1")
    dlg.name.setText("Wellbore")
    dlg._accept()
    assert dlg.result() == 1


def test_destructive_dialogs_default_to_cancel(app):
    for dlg in (DeleteNodesDialog(None, "Estaciones de T", [("S1", "MD 0 m")]),
                DeleteLogDataDialog(None, "L", [("MD", "m", "MD"), ("GR", "gAPI", "GR")],
                                    start="1", end="2", uom="m", time_index=False)):
        cancel = dlg.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        delete = dlg.buttons.button(QDialogButtonBox.StandardButton.Save)
        assert cancel.isDefault() and not delete.isDefault() and not delete.autoDefault()


def test_subnode_messages_agree_in_number(app):
    port, controller, panel, wellbore = _connected_panel(app)
    controller.delete_subnodes(ObjectId("trajectory", "T1", "t", "W", "B"), ["S1"])
    settle(app, controller)
    assert panel.message.text.text() == "1 estación borrada de T1."
    controller.delete_subnodes(ObjectId("mudLog", "M1", "m", "W", "B"), ["G1", "G2"])
    settle(app, controller)
    assert panel.message.text.text() == "2 intervalos borrados de M1."


def test_theme_styles_check_indicators():
    from ui.styles.theme import stylesheet
    css = stylesheet()
    assert "::indicator" in css and "QRadioButton::indicator" in css


def test_log_dialog_shows_unit_warning_without_blocking_save(app):
    from features.witsml_transmission.presentation.growing_dialogs import LogDialog
    dlg = LogDialog(None, LIMITS)
    dlg.uid.setText("L")
    dlg.name.setText("n")
    dlg.set_curves([("MD", "m", "double"), ("ROP", "ft/hr", "double")])
    assert save_button(dlg).isEnabled()
    assert "ft/hr" in dlg.warnings.text() and not dlg.warnings.isHidden()
    dlg.set_curves([("MD", "m", "double"), ("ROP", "m/h", "double")])
    assert dlg.warnings.isHidden()


def test_checked_indicators_are_styled_for_tables_and_lists():
    from ui.styles.theme import stylesheet
    css = stylesheet()
    assert "QTableWidget::indicator:checked" in css and "QListWidget::indicator:checked" in css
