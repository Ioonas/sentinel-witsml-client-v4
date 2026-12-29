import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402

from features.channel_mapping.domain.catalog import SERVICE_PROFILES  # noqa: E402
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.channel_mapping.presentation.mapping_wizard import (  # noqa: E402
    COL_CODE, COL_MNEMONIC, COL_SEND, COL_STATUS, COL_UNIT, MappingWizard,
)
from shared.licensing import FixedGate, Module  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401


def row_of(w, code):
    return next(r for r in range(w.table.rowCount()) if w.table.item(r, COL_CODE).text() == code)


def test_template_path_builds_a_new_profile(env):
    _, _, _, ctrl, _, _ = env
    w = MappingWizard(ctrl, None)
    assert not w.add_radio.isEnabled() and w.new_radio.isChecked()
    w.src_template.setChecked(True)
    w.template_combo.setCurrentText("Depth_RN")
    w.name_edit.setText("Equipo 12")
    w.next_btn.click()
    assert w.index_code.text() == "0110" and w.index_mnemonic.text() == "DMEA"
    assert w.table.item(row_of(w, "0110"), COL_STATUS).text().startswith("Índice")
    w.next_btn.click()
    assert not w.apply_btn.isHidden() and w.apply_btn.isEnabled(), w.issues_text()
    w.apply_btn.click()
    result = w.result_profile()
    assert result.name == "Equipo 12" and result.index_code == "0110"
    assert len(result.channels) == len(SERVICE_PROFILES["Depth_RN"]) - 1


def test_live_codes_need_a_mnemonic_before_applying(env):
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "2012", "0113": "20", "0998": "1"})
    w = MappingWizard(ctrl, None)
    assert w.src_live.isEnabled()
    w.src_live.setChecked(True)
    w.name_edit.setText("Vivo")
    w.next_btn.click()
    r = row_of(w, "0998")
    assert w.table.item(r, COL_STATUS).text().startswith("✗")
    w.next_btn.click()
    assert not w.apply_btn.isEnabled() and "0998" in w.issues_text()
    # Un clic en el hallazgo lleva a la fila que lo causa.
    w.issues.setCurrentRow(0)
    w.issues.itemActivated.emit(w.issues.item(0))
    assert w.stack.currentIndex() == 1 and w.table.currentRow() == r
    w.table.item(r, COL_MNEMONIC).setText("XTRA")
    w.next_btn.click()
    assert w.apply_btn.isEnabled()


def test_live_source_disabled_without_frames(env):
    _, _, _, ctrl, _, _ = env
    w = MappingWizard(ctrl, None)
    assert not w.src_live.isEnabled() and "Fuentes WITS0" in w.src_live.toolTip()


def test_unit_conversion_shows_converted_value(env):
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "1", "0121": "100"})
    w = MappingWizard(ctrl, None)
    w.src_live.setChecked(True)
    w.name_edit.setText("P")
    w.next_btn.click()
    r = row_of(w, "0121")
    w.table.item(r, COL_UNIT).setText("MPa")
    assert w.table.item(r, COL_SEND).text() == "0.1"


def test_conversion_locked_without_its_module(env):
    _, _, _, ctrl, _, _ = env
    w = MappingWizard(ctrl, None, gate=FixedGate({Module.CORE}))
    w.src_template.setChecked(True)
    w.next_btn.click()
    item = w.table.item(0, COL_UNIT)
    assert not item.flags() & Qt.ItemFlag.ItemIsEditable
    assert "Conversión de unidades" in item.toolTip()


def test_add_to_open_profile_skips_mapped_codes(env):
    _, _, _, ctrl, _, _ = env
    current = MappingProfile(name="Equipo 12", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                             index_unit="m", channels=[ChannelMapping("0113", "ROPA", "m/h")])
    ctrl._remember_frame("Equipo", {"0110": "1", "0113": "2", "0121": "3"})
    w = MappingWizard(ctrl, current)
    w.add_radio.setChecked(True)
    w.src_live.setChecked(True)
    w.next_btn.click()
    assert w.hide_mapped.isChecked()
    assert [w.table.item(r, COL_CODE).text() for r in range(w.table.rowCount())
            if not w.table.isRowHidden(r)] == ["0121"]
    w.next_btn.click()
    w.apply_btn.click()
    assert [c.code for c in w.result_profile().channels] == ["0113", "0121"]
    assert w.merged


