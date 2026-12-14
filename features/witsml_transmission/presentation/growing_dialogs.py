"""Diálogos para crear log, trayectoria y mudLog, y para agregarles datos."""
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QStyledItemDelegate,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.objects import LOG_DATA_TYPES, Curve
from features.witsml_transmission.presentation.forms import (
    IntervalRow,
    LogForm,
    MudLogForm,
    StationRow,
    TrajectoryForm,
    curves_from,
    parse_table,
)

_MAX_SHOWN_ERRORS = 6
_PASTE_HINT = "Pega aquí filas copiadas de Excel o de un CSV (coma, punto y coma o tabulador)."


class _FormDialog(QDialog):
    """Base: UID y nombre, lista de errores en vivo y Guardar deshabilitado mientras haya errores."""

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, title: str, *,
                 uid: str = "", name: str = "", fixed_identity: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(620)
        self.limits = limits
        self.root = QVBoxLayout(self)
        self.header = QFormLayout()
        self.uid = QLineEdit(uid)
        self.uid.setPlaceholderText("Identificador único, sin espacios (máx. 64)")
        self.name = QLineEdit(name)
        if fixed_identity:
            self.uid.setReadOnly(True)
            self.name.setReadOnly(True)
        self.header.addRow("UID", self.uid)
        self.header.addRow("Nombre", self.name)
        self.root.addLayout(self.header)
        self.body = QVBoxLayout()
        self.root.addLayout(self.body, 1)
        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        self.root.addWidget(self.errors)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Guardar")
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("Primary")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.root.addWidget(self.buttons)
        self.uid.textChanged.connect(self.validate)
        self.name.textChanged.connect(self.validate)

    def current_errors(self) -> List[str]:  # pragma: no cover - lo definen las subclases
        raise NotImplementedError

    def validate(self) -> None:
        try:
            errors = self.current_errors()
        except ValueError as exc:
            errors = [str(exc)]
        shown = errors[:_MAX_SHOWN_ERRORS]
        if len(errors) > len(shown):
            shown.append(f"… y {len(errors) - len(shown)} más.")
        self.errors.setText("\n".join(f"• {e}" for e in shown))
        self.errors.setVisible(bool(errors))
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not errors)


class _ChoiceDelegate(QStyledItemDelegate):
    """Editor de celda con lista cerrada de valores."""

    def __init__(self, choices: Sequence[str], parent=None) -> None:
        super().__init__(parent)
        self._choices = list(choices)

    def createEditor(self, parent, option, index):  # noqa: N802 (API de Qt)
        combo = QComboBox(parent)
        combo.addItems(self._choices)
        return combo

    def setEditorData(self, editor, index):  # noqa: N802
        value = index.data() or self._choices[0]
        editor.setCurrentIndex(max(0, editor.findText(value)))

    def setModelData(self, editor, model, index):  # noqa: N802
        model.setData(index, editor.currentText())


