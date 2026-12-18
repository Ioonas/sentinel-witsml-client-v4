import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from features.witsml_transmission.domain.capabilities import DataObjectCap  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse, WmlsResult  # noqa: E402
from features.witsml_transmission.domain.readers import ObjectId  # noqa: E402
from features.witsml_transmission.presentation.growing_dialogs import (  # noqa: E402
    AppendLogDialog,
    LogDialog,
    MudLogDialog,
    TrajectoryDialog,
)
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.ui.test_witsml_panel import settle  # noqa: E402
from tests.unit.fakes import FakeWmls  # noqa: E402

LIMITS = DataObjectCap(max_data_nodes=100, max_data_points=1000)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def save_button(dlg):
    return dlg.buttons.button(QDialogButtonBox.StandardButton.Save)


def test_log_dialog_blocks_save_until_valid(app):
    dlg = LogDialog(None, LIMITS)
    assert not save_button(dlg).isEnabled()
    dlg.uid.setText("SWC-L1")
    dlg.name.setText("Log")
    dlg.set_curves([("MD", "m", "double"), ("ROP", "m/h", "double")])
    dlg.data.setPlainText("MD,ROP\n100,1\n99,2")
    assert not save_button(dlg).isEnabled()
    assert "creciente" in dlg.errors.text()
    dlg.data.setPlainText("100,1\n101,2")
    assert save_button(dlg).isEnabled()
    form = dlg.form()
    assert form.rows == [["100", "1"], ["101", "2"]] and not form.time_index
    assert "2 filas" in dlg.preview.text()


def test_log_dialog_time_index(app):
    dlg = LogDialog(None, LIMITS)
    dlg.uid.setText("L")
    dlg.name.setText("n")
    dlg.index_type.setCurrentIndex(1)
    dlg.set_curves([("TIME", "s", "date time"), ("ROP", "m/h", "double")])
    dlg.data.setPlainText("2026-12-01T00:00:00Z,1")
    assert save_button(dlg).isEnabled() and dlg.form().time_index


def test_append_log_dialog_uses_existing_curves(app):
    dlg = AppendLogDialog(None, LIMITS, "L1", [("MD", "m"), ("ROP", "m/h")], time_index=False)
    assert "MD, ROP" in dlg.columns.text()
    dlg.data.setPlainText("200,5")
    assert save_button(dlg).isEnabled()
    assert dlg.rows() == [["200", "5"]]


def test_trajectory_dialog_paste_and_validate(app):
    dlg = TrajectoryDialog(None, LIMITS)
    dlg.uid.setText("T1")
    dlg.name.setText("Tray")
    dlg.paste_rows("MD\tTVD\tIncl\tAzi\n100\t99\t1\t45\n200\t198\t2\t46")
    assert dlg.table.rowCount() == 2
    assert save_button(dlg).isEnabled()
    assert [s.uid for s in dlg.form().stations()] == ["S1", "S2"]


def test_mudlog_dialog_rejects_inverted_interval(app):
    dlg = MudLogDialog(None, LIMITS)
    dlg.uid.setText("M1")
    dlg.name.setText("Mud")
    dlg.paste_rows("110,100")
    assert not save_button(dlg).isEnabled() and "tope" in dlg.errors.text()


def _connected_panel(app):
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    controller = WitsmlController(lambda u, n, p: port)
    panel = WitsmlPanel(controller)
    panel.user.setText("svc")
    panel.password.setText("x")
    panel.connect_btn.click()
    settle(app, controller)
    return port, controller, panel, ("well", "W")  # carpeta del pozo: ahí está el wellbore «B»


def _pick(app, controller, panel, key, name):
    """Abre la carpeta y elige la fila por nombre, como el operador (el explorador ya no tiene árbol)."""
    panel.navigate(tuple(key))
    settle(app, controller)
    t = panel.contents
    panel.contents.selectRow([t.item(r, 0).text() for r in range(t.rowCount())].index(name))
    settle(app, controller)


def test_new_object_buttons_follow_wellbore_selection(app):
    port, controller, panel, wellbore = _connected_panel(app)
    assert not panel.new_log_btn.isEnabled()
    _pick(app, controller, panel, wellbore, "B")
    assert panel.new_log_btn.isEnabled() and panel.new_traj_btn.isEnabled() and panel.new_mud_btn.isEnabled()
    _pick(app, controller, panel, ("wellbore", "W", "B"), "Logs")  # grupo Logs
    assert panel.new_log_btn.isEnabled()