def test_panel_takes_wizard_results(env):
    _, _, _, ctrl, _, _ = env
    panel = MappingPanel(ctrl)
    assert panel.wizard_btn.text() == "Asistente…"
    base = MappingProfile(name="Equipo 12", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                          index_unit="m", channels=[ChannelMapping("0113", "ROPA", "m/h")])
    panel.take_wizard_result(base, merged=False)
    assert ctrl.profile("Equipo 12") is not None and panel._current == "Equipo 12"
    bigger = MappingProfile(**{**base.__dict__, "channels": [*base.channels, ChannelMapping("0121", "SPPA", "kPa")]})
    panel.take_wizard_result(bigger, merged=True)
    assert panel.channels.rowCount() == 2 and panel.is_dirty


def test_review_polish_details(env):
    from features.channel_mapping.presentation.mapping_wizard import COL_SEL
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "1", "0121": "2500"})
    w = MappingWizard(ctrl, None)
    w.next_btn.click()
    # El índice no se elige con la casilla: está arriba.
    idx = w.table.item(row_of(w, "0110"), COL_SEL)
    assert not idx.flags() & Qt.ItemFlag.ItemIsUserCheckable
    r = row_of(w, "0121")
    w.table.item(r, COL_UNIT).setText("psi")
    assert w.table.item(r, COL_SEND).text() == "362.59436"
    assert "1 kPa = 0.145038 psi" in w.table.item(r, COL_STATUS).text()
    assert [l.text() for l in w.index_labels] == ["Tipo", "Código", "Código de fecha", "Mnemónico", "Unidad"]


def test_review_lists_each_problem_once(env):
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "1", "0199": "1734203400", "0998": "7"})
    w = MappingWizard(ctrl, None)
    w.next_btn.click()
    assert w.table.item(row_of(w, "0199"), COL_SEND).text() == "1734203400"
    w.next_btn.click()
    assert w.issues.count() == 1, w.issues_text()


def test_panel_keeps_units_and_full_offset_precision(env):
    _, _, _, ctrl, _, _ = env
    panel = MappingPanel(ctrl)
    p = MappingProfile(name="Precisión", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                       index_unit="m", channels=[ChannelMapping("0121", "SPPA", "psi", source_unit="kPa",
                                                                offset=-17.77777777777778)])
    panel.take_wizard_result(p, merged=False)
    assert not panel.is_dirty
    ch = panel._read_form().channels[0]
    assert (ch.source_unit, ch.unit, ch.offset) == ("kPa", "psi", -17.77777777777778)


def test_switching_to_time_renames_the_default_index(env):
    _, _, _, ctrl, _, _ = env
    w = MappingWizard(ctrl, None)
    w.src_template.setChecked(True)
    w.template_combo.setCurrentText("Depth_RN")
    w.name_edit.setText("Lodos")
    w.next_btn.click()
    w.index_kind.setCurrentText("Tiempo")
    assert w.index_mnemonic.text() == "TIME"
    w.index_kind.setCurrentText("Profundidad")
    assert w.index_mnemonic.text() == "DMEA"
    w.index_mnemonic.setText("PROF")      # un nombre elegido por el operador se respeta
    w.index_kind.setCurrentText("Tiempo")
    assert w.index_mnemonic.text() == "PROF"


def test_mapping_panel_renames_the_default_index_too(env):
    _, _, _, ctrl, _, _ = env
    panel = MappingPanel(ctrl)
    panel.show_profile("Depth_RN")
    panel.index_kind.setCurrentIndex(1)
    assert panel.index_mnemonic.text() == "TIME"