def _table(headers: Sequence[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(list(headers))
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().setDefaultSectionSize(26)
    return table


def _cell(table: QTableWidget, row: int, col: int) -> str:
    item = table.item(row, col)
    return item.text().strip() if item else ""


def _fill(table: QTableWidget, rows: Sequence[Sequence[str]]) -> None:
    table.blockSignals(True)
    table.setRowCount(len(rows))
    for r, values in enumerate(rows):
        for c in range(table.columnCount()):
            table.setItem(r, c, QTableWidgetItem(values[c] if c < len(values) else ""))
    table.blockSignals(False)


def _row_buttons(table: QTableWidget, on_change: Callable[[], None],
                 paste: Optional[Callable[[str], None]] = None, add_text: str = "Agregar fila") -> QHBoxLayout:
    bar = QHBoxLayout()
    add = QPushButton(add_text)
    remove = QPushButton("Quitar seleccionadas")

    def do_add() -> None:
        table.insertRow(table.rowCount())
        on_change()

    def do_remove() -> None:
        for r in sorted({i.row() for i in table.selectedIndexes()}, reverse=True):
            table.removeRow(r)
        on_change()

    add.clicked.connect(do_add)
    remove.clicked.connect(do_remove)
    bar.addWidget(add)
    bar.addWidget(remove)
    if paste:
        clip = QPushButton("Pegar del portapapeles")
        clip.setToolTip("Reemplaza la tabla con las filas copiadas de Excel o de un CSV.")
        clip.clicked.connect(lambda: paste(QGuiApplication.clipboard().text()))
        bar.addWidget(clip)
    bar.addStretch(1)
    return bar


def _data_box() -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setPlaceholderText(_PASTE_HINT)
    box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return box


# --------------------------------------------------------------------------
# Log
# --------------------------------------------------------------------------

_INDEX_DEFAULTS = [("MD", "m", "double"), ("TIME", "s", "date time")]


class LogDialog(_FormDialog):
    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap) -> None:
        super().__init__(parent, limits, "Nuevo log")
        self.index_type = QComboBox()
        self.index_type.addItems(["Profundidad (measured depth)", "Tiempo (date time)"])
        self.header.addRow("Índice", self.index_type)

        self.body.addWidget(QLabel("Curvas. La primera es la curva índice."))
        self.curves = _table(["Mnemónico", "Unidad", "Tipo de dato"])
        self.curves.setMaximumHeight(170)
        self._types = _ChoiceDelegate(LOG_DATA_TYPES, self.curves)
        self.curves.setItemDelegateForColumn(2, self._types)
        self.body.addWidget(self.curves)
        self.body.addLayout(_row_buttons(self.curves, self.validate, add_text="Agregar curva"))

        self.body.addWidget(QLabel("Datos (opcional). Columnas en el orden de las curvas."))
        self.data = _data_box()
        self.body.addWidget(self.data, 1)
        self.preview = QLabel()
        self.preview.setObjectName("Muted")
        self.body.addWidget(self.preview)

        self.set_curves([_INDEX_DEFAULTS[0]])
        self.index_type.currentIndexChanged.connect(self._index_changed)
        self.curves.itemChanged.connect(self.validate)
        self.data.textChanged.connect(self.validate)
        self.validate()

    def set_curves(self, rows: Sequence[Sequence[str]]) -> None:
        _fill(self.curves, rows)
        self.validate()

    def _index_changed(self, idx: int) -> None:
        # Cambia la curva índice solo si sigue con los valores por omisión.
        current = [_cell(self.curves, 0, c) for c in range(3)] if self.curves.rowCount() else []
        if not current or tuple(current) in _INDEX_DEFAULTS:
            rest = [[_cell(self.curves, r, c) for c in range(3)] for r in range(1, self.curves.rowCount())]
            self.set_curves([_INDEX_DEFAULTS[idx], *rest])
        self.validate()

    def _curves(self) -> List[Curve]:
        rows = [[_cell(self.curves, r, c) for c in range(3)] for r in range(self.curves.rowCount())]
        return curves_from([r for r in rows if any(r)])

    def form(self) -> LogForm:
        return LogForm(self.uid.text().strip(), self.name.text().strip(), self._curves(),
                       parse_table(self.data.toPlainText()), time_index=self.index_type.currentIndex() == 1)

    def current_errors(self) -> List[str]:
        form = self.form()
        self.preview.setText(f"{len(form.rows)} filas · {len(form.rows) * len(form.curves)} puntos")
        return form.errors(self.limits)


class AppendLogDialog(_FormDialog):
    """Agrega filas a un log existente. Las curvas que no vengan quedan nulas en esas filas."""

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, uid: str,
                 curves: Sequence[Tuple[str, str]], *, time_index: bool, name: str = "") -> None:
        super().__init__(parent, limits, f"Agregar datos a {name or uid}", uid=uid, name=name or uid,
                         fixed_identity=True)
        self._curves = [Curve(m, u) for m, u in curves]
        self._time_index = time_index
        self.columns = QLabel("Columnas: " + ", ".join(c.mnemonic for c in self._curves))
        self.columns.setObjectName("Muted")
        self.columns.setWordWrap(True)
        self.body.addWidget(self.columns)
        self.data = _data_box()
        self.body.addWidget(self.data, 1)
        self.data.textChanged.connect(self.validate)
        self.validate()

    def rows(self) -> List[List[str]]:
        return parse_table(self.data.toPlainText())

    def current_errors(self) -> List[str]:
        rows = self.rows()
        if not rows:
            return ["Pega al menos una fila."]
        return LogForm(self.uid.text(), self.name.text(), self._curves, rows,
                       time_index=self._time_index).errors(self.limits)


