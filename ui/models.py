"""Modelo de tabla para datos que cambian con cada trama.

Con `QTableWidget` cada cambio crea y reemplaza celdas. Aquí los datos viven en el modelo: al llegar una
trama nueva con las mismas filas, solo se notifican las celdas cuyo valor cambió, y la selección y el
desplazamiento de la vista se conservan. Si cambia el número de filas, el modelo se reinicia.
"""
from dataclasses import dataclass
from typing import Any, List, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QFont


@dataclass(frozen=True)
class Cell:
    text: str = ""
    tooltip: str = ""
    user: Any = None          # dato crudo para el delegado (p. ej. la serie de la tendencia)
    align_right: bool = False
    mono: bool = False        # cifras en fuente de ancho fijo
    muted: bool = False       # texto de relleno, como «(sin mapear)»


_MONO = QFont()
_MONO.setStyleHint(QFont.StyleHint.Monospace)
_MONO.setFamilies(["JetBrains Mono", "Cascadia Mono", "Consolas"])


class LiveTableModel(QAbstractTableModel):
    def __init__(self, headers: List[str], parent=None, muted: Optional[QColor] = None) -> None:
        super().__init__(parent)
        self._headers = list(headers)
        self._rows: List[List[Cell]] = []
        self._muted = muted

    # --- datos ---------------------------------------------------------------
    def set_rows(self, rows: List[List[Cell]]) -> None:
        if len(rows) != len(self._rows) or any(len(a) != len(b) for a, b in zip(rows, self._rows)):
            self.beginResetModel()
            self._rows = [list(r) for r in rows]
            self.endResetModel()
            return
        for r, (new, old) in enumerate(zip(rows, self._rows)):
            changed = [c for c, (a, b) in enumerate(zip(new, old)) if a != b]
            if not changed:
                continue
            self._rows[r] = list(new)
            self.dataChanged.emit(self.index(r, min(changed)), self.index(r, max(changed)))

    def cell(self, row: int, column: int) -> Cell:
        return self._rows[row][column]

    # --- contrato de Qt ------------------------------------------------------
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._headers)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self._headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        cell = self._rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return cell.text
        if role == Qt.ItemDataRole.ToolTipRole:
            return cell.tooltip or None
        if role == Qt.ItemDataRole.UserRole:
            return cell.user
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if cell.align_right else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.FontRole and cell.mono:
            return _MONO
        if role == Qt.ItemDataRole.ForegroundRole and cell.muted and self._muted is not None:
            return self._muted
        return None
