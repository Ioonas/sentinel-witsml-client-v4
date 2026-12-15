import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from features.witsml_transmission.domain.capabilities import DataObjectCap  # noqa: E402
from features.witsml_transmission.domain.survey import SurveyRow  # noqa: E402
from features.witsml_transmission.presentation.growing_dialogs import TrajectoryDialog  # noqa: E402
from tests.unit.test_survey_files import make_xlsx  # noqa: E402

LIMITS = DataObjectCap(10000, 0)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def save(dlg):
    return dlg.buttons.button(QDialogButtonBox.StandardButton.Save)


def col(dlg, header):
    return list(dlg.headers).index(header)


def new_dialog(**kw):
    dlg = TrajectoryDialog(None, LIMITS, **kw)
    if not kw.get("append_to"):
        dlg.uid.setText("T1")
        dlg.name.setText("Survey MWD")
    return dlg


def test_import_xlsx_fills_table_unit_and_notes(app, tmp_path):
    path = make_xlsx(tmp_path / "s.xlsx", {"Survey": [
        ["Survey MWD"], ["MD (ft)", "Inc", "Azi", "Tipo"],
        [0, 0, 0, "tie in point"], [100, 2, 45, "MWD"], [200, 4, 46, None]]})
    dlg = new_dialog()
    dlg.import_file(path)
    assert dlg.table.rowCount() == 3 and dlg.uom.currentText() == "ft"
    assert dlg.table.item(1, col(dlg, "Tipo de estación")).text() == "unknown"
    assert "MWD" in dlg.import_notes.text() and "3 estaciones" in dlg.import_notes.text()
    assert save(dlg).isEnabled(), dlg.errors.text()


def test_compute_fills_only_empty_cells_and_marks_them(app):
    dlg = new_dialog()
    dlg.paste_rows("0,0,0,0,tie in point\n100,95.0,30,90\n200,,30,90")
    dlg.compute.setChecked(True)
    tvd = col(dlg, "TVD")
    assert dlg.table.item(1, tvd).text() == "95.0"          # importada: se respeta
    assert dlg.table.item(2, tvd).text().startswith("181.6")  # calculada
    assert dlg.is_computed(2, tvd) and not dlg.is_computed(1, tvd)
    assert dlg.table.item(2, col(dlg, "DLS")).text() != ""
    stations = dlg.form().stations()
    assert stations[2].tvd == pytest.approx(181.6025, abs=1e-3) and stations[2].dls_uom == "dega/30m"
    dlg.compute.setChecked(False)  # se quitan los calculados
    assert dlg.table.item(2, tvd).text() == ""


def test_survey_errors_block_and_warnings_do_not(app):
    dlg = new_dialog()
    dlg.paste_rows("0,0,0,0,tie in point\n100,,1,0\n100,,2,0")
    assert not save(dlg).isEnabled() and "repetida" in dlg.errors.text()
    dlg.paste_rows("0,0,0,0,tie in point\n30,,15,0")
    assert save(dlg).isEnabled() and "DLS" in dlg.warnings.text()


def test_preview_plots_the_stations(app):
    dlg = new_dialog()
    dlg.paste_rows("0,0,0,0\n100,,10,45\n200,,20,45")
    assert len(dlg.preview.points) == 3
    assert dlg.preview.points[-1][0] > 0 and dlg.preview.points[-1][1] > 0  # N y E positivos (azimut 45°)


def test_append_uses_last_station_as_tie_in(app):
    tie = SurveyRow(1000, 10, 45, tvd=990.0, ns=50.0, ew=50.0, uid="S9")
    dlg = new_dialog(append_to="T1", name="Tray", existing_uids=frozenset({"S9"}), tie_in=tie, length_uom="m")
    dlg.paste_rows("900,,10,45")
    assert not save(dlg).isEnabled() and "1000" in dlg.errors.text()
    dlg.paste_rows("1030,,10,45")
    dlg.compute.setChecked(True)
    assert save(dlg).isEnabled(), dlg.errors.text()
    s = dlg.form().stations()[0]
    assert s.uid == "S10" and s.tvd > 990 and s.disp_ns > 50
    assert "S9" in dlg.tie_label.text()


def test_suspicious_stations_are_marked_in_table_and_preview(app):
    dlg = new_dialog()
    dlg.paste_rows("0,0,0,0,tie in point\n300,,20,132\n330,,21,132\n360,,22,312\n390,,23,132")
    assert dlg.preview.flagged == {3, 4}
    assert "DLS" in dlg.table.item(3, 1).toolTip()
    from PySide6.QtWidgets import QHeaderView
    assert dlg.table.horizontalHeader().sectionResizeMode(5) == QHeaderView.ResizeMode.ResizeToContents


def test_dialog_opens_with_fixed_unit_without_slot_errors(app, capfd):
    TrajectoryDialog(None, LIMITS, append_to="T", name="T", length_uom="ft",
                     tie_in=SurveyRow(100, 1, 1, tvd=99.9, ns=0, ew=0))
    assert "Traceback" not in capfd.readouterr().err


def test_vertical_section_direction_and_threshold(app):
    dlg = new_dialog(dls_per_30m=5.0)
    dlg.paste_rows("0,0,0,0,tie in point\n30,,6,0\n130,,6,0")
    assert "DLS" in dlg.warnings.text()            # 6°/30 m supera el umbral de 5
    assert "azimut de cierre" in dlg.warnings.text()  # sin dirección del plan
    dlg.vs_azimuth.setText("0")
    dlg.compute.setChecked(True)
    assert "azimut de cierre" not in dlg.warnings.text()
    vs, ns = (dlg.table.item(2, col(dlg, h)).text() for h in ("Sec. vertical", "N/S"))
    assert vs == ns
    assert "<aziVertSect" in dlg.form().to_xml("W", "B")
    dlg.vs_azimuth.setText("400")
    assert not save(dlg).isEnabled()


def test_append_keeps_the_trajectory_direction(app):
    dlg = new_dialog(append_to="T1", name="Tray", tie_in=SurveyRow(100, 1, 1, tvd=99.9, ns=0, ew=0),
                     vs_azimuth=184.39)
    assert dlg.vs_azimuth.text() == "184.39" and dlg.vs_azimuth.isReadOnly()