# --------------------------------------------------------------------------
# Trayectoria y mudLog
# --------------------------------------------------------------------------

class _TableDialog(_FormDialog):
    headers: Sequence[str] = ()
    min_cols = 1  # columnas sin UID al pegar

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, title: str, hint: str, **kw) -> None:
        super().__init__(parent, limits, title, **kw)
        self.uom = QComboBox()
        self.uom.addItems(["m", "ft"])
        self.header.addRow("Unidad de profundidad", self.uom)
        hint_label = QLabel(hint)
        hint_label.setObjectName("Muted")
        hint_label.setWordWrap(True)
        self.body.addWidget(hint_label)
        self.table = _table(self.headers)
        self.body.addWidget(self.table, 1)
        self.body.addLayout(_row_buttons(self.table, self.validate, paste=self.paste_rows))
        self.table.itemChanged.connect(self.validate)
        self.uom.currentIndexChanged.connect(self.validate)

    def paste_rows(self, text: str) -> None:
        rows = parse_table(text)
        width = len(self.headers)
        # Sin columna UID: se deja vacía y se genera al guardar.
        _fill(self.table, [r if len(r) >= width else ["", *r] for r in rows])
        self.validate()

    def _values(self) -> List[List[str]]:
        rows = [[_cell(self.table, r, c) for c in range(len(self.headers))] for r in range(self.table.rowCount())]
        return [r for r in rows if any(r)]


class TrajectoryDialog(_TableDialog):
    headers = ("UID", "MD", "TVD", "Inclinación (°)", "Azimut (°)")

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, *, append_to: str = "",
                 name: str = "", existing_uids: frozenset = frozenset()) -> None:
        self.existing_uids = existing_uids
        title = f"Agregar estaciones a {name or append_to}" if append_to else "Nueva trayectoria"
        super().__init__(parent, limits, title,
                         "Estaciones: MD obligatoria; TVD, inclinación y azimut opcionales. "
                         "Si no das UID se genera el siguiente libre (S1, S2…).",
                         uid=append_to, name=name or append_to, fixed_identity=bool(append_to))
        self.validate()

    def form(self) -> TrajectoryForm:
        rows = [StationRow(*r) for r in self._values()]
        return TrajectoryForm(self.uid.text().strip(), self.name.text().strip(), rows, self.uom.currentText(),
                              existing_uids=self.existing_uids)

    def current_errors(self) -> List[str]:
        form = self.form()
        if not form.rows and self.uid.isReadOnly():
            return ["Agrega al menos una estación."]
        return form.errors(self.limits)


class MudLogDialog(_TableDialog):
    headers = ("UID", "Tope (MD)", "Base (MD)")

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, *, append_to: str = "",
                 name: str = "", existing_uids: frozenset = frozenset()) -> None:
        self.existing_uids = existing_uids
        title = f"Agregar intervalos a {name or append_to}" if append_to else "Nuevo mudLog"
        super().__init__(parent, limits, title,
                         "Intervalos de geología: tope menor que la base. Si no das UID se genera el siguiente libre (G1, G2…).",
                         uid=append_to, name=name or append_to, fixed_identity=bool(append_to))
        self.validate()

    def form(self) -> MudLogForm:
        rows = [IntervalRow(*r) for r in self._values()]
        return MudLogForm(self.uid.text().strip(), self.name.text().strip(), rows, self.uom.currentText(),
                          existing_uids=self.existing_uids)

    def current_errors(self) -> List[str]:
        form = self.form()
        if not form.rows and self.uid.isReadOnly():
            return ["Agrega al menos un intervalo."]
        return form.errors(self.limits)
