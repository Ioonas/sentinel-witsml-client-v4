"""Diálogos para crear log, trayectoria y mudLog, y para agregarles datos."""
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QCompleter,
    QListWidget,
    QListWidgetItem,
    QRadioButton,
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

from features.witsml_transmission.domain import units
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
from features.witsml_transmission.presentation.forms import _is_time as is_time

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
        self.warnings = QLabel()
        self.warnings.setObjectName("Warning")
        self.warnings.setWordWrap(True)
        self.warnings.hide()
        self.root.addWidget(self.warnings)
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

    def current_warnings(self) -> List[str]:
        return []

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
        try:
            warnings = self.current_warnings()
        except ValueError:
            warnings = []
        self.warnings.setText("\n".join(f"• {w}" for w in warnings))
        self.warnings.setVisible(bool(warnings))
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


class _UnitDelegate(QStyledItemDelegate):
    """Unidad editable con autocompletado desde el diccionario WITSML."""

    def createEditor(self, parent, option, index):  # noqa: N802
        combo = QComboBox(parent)
        combo.setEditable(True)
        combo.addItems(["", *units.all_units()])
        completer = QCompleter(combo.model(), combo)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
        combo.setCompleter(completer)
        return combo

    def setEditorData(self, editor, index):  # noqa: N802
        editor.setCurrentText(index.data() or "")

    def setModelData(self, editor, model, index):  # noqa: N802
        model.setData(index, editor.currentText().strip())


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

_INDEX_DEFAULTS = [("MD", "m", "double"), ("TIME", "", "date time")]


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
        self._units = _UnitDelegate(self.curves)
        self.curves.setItemDelegateForColumn(1, self._units)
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

    def current_warnings(self) -> List[str]:
        return self.form().warnings()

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

def _is_number(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


class _TableDialog(_FormDialog):
    headers: Sequence[str] = ()
    choices: Sequence[str] = ()  # valores de la última columna (lista cerrada WITSML)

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
        if self.choices:
            self._choice = _ChoiceDelegate(self.choices, self.table)
            self.table.setItemDelegateForColumn(len(self.headers) - 1, self._choice)
        self.body.addWidget(self.table, 1)
        self.body.addLayout(_row_buttons(self.table, self.validate, paste=self.paste_rows))
        self.table.itemChanged.connect(self.validate)
        self.uom.currentIndexChanged.connect(self.validate)

    def paste_rows(self, text: str) -> None:
        # Si la fila empieza con un número no trae UID: se deja vacío y se genera al guardar.
        rows = [["", *r] if r and _is_number(r[0]) else r for r in parse_table(text)]
        _fill(self.table, rows)
        self.validate()

    def _values(self) -> List[List[str]]:
        rows = [[_cell(self.table, r, c) for c in range(len(self.headers))] for r in range(self.table.rowCount())]
        return [r for r in rows if any(r)]


class TrajectoryDialog(_TableDialog):
    headers = ("UID", "MD", "TVD", "Inclinación (°)", "Azimut (°)", "Tipo de estación")
    choices = units.TRAJ_STATION_TYPES

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, *, append_to: str = "",
                 name: str = "", existing_uids: frozenset = frozenset()) -> None:
        self.existing_uids = existing_uids
        title = f"Agregar estaciones a {name or append_to}" if append_to else "Nueva trayectoria"
        super().__init__(parent, limits, title,
                         "Estaciones: MD obligatoria; TVD, inclinación, azimut y tipo opcionales (por omisión «unknown»; "
                         "la primera suele ser «tie in point»). "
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
    headers = ("UID", "Tope (MD)", "Base (MD)", "Fuente de litología")
    choices = units.LITHOLOGY_SOURCES

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, *, append_to: str = "",
                 name: str = "", existing_uids: frozenset = frozenset()) -> None:
        self.existing_uids = existing_uids
        title = f"Agregar intervalos a {name or append_to}" if append_to else "Nuevo mudLog"
        super().__init__(parent, limits, title,
                         "Intervalos de geología: tope menor o igual que la base; fuente por omisión «interpreted». "
                         "Si no das UID se genera el siguiente libre (G1, G2…).",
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


# --------------------------------------------------------------------------
# Borrado de partes de un objeto
# --------------------------------------------------------------------------

class _ConfirmDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], title: str, warning: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self.root = QVBoxLayout(self)
        note = QLabel(warning)
        note.setWordWrap(True)
        note.setObjectName("Muted")
        self.body = QVBoxLayout()
        self.root.addLayout(self.body, 1)
        self.root.addWidget(note)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        ok.setText("Borrar")
        ok.setObjectName("Danger")
        # Una acción destructiva nunca es la de Enter: el botón por omisión es Cancelar.
        ok.setAutoDefault(False)
        ok.setDefault(False)
        cancel = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setText("Cancelar")
        cancel.setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.root.addWidget(self.buttons)

    def _enable(self, ok: bool) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(ok)