def test_controller_creates_and_appends_growing_objects(app):
    port, controller, panel, wellbore = _connected_panel(app)
    dlg = LogDialog(None, LIMITS)
    dlg.uid.setText("L1")
    dlg.name.setText("Log")
    dlg.set_curves([("MD", "m", "double"), ("ROP", "m/h", "double")])
    dlg.data.setPlainText("1,2")
    controller.create_growing(ObjectType.LOG, "W", "B", dlg.form(), "Pozo", "Wellbore")
    settle(app, controller)
    assert "L1" in port.objects[ObjectType.LOG]
    assert "creado" in panel.message.text.text()
    log = ObjectId("log", "L1", "Log", "W", "B")
    controller.append_log(log, ["MD", "ROP"], ["m", "m/h"], [["2", "3"]])
    settle(app, controller)
    assert ("update", ObjectType.LOG, "") in port.calls
    controller.rename(log, "Log renombrado")
    settle(app, controller)
    assert port.names["L1"] == "Log renombrado"


def test_selecting_log_enables_append(app):
    port, controller, panel, wellbore = _connected_panel(app)
    port.objects[ObjectType.LOG]["L1"] = ("W", "B")
    _pick(app, controller, panel, ("group", "log", "W", "B"), "L1")
    assert panel.append_btn.isEnabled() and panel.edit_btn.isEnabled()


def test_append_stations_never_overwrites_existing(app):
    port, controller, panel, wellbore = _connected_panel(app)
    traj = ObjectId("trajectory", "T1", "Tray", "W", "B")
    port.scripted = [WmlsResponse(WmlsResult(1), '<trajectorys xmlns="http://www.witsml.org/schemas/1series" '
                                  'version="1.4.1.1"><trajectory uid="T1">'
                                  '<trajectoryStation uid="S1"><md uom="m">0</md></trajectoryStation>'
                                  '</trajectory></trajectorys>')]
    received = []
    controller.append_ready.connect(lambda item, uids: received.append((item, uids)))
    controller.request_append(traj)
    settle(app, controller)
    assert received == [(traj, frozenset({"S1"}))]
    dlg = TrajectoryDialog(None, LIMITS, append_to="T1", name="Tray", existing_uids=received[0][1])
    dlg.paste_rows("1500,1497,4,48")
    assert [s.uid for s in dlg.form().stations()] == ["S2"]


def test_dialog_save_is_primary_and_types_use_a_list(app):
    dlg = LogDialog(None, LIMITS)
    assert save_button(dlg).objectName() == "Primary"
    editor = dlg.curves.itemDelegateForColumn(2).createEditor(dlg.curves, None, dlg.curves.model().index(0, 2))
    assert "date time" in [editor.itemText(i) for i in range(editor.count())]


def test_append_reads_last_station_as_tie_in(app):
    port, controller, panel, wellbore = _connected_panel(app)
    traj = ObjectId("trajectory", "T1", "Tray", "W", "B")
    port.scripted = [WmlsResponse(WmlsResult(1), '<trajectorys xmlns="http://www.witsml.org/schemas/1series" '
                                  'version="1.4.1.1"><trajectory uid="T1">'
                                  '<trajectoryStation uid="S1"><md uom="ft">0</md><tvd uom="ft">0</tvd>'
                                  '<incl uom="dega">0</incl><azi uom="dega">0</azi></trajectoryStation>'
                                  '<trajectoryStation uid="S2"><md uom="ft">1000</md><tvd uom="ft">995</tvd>'
                                  '<incl uom="dega">8</incl><azi uom="dega">45</azi><dispNs uom="ft">40</dispNs>'
                                  '<dispEw uom="ft">41</dispEw></trajectoryStation>'
                                  '</trajectory></trajectorys>')]
    controller.request_append(traj)
    settle(app, controller)
    tie, unit = controller.append_context(traj)
    assert unit == "ft" and (tie.uid, tie.md, tie.incl, tie.azi, tie.tvd, tie.ns, tie.ew) == \
        ("S2", 1000, 8, 45, 995, 40, 41)


def test_append_reads_vertical_section_direction(app):
    port, controller, panel, wellbore = _connected_panel(app)
    traj = ObjectId("trajectory", "T1", "Tray", "W", "B")
    ns = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'
    port.scripted = [
        WmlsResponse(WmlsResult(1), f'<trajectorys {ns}><trajectory uid="T1"><trajectoryStation uid="S1">'
                                    '<md uom="m">0</md><incl uom="dega">0</incl><azi uom="dega">0</azi>'
                                    '</trajectoryStation></trajectory></trajectorys>'),
        WmlsResponse(WmlsResult(1), f'<trajectorys {ns}><trajectory uid="T1"><name>T</name>'
                                    '<aziVertSect uom="dega">184.39</aziVertSect></trajectory></trajectorys>')]
    controller.request_append(traj)
    settle(app, controller)
    assert controller.append_vs_azimuth(traj) == 184.39
