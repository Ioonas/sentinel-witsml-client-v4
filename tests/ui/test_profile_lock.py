"""Los perfiles no se cambian mientras una transmisión que los usa está enviando (monitorear no bloquea)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, source, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401


def _start(w):
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["ctrl"].save_source(source(PRINCIPAL))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    assert w["ctrl"].is_sending("Equipo")


def test_monitoring_does_not_lock_the_profile(world):
    w = world
    w["ctrl"].save_source(source())
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    assert w["ctrl"].is_running("Equipo") and w["ctrl"].profile_locked_by("Depth_RN") == []


def test_controller_refuses_profile_changes_while_receiving(world):
    w = world
    ctrl = w["ctrl"]
    assert ctrl.profile_locked_by("Depth_RN") == []
    _start(w)
    assert ctrl.profile_locked_by("Depth_RN") == ["Equipo"]
    p = ctrl.profile("Depth_RN")
    with pytest.raises(ValueError, match="Equipo"):
        ctrl.put_profile(p)
    with pytest.raises(ValueError, match="Equipo"):
        ctrl.delete_profile("Depth_RN")
    with pytest.raises(ValueError, match="Detén"):
        ctrl.set_profile("Equipo", "")
    ctrl.stop("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    assert ctrl.profile_locked_by("Depth_RN") == []
    ctrl.put_profile(p)  # ya se puede


def test_mapping_panel_turns_read_only_and_explains_why(world):
    w = world
    panel = MappingPanel(w["ctrl"])
    panel.show_profile("Depth_RN")
    assert panel.lock_bar.isHidden() and panel.save_btn.isEnabled() is not None
    _start(w)
    assert not panel.lock_bar.isHidden()
    assert "Equipo" in panel.lock_text.text() and "Detén" in panel.lock_text.text()
    assert not panel.channels.editTriggers() and not panel.form_box.isEnabled()
    for b in (panel.save_btn, panel.add_channel_btn, panel.remove_channel_btn, panel.delete_btn, panel.unit_btn):
        assert not b.isEnabled(), b.text()
    assert panel.duplicate_btn.isEnabled()
    w["ctrl"].stop("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    assert panel.lock_bar.isHidden() and panel.form_box.isEnabled()


def test_panel_columns_catalog_fill_and_unit_dialog_with_live_value(world):
    from features.channel_mapping.presentation.mapping_panel import COL_ARRIVES, COL_CODE, COL_OFFSET, COL_SENDS
    w = world
    w["ctrl"].save_source(source())
    panel = MappingPanel(w["ctrl"])
    panel.show_profile("Depth_RN")
    panel._add_row()
    r = panel.channels.rowCount() - 1
    panel.channels.item(r, COL_CODE).setText("0116")  # WOBA: el catálogo dice que llega en kdaN
    assert panel.channels.item(r, COL_ARRIVES).text() == "kdaN"
    assert panel.channels.item(r, COL_SENDS).text() not in ("", "kdaN")
    w["ctrl"]._remember_frame("Equipo", {"0110": "1", "0121": "2800"})
    row = next(i for i, c in enumerate(panel._read_form().channels) if c.code == "0121")
    dlg = panel.unit_dialog(row)
    assert dlg.sample.text() == "2800" and "Equipo" in dlg.sample.toolTip()
    dlg.sends.setCurrentText("psi")
    dlg.arrives.setCurrentText("kPa")
    dlg.offset.setText("3")
    panel.set_row_channel(row, dlg.channel())
    ch = panel._read_form().channels[row]
    assert (ch.source_unit, ch.unit, ch.offset) == ("kPa", "psi", 3.0)
    assert "1 kPa = 0.145038 psi" in panel.channels.item(row, COL_ARRIVES).toolTip()
    assert panel.channels.item(row, COL_OFFSET).text() == "3" and panel.is_dirty


def test_transmission_profile_selector_is_disabled_only_while_sending(world):
    from features.transmission.presentation.transmission_panel import TransmissionPanel
    w = world
    w["ctrl"].save_source(source())
    panel = TransmissionPanel(w["ctrl"])
    combo = panel.cards["mapeo"].combo
    assert combo.isEnabled()
    w["ctrl"].start("Equipo")  # solo recibe y graba: el perfil se puede elegir
    spin(w["app"], w["ctrl"], w["wmls"])
    assert combo.isEnabled()
    w["ctrl"].stop("Equipo")
    w["ctrl"].delete_source("Equipo")
    _start(w)
    panel.select("Equipo")
    assert not combo.isEnabled() and "Detén" in combo.toolTip()


def test_panel_keeps_the_valid_range_and_marks_rows_with_errors(world):
    from features.channel_mapping.domain.mapping import ChannelMapping
    from features.channel_mapping.presentation.mapping_panel import COL_MNEMONIC
    w = world
    panel = MappingPanel(w["ctrl"])
    panel.show_profile("Depth_RN")
    ch = panel._read_form().channels[0]
    from dataclasses import replace
    panel.set_row_channel(0, replace(ch, valid_min=0.0, valid_max=10.0))
    assert (panel._read_form().channels[0].valid_min, panel._read_form().channels[0].valid_max) == (0.0, 10.0)
    panel.set_row_channel(0, replace(ch, source_unit="psi"))  # magnitud distinta: error en esa fila
    item = panel.channels.item(0, COL_MNEMONIC)
    assert "no se puede convertir" in item.toolTip() and item.data(Qt.ItemDataRole.UserRole + 7) == "error"


def test_unit_dialog_uses_any_receiving_source_when_none_uses_the_profile(world):
    w = world
    w["ctrl"]._remember_frame("Otro equipo", {"0110": "1", "0121": "2800"})
    panel = MappingPanel(w["ctrl"])
    panel.show_profile("Depth_RN")
    row = next(i for i, c in enumerate(panel._read_form().channels) if c.code == "0121")
    dlg = panel.unit_dialog(row)
    assert dlg.sample.text() == "2800" and "Otro equipo" in dlg.sample.toolTip()