_IRREVERSIBLE = "El borrado se aplica en el servidor y no se puede deshacer."


class DeleteLogDataDialog(_ConfirmDialog):
    """Borra filas de un log por rango de índice o una curva completa (la curva índice no)."""

    def __init__(self, parent: Optional[QWidget], uid: str, curves: Sequence[Tuple[str, str, str]], *,
                 start: str, end: str, uom: str, time_index: bool) -> None:
        super().__init__(parent, f"Borrar datos de {uid}", _IRREVERSIBLE)
        self._time = time_index
        self._uids = {m: u or m for m, _, u in curves}
        self.mode_range = QRadioButton("Filas en un rango de índice")
        self.mode_curve = QRadioButton("Una curva completa")
        group = QButtonGroup(self)
        group.addButton(self.mode_range)
        group.addButton(self.mode_curve)
        self.body.addWidget(self.mode_range)
        form = QFormLayout()
        unit = "" if time_index else f" ({uom})"
        self.start = QLineEdit(start)
        self.end = QLineEdit(end)
        form.addRow(f"Desde{unit}", self.start)
        form.addRow(f"Hasta{unit}", self.end)
        self.body.addLayout(form)
        self.body.addWidget(self.mode_curve)
        self.curve = QComboBox()
        self.curve.addItems([m for m, _, _ in curves[1:]])
        self.body.addWidget(self.curve)
        self.problem = QLabel()
        self.problem.setObjectName("Error")
        self.body.addWidget(self.problem)
        self.mode_range.setChecked(True)
        self.mode_curve.setEnabled(self.curve.count() > 0)
        for w in (self.start, self.end):
            w.textChanged.connect(self._check)
        group.buttonToggled.connect(lambda *_: self._check())
        self._check()

    def _range_error(self) -> str:
        a, b = self.start.text().strip(), self.end.text().strip()
        if not a or not b:
            return "Indica el inicio y el fin del rango."
        if self._time:
            if not (is_time(a) and is_time(b)):
                return "Usa fechas ISO 8601, por ejemplo 2026-12-01T08:00:00Z."
            return "" if a <= b else "El inicio debe ser anterior al fin."
        if not (_is_number(a) and _is_number(b)):
            return "El rango debe ser numérico."
        return "" if float(a) <= float(b) else "El inicio debe ser menor o igual que el fin."

    def _check(self) -> None:
        error = self._range_error() if self.mode_range.isChecked() else ""
        self.problem.setText(error)
        self.start.setEnabled(self.mode_range.isChecked())
        self.end.setEnabled(self.mode_range.isChecked())
        self.curve.setEnabled(self.mode_curve.isChecked())
        self._enable(not error)

    def selection(self) -> tuple:
        if self.mode_curve.isChecked():
            return ("curve", self._uids[self.curve.currentText()])
        return ("range", self.start.text().strip(), self.end.text().strip())


class DeleteNodesDialog(_ConfirmDialog):
    """Elige estaciones de trayectoria o intervalos de mudLog para borrar."""

    def __init__(self, parent: Optional[QWidget], title: str, nodes: Sequence[Tuple[str, str]]) -> None:
        super().__init__(parent, f"Borrar {title[0].lower()}{title[1:]}", _IRREVERSIBLE)
        self.items = QListWidget()
        for uid, detail in nodes:
            item = QListWidgetItem(f"{uid}  ·  {detail}")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.items.addItem(item)
        self.body.addWidget(QLabel(title))
        self.body.addWidget(self.items, 1)
        self.items.itemChanged.connect(lambda *_: self._enable(bool(self.checked())))
        self._enable(False)

    def checked(self) -> List[str]:
        return [self.items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.items.count())
                if self.items.item(i).checkState() == Qt.CheckState.Checked]


# Delegados reutilizables en otros paneles.
UnitDelegate = _UnitDelegate
ChoiceDelegate = _ChoiceDelegate
