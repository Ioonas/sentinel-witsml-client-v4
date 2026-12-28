"""Tabla de datos en vivo: el modelo solo notifica las celdas que cambian y conserva la selección."""
import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont  # noqa: E402
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui import layout_memory  # noqa: E402
from ui.models import Cell, LiveTableModel  # noqa: E402

HEADERS = ["Código", "Mnemónico", "Valor"]


def rows(value="100"):
    return [[Cell("0110"), Cell("DMEA"), Cell(value, align_right=True)],
            [Cell("0113"), Cell("RPM"), Cell("5", align_right=True)]]


def test_only_changed_rows_are_notified(app):
    model = LiveTableModel(HEADERS)
    model.set_rows(rows("100"))
    notified = []
    model.dataChanged.connect(lambda top, bottom: notified.append((top.row(), bottom.row())))
    model.set_rows(rows("101"))  # cambia solo el valor de la primera fila
    assert notified == [(0, 0)]


def test_selection_survives_a_live_update(app):
    model = LiveTableModel(HEADERS)
    model.set_rows(rows("100"))
    view = QTableView()
    view.setModel(model)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.selectRow(1)
    model.set_rows(rows("200"))
    assert view.selectionModel().selectedRows()[0].row() == 1


def test_a_new_row_count_resets_the_model(app):
    model = LiveTableModel(HEADERS)
    model.set_rows(rows())
    model.set_rows(rows()[:1])
    assert model.rowCount() == 1


def test_data_roles_carry_text_tooltip_user_value_and_alignment(app):
    model = LiveTableModel(HEADERS)
    model.set_rows([[Cell("0110"), Cell("DMEA", tooltip="Profundidad", user=[1.0, 2.0]),
                     Cell("100", align_right=True, mono=True)]])
    index = model.index(0, 1)
    assert index.data(Qt.ItemDataRole.DisplayRole) == "DMEA"
    assert index.data(Qt.ItemDataRole.ToolTipRole) == "Profundidad"
    assert model.index(0, 0).data(Qt.ItemDataRole.UserRole) is None
    assert model.index(0, 1).data(Qt.ItemDataRole.UserRole) == [1.0, 2.0]
    value = model.index(0, 2)
    assert value.data(Qt.ItemDataRole.TextAlignmentRole) & Qt.AlignmentFlag.AlignRight
    assert value.data(Qt.ItemDataRole.FontRole).styleHint() == QFont.StyleHint.Monospace


def test_muted_cells_use_the_placeholder_color(app):
    model = LiveTableModel(HEADERS, muted=QColor("#777777"))
    model.set_rows([[Cell("0999"), Cell("(sin mapear)", muted=True), Cell("7", align_right=True)]])
    color = model.index(0, 1).data(Qt.ItemDataRole.ForegroundRole)
    assert color.name() == "#777777"
    assert model.index(0, 0).data(Qt.ItemDataRole.ForegroundRole) is None


def test_header_labels_come_from_the_model(app):
    model = LiveTableModel(HEADERS)
    assert model.headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == "Valor"


def test_saved_column_width_comes_back_and_is_kept_interactive(app, tmp_path):
    layout_memory.use(tmp_path / "layout.json")
    try:
        first = QTableView()
        first.setModel(LiveTableModel(HEADERS))
        first.resize(900, 300)
        first.show()
        app.processEvents()
        layout_memory.remember_header("frames.cabecera", first.horizontalHeader())
        first.horizontalHeader().resizeSection(1, 240)
        app.processEvents()
        layout_memory.save_all()
        saved = json.loads((tmp_path / "layout.json").read_text())
        assert "frames.cabecera" in saved

        layout_memory._tracked.clear()
        second = QTableView()
        second.setModel(LiveTableModel(HEADERS))
        second.resize(900, 300)
        second.show()
        app.processEvents()
        layout_memory.remember_header("frames.cabecera", second.horizontalHeader())
        assert second.horizontalHeader().sectionSize(1) == 240
        assert second.horizontalHeader().sectionResizeMode(1) == QHeaderView.ResizeMode.Interactive
    finally:
        layout_memory.use(None)
        layout_memory._tracked.clear()
