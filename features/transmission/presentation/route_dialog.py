"""
Diálogo «Re-enrutar canales»: para los canales elegidos, de qué código de la trama se leen.

Propone los códigos que llegan en vivo y el perfil no lee (con su valor, para reconocer el dato),
y el catálogo WITS dice qué es cada código. Errores y avisos se ven antes de aplicar.
"""
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QDialogButtonBox, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)

from features.channel_mapping.domain.catalog import WITS0_CATALOG, describe_code
from features.channel_mapping.domain.conversion import sources_for
from features.channel_mapping.domain.routing import ChannelRoute
from ui.tables import bulk_update, in_bulk

Row = Tuple[str, str, str, Optional[ChannelRoute]]  # código del perfil, mnemónico, unidad, ruta actual
Validator = Callable[[List[ChannelRoute]], Tuple[List[str], List[str]]]

COLUMNS = ["Código", "Mnemónico", "Llega en", "Valor ahora", "Unidad de origen"]
COL_PHYS, COL_NOW, COL_UNIT = 2, 3, 4


class RouteDialog(QDialog):
    def __init__(self, rows: Sequence[Row], candidates: Sequence[Tuple[str, str]], validate: Validator,
                 index_code: str = "", frame: Optional[dict] = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Re-enrutar canales")
        self.setMinimumWidth(640)
        self._rows, self._validate, self._index = list(rows), validate, index_code
        self._frame = dict(frame or {})
        root = QVBoxLayout(self)
        intro = QLabel("Elige de qué código de la trama se lee cada canal. El perfil no cambia: el re-enrutamiento "
                       "es solo de esta transmisión. Deja el código del perfil para no re-enrutar.")
        intro.setWordWrap(True)
        root.addWidget(intro)
        self.table = QTableWidget(len(self._rows), len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for c, tip in enumerate(("Código del perfil (estándar WITS)", "Curva que recibe el dato",
                                 "Código de la trama del que se lee; escribe o elige uno que esté llegando",
                                 "Último valor que llegó por ese código y qué es según el catálogo WITS",
                                 "Opcional: unidad en la que el equipo manda el dato por ese código")):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        self._suggestions = [f"{code} · {value}" + (f" · {WITS0_CATALOG[code][0]}" if code in WITS0_CATALOG else "")
                             for code, value in candidates]
        catalog = [f"{code} · {mnem}" for code, (mnem, _u, _d) in sorted(WITS0_CATALOG.items())]
        with bulk_update(self.table):  # con muchos canales, una sola medición de columnas
            for r, (code, mnemonic, unit, route) in enumerate(self._rows):
                for c, text in enumerate((code, mnemonic)):
                    item = QTableWidgetItem(text)
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    item.setToolTip(describe_code(code))
                    self.table.setItem(r, c, item)
                phys = QComboBox()
                phys.setEditable(True)
                phys.addItem(code)  # el propio código: sin re-enrutar
                phys.addItems(self._suggestions)
                completer = QCompleter(catalog + self._suggestions, phys)
                completer.setFilterMode(Qt.MatchFlag.MatchContains)
                completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                phys.setCompleter(completer)
                phys.setCurrentText(route.physical if route else code)
                phys.setAccessibleName(f"Llega en, {mnemonic}")
                phys.currentTextChanged.connect(self._refresh)
                self.table.setCellWidget(r, COL_PHYS, phys)
                now = QTableWidgetItem()
                now.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table.setItem(r, COL_NOW, now)
                units = QComboBox()
                for u in self._unit_options(code, unit):
                    units.addItem(u or f"Igual que el perfil ({unit})" if not u else u, u)
                units.setCurrentIndex(max(0, units.findData(route.from_unit if route else "")))
                units.setEnabled(code != index_code)
                units.setToolTip("No aplica al índice." if code == index_code else
                                 "Si el equipo manda este dato en otra unidad, la transmisión la convierte.")
                units.currentIndexChanged.connect(self._refresh)
                self.table.setCellWidget(r, COL_UNIT, units)
        root.addWidget(self.table, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        root.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.apply_btn = buttons.addButton("Aplicar", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_btn.setToolTip("Aplicar · guarda el re-enrutamiento de esta transmisión")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._refresh()

    @staticmethod
    def _unit_options(code: str, unit: str) -> List[str]:
        return [""] + [u for u in (sources_for(unit) if unit else []) if u != unit]

    # ---- lectura ---------------------------------------------------------------------------

    def mnemonics(self) -> List[str]:
        return [m for _c, m, _u, _r in self._rows]

    def suggestions(self) -> List[str]:
        return list(self._suggestions)

    def unit_options(self, row: int) -> List[str]:
        combo: QComboBox = self.table.cellWidget(row, COL_UNIT)
        return [combo.itemData(i) for i in range(combo.count())]

    def set_physical(self, row: int, text: str) -> None:
        self.table.cellWidget(row, COL_PHYS).setCurrentText(text)

    def routes(self) -> List[ChannelRoute]:
        """Las rutas de las filas del diálogo (las que quedan en su propio código no se incluyen)."""
        out = []
        for r, (code, _m, _u, _route) in enumerate(self._rows):
            physical = self._physical(r)
            from_unit = self.table.cellWidget(r, COL_UNIT).currentData() or ""
            if physical != code:
                out.append(ChannelRoute(code, physical, from_unit))
        return out

    def _physical(self, row: int) -> str:
        return self.table.cellWidget(row, COL_PHYS).currentText().split("·")[0].strip()

    def codes(self) -> List[str]:
        return [code for code, _m, _u, _r in self._rows]

    # ---- validación ------------------------------------------------------------------------

    @in_bulk("table")
    def _refresh(self, *_args) -> None:
        for r in range(len(self._rows)):  # qué trae ahora cada código elegido
            code = self._physical(r)
            value = self._frame.get(code)
            name = WITS0_CATALOG.get(code, ("", "", ""))[0]
            cell = self.table.item(r, COL_NOW)
            cell.setText(" · ".join(x for x in ((value if value is not None else "sin datos"), name) if x))
            cell.setToolTip(describe_code(code) if len(code) == 4 and code.isdigit() else "Código no válido")
        errors, warnings = self._validate(self.routes())
        self.apply_btn.setEnabled(not errors)
        lines = [f"✕ {e}" for e in errors] + [f"⚠ {w}" for w in warnings]
        self.message.setText("\n".join(lines))
        self.message.setObjectName("Error" if errors else "Warning" if warnings else "Muted")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
