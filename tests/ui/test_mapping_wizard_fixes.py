"""Hallazgos de la auditoría del asistente en la interfaz: conflictos con el perfil abierto y selección masiva."""
import time

import pytest

pytest.importorskip("PySide6")
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile  # noqa: E402
from features.channel_mapping.presentation.mapping_wizard import COL_CODE, COL_MNEMONIC, MappingWizard  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401
from tests.ui.test_mapping_wizard import row_of  # noqa: E402


def test_conflict_with_open_profile_blocks_apply_and_is_listed(env):
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "2012", "0121": "3"})
    cur = MappingProfile("Abierto", "depth", "0110", "DMEA", "m",
                         [ChannelMapping("0113", "ROPA", "m/h")])
    w = MappingWizard(ctrl, cur)
    w.add_radio.setChecked(True)
    w.src_live.setChecked(True)
    w.next_btn.click()
    w.table.item(row_of(w, "0121"), COL_MNEMONIC).setText("ROPA")  # repite el canal que ya está en el perfil
    w.next_btn.click()
    assert not w.apply_btn.isEnabled()
    assert "ROPA" in w.issues_text()


def test_select_all_on_large_catalog_is_fast_and_counts_correctly(env):
    _, _, _, ctrl, _, _ = env
    w = MappingWizard(ctrl, None)
    w.src_catalog.setChecked(True)
    w.next_btn.click()
    started = time.perf_counter()
    w.select_all.click()
    elapsed = time.perf_counter() - started
    assert elapsed < 2.0, f"seleccionar todos tardó {elapsed:.2f} s"
    chosen = sum(1 for c in w.cands if c.selected and c.code != w.index_profile().index_code)
    assert w.counter.text() == f"{chosen} de {len(w.cands)} canales seleccionados"


def test_date_code_field_is_editable_for_date_time_index(env):
    """Hallazgo 8: con códigos de fecha, el asistente tiene campo para el código de fecha y lo entrega."""
    from features.channel_mapping.domain.mapping import TimeSource
    _, _, _, ctrl, _, _ = env
    w = MappingWizard(ctrl, None)
    w.index_kind.setCurrentIndex(1)  # Tiempo
    w.time_source.setCurrentIndex(w.time_source.findData(TimeSource.DATE_TIME_CODES))
    assert not w.date_code_edit.isHidden()
    w.date_code_edit.setText("0105")
    assert w.index_profile().date_code == "0105"
    w.time_source.setCurrentIndex(w.time_source.findData(TimeSource.CLOCK))
    assert w.date_code_edit.isHidden()


def test_adding_channels_to_open_profile_locks_its_index(env):
    """Hallazgo 12: al agregar canales al perfil abierto, el índice no se puede cambiar desde el asistente."""
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "2012", "0121": "3"})
    cur = MappingProfile("Abierto", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])
    w = MappingWizard(ctrl, cur)
    w.add_radio.setChecked(True)
    w.src_live.setChecked(True)
    w.next_btn.click()
    assert not w.index_code.isEnabled() and not w.index_mnemonic.isEnabled() and not w.index_unit.isEnabled()
    fresh = MappingWizard(ctrl, None)  # sin perfil abierto el índice sigue editable
    fresh.next_btn.click()
    assert fresh.index_mnemonic.isEnabled()


def test_table_step_counts_problems_live(env):
    """Hallazgo 13: los problemas se cuentan en la tabla, no solo en la revisión."""
    from features.channel_mapping.presentation.mapping_wizard import COL_CAL
    _, _, _, ctrl, _, _ = env
    ctrl._remember_frame("Equipo", {"0110": "1", "0121": "2500"})
    w = MappingWizard(ctrl, None)
    w.next_btn.click()
    assert "Sin problemas" in w.problems.text()
    w.table.item(row_of(w, "0121"), COL_CAL).setText("abc")  # offset que no es número
    assert "1 problema" in w.problems.text()
