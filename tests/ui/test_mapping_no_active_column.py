"""Mapeo ya no tiene la casilla «Activo»: la selección vive en Transmisión (lote de selección de canales)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QTableWidget  # noqa: E402

from features.channel_mapping.domain.mapping import ChannelMapping  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import (  # noqa: E402
    COL_CODE, COLUMNS, _ENABLED, MappingPanel,
)
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401


def _table_only_panel():
    panel = MappingPanel.__new__(MappingPanel)  # solo la tabla
    panel.channels = QTableWidget(0, len(COLUMNS))
    panel.channels.setHorizontalHeaderLabels(COLUMNS)
    return panel


def test_mapping_table_has_no_active_column():
    assert "Activo" not in COLUMNS
    assert COLUMNS[COL_CODE] == "Código"


def test_rows_keep_the_enabled_value_they_were_loaded_with(app):
    panel = _table_only_panel()
    MappingPanel._append_row(panel, ChannelMapping("0115", "ROP", "m/h", enabled=False))
    MappingPanel._append_row(panel, ChannelMapping("0121", "SPPA", "kPa"))
    assert panel.channels.item(0, COL_CODE).data(_ENABLED) is False
    assert panel.channels.item(1, COL_CODE).data(_ENABLED) is True
