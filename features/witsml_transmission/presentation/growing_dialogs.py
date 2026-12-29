"""Diálogos para crear log, trayectoria y mudLog, y para agregarles datos."""
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPalette, QPen
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QTabWidget,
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
    QToolTip,
    QWidget,
)

from features.witsml_transmission.adapters.survey_files import SurveyFileError, read_survey
from features.witsml_transmission.domain import units
from features.witsml_transmission.domain.survey import (
    DLS_WARN_PER_30M, SurveyRow, dls_uom, flagged_stations, minimum_curvature, survey_findings,
)
from ui.styles.tokens import palette_named
from ui.fit import fit_to_screen, scroll_body
from ui.tables import bulk_update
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
        # El cuerpo se desplaza si no cabe (letra grande a 1280×720); errores y botones siempre abajo.
        self.root, self.footer = scroll_body(self)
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
        self.footer.addWidget(self.errors)
        self.warnings = QLabel()
        self.warnings.setObjectName("Warning")
        self.warnings.setWordWrap(True)
        self.warnings.hide()
        self.footer.addWidget(self.warnings)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Guardar")
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("Primary")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.footer.addWidget(self.buttons)
        self.uid.textChanged.connect(self.validate)
        self.name.textChanged.connect(self.validate)

    def showEvent(self, event) -> None:  # noqa: N802
        if not getattr(self, "_fitted", False):  # una vez: el tamaño que pida el contenido, sin pasar de la pantalla
            self._fitted = True
            fit_to_screen(self)
        super().showEvent(event)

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
    with bulk_update(table):
        _fill_rows(table, rows)


def _fill_rows(table: QTableWidget, rows: Sequence[Sequence[str]]) -> None:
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
    choices: Sequence[str] = ()  # valores de la columna de opciones (lista cerrada WITSML)
    choice_column: int = -1      # por omisión, la última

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
            column = self.choice_column if self.choice_column >= 0 else len(self.headers) - 1
            self.table.setItemDelegateForColumn(column, self._choice)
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


class SurveyPreview(QWidget):
    """Planta (N/S contra E/W) y perfil (TVD contra sección vertical) del survey.

    Ejes con marcas redondas y rejilla, cabezal (▲) y fondo (●) marcados, estaciones con dogleg alto
    resaltadas y, al pasar el cursor, los datos de la estación más cercana.
    """

    def __init__(self) -> None:
        super().__init__()
        self.points: List[Tuple[float, float, float, float]] = []  # (ns, ew, tvd, vsec)
        self.md: List[Optional[float]] = []
        self.flagged: set = set()  # índices con dogleg sospechoso: se dibujan resaltados
        self.warn_color = QColor(palette_named("dark").warning_text)  # el tema lo cambia al mostrarse
        self.unit = "m"
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setAccessibleName("Planta y perfil de la trayectoria")

    def set_points(self, points, unit: str, flagged=(), md=None) -> None:
        self.points, self.unit, self.flagged = list(points), unit, set(flagged)
        self.md = list(md) if md is not None else [None] * len(self.points)
        self.update()

    # ---- geometría ----------------------------------------------------------------

    def _panels(self):
        """[(rect, título, puntos (x, y), y hacia abajo, nombres de ejes, transformación)] de las dos vistas."""
        fh = self.fontMetrics().height()
        w, h = self.width(), self.height()
        half = w // 2
        left_pad, bottom_pad = self.fontMetrics().horizontalAdvance("−00000") + 6, 2 * fh + 6
        out = []
        for k, (title, pts, down, names) in enumerate((
                ("Planta (N arriba, E a la derecha)", [(ew, ns) for ns, ew, _, _ in self.points], False, ("E/W", "N/S")),
                ("Perfil (TVD hacia abajo)", [(vs, tvd) for _, _, tvd, vs in self.points], True, ("Sec. vert.", "TVD")))):
            x0 = k * half
            rect = QRectF(x0 + left_pad, fh + 12, half - left_pad - 10, h - fh - 12 - bottom_pad)
            transform = None
            if len(pts) >= 2:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6) * 1.08
                cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
                scale = min(rect.width(), rect.height()) / span

                def to_screen(x, y, rect=rect, cx=cx, cy=cy, scale=scale, down=down):
                    sy = (y - cy) * scale if down else -(y - cy) * scale
                    return QPointF(rect.center().x() + (x - cx) * scale, rect.center().y() + sy)
                transform = to_screen
                transform.inverse = (lambda sx, sy, rect=rect, cx=cx, cy=cy, scale=scale, down=down:
                                     (cx + (sx - rect.center().x()) / scale,
                                      cy + ((sy - rect.center().y()) / scale if down
                                            else -(sy - rect.center().y()) / scale)))
            out.append((rect, title, pts, down, names, transform))
        return out

    def screen_point(self, panel: int, index: int) -> QPointF:
        rect, _t, pts, _d, _n, transform = self._panels()[panel]
        return transform(*pts[index])

    def station_at(self, pos: QPointF, radius: float = 12.0) -> Optional[int]:
        """Estación más cercana al cursor en cualquiera de las dos vistas (None si no hay ninguna cerca)."""
        best, best_d = None, radius * radius
        for rect, _t, pts, _d, _n, transform in self._panels():
            if transform is None or not rect.adjusted(-radius, -radius, radius, radius).contains(pos):
                continue
            for k, pt in enumerate(pts):
                q = transform(*pt)
                d = (q.x() - pos.x()) ** 2 + (q.y() - pos.y()) ** 2
                if d <= best_d:
                    best, best_d = k, d
        return best

    def station_text(self, k: int) -> str:
        ns, ew, tvd, vs = self.points[k]
        md = self.md[k] if k < len(self.md) else None
        u = self.unit
        lines = [f"Estación {k + 1} de {len(self.points)}" + (" · dogleg alto" if k in self.flagged else "")]
        if md is not None:
            lines.append(f"MD {md:g} {u}")
        lines += [f"TVD {tvd:.1f} {u}", f"N/S {ns:.1f} {u} · E/W {ew:.1f} {u}", f"Sec. vertical {vs:.1f} {u}"]
        return "\n".join(lines)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        k = self.station_at(event.position())
        if k is None:
            QToolTip.hideText()
        else:
            QToolTip.showText(event.globalPosition().toPoint(), self.station_text(k), self)

    # ---- dibujo ---------------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        from features.object_viewer.domain.view_data import nice_ticks
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        text, line = pal.color(QPalette.ColorRole.Text), pal.color(QPalette.ColorRole.Highlight)
        grid, muted = pal.color(QPalette.ColorRole.Mid), pal.color(QPalette.ColorRole.PlaceholderText)
        fm = painter.fontMetrics()
        fh = fm.height()
        dense = len(self.points) > 80  # muchas estaciones: línea sola, sin un punto por estación
        for rect, title, pts, down, (xname, yname), transform in self._panels():
            painter.setPen(text)
            painter.drawText(QPointF(rect.left(), rect.top() - 6), title)
            painter.setPen(grid)
            painter.drawRect(rect)
            if transform is None:
                painter.setPen(text)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Sin estaciones suficientes")
                continue
            # rejilla y marcas en los dos ejes, en unidades del survey
            x_lo, y_hi = transform.inverse(rect.left(), rect.top())
            x_hi, y_lo = transform.inverse(rect.right(), rect.bottom())
            y_lo, y_hi = min(y_lo, y_hi), max(y_lo, y_hi)
            dash = QPen(grid, 1, Qt.PenStyle.DotLine)
            for xv in nice_ticks(x_lo, x_hi, max(3, int(rect.width() // 90))):
                q = transform(xv, y_lo)
                painter.setPen(dash)
                painter.drawLine(QPointF(q.x(), rect.top()), QPointF(q.x(), rect.bottom()))
                painter.setPen(muted)
                painter.drawText(QRectF(q.x() - 40, rect.bottom() + 2, 80, fh), Qt.AlignmentFlag.AlignHCenter,
                                 f"{xv:g}")
            for yv in nice_ticks(y_lo, y_hi, max(3, int(rect.height() // (fh * 2.5)))):
                q = transform(x_lo, yv)
                painter.setPen(dash)
                painter.drawLine(QPointF(rect.left(), q.y()), QPointF(rect.right(), q.y()))
                painter.setPen(muted)
                painter.drawText(QRectF(rect.left() - 80 - 4, q.y() - fh / 2, 80, fh),
                                 Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{yv:g}")
            painter.setPen(muted)
            painter.drawText(QRectF(rect.left(), rect.bottom() + fh + 2, rect.width(), fh),
                             Qt.AlignmentFlag.AlignHCenter, f"{xname} ({self.unit}) · eje vertical: {yname}")
            painter.save()
            painter.setClipRect(rect.adjusted(-6, -6, 6, 6))
            painter.setPen(QPen(line, 2))
            screen = [transform(x, y) for x, y in pts]
            for p1, p2 in zip(screen, screen[1:]):
                painter.drawLine(p1, p2)
            painter.setBrush(line)
            for i, q in enumerate(screen):
                if i in self.flagged:
                    painter.setPen(QPen(self.warn_color, 2))
                    painter.setBrush(self.warn_color)
                    painter.drawEllipse(q, 5, 5)
                    painter.setPen(QPen(line, 2))
                    painter.setBrush(line)
                elif not dense:
                    painter.drawEllipse(q, 2.5, 2.5)
            # cabezal (triángulo) y fondo (círculo con borde)
            head, end = screen[0], screen[-1]
            painter.setPen(QPen(text, 1.5))
            painter.setBrush(pal.color(QPalette.ColorRole.Base))
            painter.drawPolygon([QPointF(head.x(), head.y() - 7), QPointF(head.x() - 6, head.y() + 5),
                                 QPointF(head.x() + 6, head.y() + 5)])
            painter.setBrush(line)
            painter.drawEllipse(end, 5, 5)
            painter.restore()
        painter.end()


class TrajectoryDialog(_TableDialog):
    headers = ("UID", "MD", "TVD", "Inclinación (°)", "Azimut (°)", "Tipo de estación", "N/S", "E/W",
               "Sec. vertical", "DLS")
    choices = units.TRAJ_STATION_TYPES
    choice_column = 5
    _FIELDS = {"tvd": 2, "ns": 6, "ew": 7, "vsec": 8, "dls": 9}  # campo del survey → columna

    def __init__(self, parent: Optional[QWidget], limits: DataObjectCap, *, append_to: str = "",
                 name: str = "", existing_uids: frozenset = frozenset(), tie_in: Optional[SurveyRow] = None,
                 length_uom: str = "", dls_per_30m: float = DLS_WARN_PER_30M,
                 vs_azimuth: Optional[float] = None) -> None:
        self.existing_uids = existing_uids
        self.tie_in = tie_in
        self.dls_per_30m = dls_per_30m
        self._computed: set = set()
        self._writing = False
        title = f"Agregar estaciones a {name or append_to}" if append_to else "Nueva trayectoria"
        super().__init__(parent, limits, title,
                         "Estaciones: MD obligatoria; TVD, N/S, E/W, sección vertical y DLS se pueden calcular por "
                         "curvatura mínima. La primera estación de una trayectoria nueva suele ser «tie in point». "
                         "Si no das UID se genera el siguiente libre.",
                         uid=append_to, name=name or append_to, fixed_identity=bool(append_to))
        self.setMinimumWidth(860)
        # Dirección de la sección vertical: la del plan del pozo u objetivo (WITSML aziVertSect).
        self.vs_azimuth = QLineEdit("" if vs_azimuth is None else format(vs_azimuth, "g"))
        self.vs_azimuth.setPlaceholderText("Azimut del plan u objetivo, en grados (p. ej. 184.39)")
        self.vs_azimuth.setToolTip("La sección vertical proyecta el desplazamiento sobre esta dirección. "
                                   "Sin ella se usa el azimut de cierre de la última estación, que cambia "
                                   "conforme avanza el pozo.")
        if append_to:
            self.vs_azimuth.setReadOnly(True)
            self.vs_azimuth.setToolTip("Dirección guardada en la trayectoria (aziVertSect).")
        self.header.addRow("Dirección de la sección vertical", self.vs_azimuth)
        self.vs_azimuth.textChanged.connect(self._compute_changed)
        # Diez columnas: cada una a su contenido (se desplaza si no cabe) para no cortar encabezados.
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        tools = QHBoxLayout()
        self.import_btn = QPushButton("Importar archivo…")
        self.import_btn.setToolTip("Excel (.xlsx, .xlsm), CSV o TXT, o XML WITSML 1.4.1.1.")
        self.compute = QCheckBox("Completar con curvatura mínima")
        self.compute.setToolTip("Calcula TVD, N/S, E/W, sección vertical y DLS donde estén vacíos. "
                                "Los valores calculados se muestran en cursiva.")
        tools.addWidget(self.import_btn)
        tools.addWidget(self.compute)
        tools.addStretch(1)
        self.body.insertLayout(0, tools)
        self.import_notes = QLabel()
        self.import_notes.setObjectName("Muted")
        self.import_notes.setWordWrap(True)
        self.import_notes.hide()
        self.body.insertWidget(1, self.import_notes)
        self.tie_label = QLabel()
        self.tie_label.setObjectName("Muted")
        self.tie_label.setWordWrap(True)
        if tie_in is not None:
            self.tie_label.setText(
                f"Punto de enlace: última estación existente {tie_in.uid or ''} (MD {tie_in.md:g}, "
                f"incl. {tie_in.incl:g}°, azimut {tie_in.azi:g}°"
                + (f", TVD {tie_in.tvd:g}" if tie_in.tvd is not None else "") + ").")
        self.tie_label.setVisible(tie_in is not None)
        self.body.insertWidget(2, self.tie_label)
        # La tabla pasa a una pestaña; al lado, la vista previa.
        index = self.body.indexOf(self.table)
        self.body.removeWidget(self.table)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.table, "Estaciones")
        self.preview = SurveyPreview()
        self.tabs.addTab(self.preview, "Vista previa")
        self.body.insertWidget(index, self.tabs, 1)
        # La unidad se fija después de crear la vista previa: cambiarla dispara la validación.
        if length_uom:
            self.uom.setCurrentText(length_uom)
            self.uom.setEnabled(False)
            self.uom.setToolTip("Misma unidad que las estaciones existentes de la trayectoria.")
        self.import_btn.clicked.connect(self._choose_file)
        self.compute.toggled.connect(self._compute_changed)
        self.table.itemChanged.connect(self._cell_edited)
        self.validate()

    # ---- importar -------------------------------------------------------------

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importar survey", "",
                                              "Survey (*.xlsx *.xlsm *.csv *.txt *.xml);;Todos los archivos (*)")
        if path:
            self.import_file(path)

    def import_file(self, path) -> None:
        try:
            data = read_survey(path)
        except SurveyFileError as exc:
            self.import_notes.setObjectName("Error")
            self.import_notes.setText(f"No se pudo importar: {exc}")
            self._restyle(self.import_notes)
            self.import_notes.show()
            return
        notes = list(data.notes)
        invalid = sorted({r.type_station for r in data.rows if r.type_station
                          and r.type_station not in units.TRAJ_STATION_TYPES})
        if invalid:
            notes.append(f"Tipos de estación no válidos en WITSML ({', '.join(invalid)}) se cambiaron a «unknown»; "
                         "MWD o gyro son herramientas de survey, no tipos de estación.")
        fmt = lambda v: "" if v is None else format(v, "g")  # noqa: E731
        rows = []
        for r in data.rows:
            kind = r.type_station if r.type_station in units.TRAJ_STATION_TYPES else ("unknown" if r.type_station else "")
            rows.append([r.uid, fmt(r.md), fmt(r.tvd), fmt(r.incl), fmt(r.azi), kind, fmt(r.ns), fmt(r.ew),
                         fmt(r.vsec), fmt(r.dls)])
        if self.uom.isEnabled():
            self.uom.setCurrentText(data.length_uom)
        elif data.length_uom != self.uom.currentText():
            notes.append(f"El archivo está en {data.length_uom} y la trayectoria en {self.uom.currentText()}: "
                         "revisa las unidades antes de guardar.")
        self._computed.clear()
        _fill(self.table, rows)
        self.import_notes.setObjectName("Muted")
        self.import_notes.setText(f"{len(rows)} estaciones importadas de «{data.source}». " + " ".join(notes))
        self._restyle(self.import_notes)
        self.import_notes.show()
        self._recompute()
        self.validate()

    @staticmethod
    def _restyle(widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def paste_rows(self, text: str) -> None:
        self._computed.clear()
        super().paste_rows(text)
        self._recompute()
        self.validate()

    # ---- curvatura mínima ---------------------------------------------------------

    def is_computed(self, row: int, col: int) -> bool:
        return (row, col) in self._computed

    def _survey_rows(self) -> Optional[List[SurveyRow]]:
        """Filas del survey si todas traen MD, inclinación y azimut numéricos; si no, None."""
        out = []
        for r in range(self.table.rowCount()):
            values = [_cell(self.table, r, c) for c in range(len(self.headers))]
            if not any(values):
                continue
            try:
                md, incl, azi = float(values[1]), float(values[3]), float(values[4])
            except ValueError:
                return None
            row = SurveyRow(md, incl, azi, uid=values[0], type_station=values[5])
            for name, col in self._FIELDS.items():
                if values[col] and (r, col) not in self._computed:
                    try:
                        setattr(row, name, float(values[col]))
                    except ValueError:
                        return None
            out.append(row)
        return out

    def _compute_changed(self) -> None:
        self._recompute()
        self.validate()

    def _recompute(self) -> None:
        self._writing = True
        self.table.blockSignals(True)
        for r, c in self._computed:  # se quitan los calculados anteriores
            item = self.table.item(r, c)
            if item:
                item.setText("")
                font = item.font()
                font.setItalic(False)
                item.setFont(font)
                item.setToolTip("")
        self._computed.clear()
        rows = self._survey_rows() if self.compute.isChecked() else None
        if rows:
            filled = minimum_curvature(rows, self.uom.currentText(), tie_in=self.tie_in,
                                       vs_azimuth=self._vs_direction())
            table_rows = [r for r in range(self.table.rowCount())
                          if any(_cell(self.table, r, c) for c in range(len(self.headers)))]
            for r, row in zip(table_rows, filled):
                for name in row.computed:
                    col = self._FIELDS[name]
                    item = self.table.item(r, col)
                    if item is None:  # solo se inserta si la celda no existe (reinsertar la duplica en Qt)
                        item = QTableWidgetItem()
                        self.table.setItem(r, col, item)
                    item.setText(f"{getattr(row, name):.4f}".rstrip("0").rstrip("."))
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
                    item.setToolTip("Calculado por curvatura mínima")
                    self._computed.add((r, col))
        self.table.blockSignals(False)
        self._writing = False

    def _cell_edited(self, item: QTableWidgetItem) -> None:
        if self._writing:
            return
        self._computed.discard((item.row(), item.column()))  # lo escrito a mano ya no es calculado
        if self.compute.isChecked():
            self._recompute()

    # ---- formulario y revisión --------------------------------------------------------

    def form(self) -> TrajectoryForm:
        rows = [StationRow(uid=v[0], md=v[1], tvd=v[2], incl=v[3], azi=v[4], type_traj_station=v[5],
                           ns=v[6], ew=v[7], vsec=v[8], dls=v[9]) for v in self._values()]
        return TrajectoryForm(self.uid.text().strip(), self.name.text().strip(), rows, self.uom.currentText(),
                              existing_uids=self.existing_uids, azi_vert_sect=self.vs_azimuth.text().strip())

    def _vs_direction(self) -> Optional[float]:
        try:
            value = float(self.vs_azimuth.text().replace(",", "."))
        except ValueError:
            return None
        return value if 0 <= value <= 360 else None

    def _findings(self):
        rows = self._survey_rows()
        if not rows:
            self.preview.set_points([], self.uom.currentText())
            return [], []
        unit = self.uom.currentText()
        filled = minimum_curvature(rows, unit, tie_in=self.tie_in, vs_azimuth=self._vs_direction())
        flagged = flagged_stations(filled, unit, self.dls_per_30m)
        self.preview.warn_color = QColor(palette_named(QApplication.instance().property("theme_name") or "dark").warning_text)
        pts = [(r.ns or 0.0, r.ew or 0.0, r.tvd or 0.0, r.vsec or 0.0) for r in filled]
        if self.tie_in is not None and self.tie_in.tvd is not None:
            t = self.tie_in
            pts.insert(0, (t.ns or 0.0, t.ew or 0.0, t.tvd, t.vsec or 0.0))
        self.preview.set_points(pts, unit, flagged)
        self._mark_rows(filled, flagged, unit)
        errors, warnings = survey_findings(filled, unit, existing_last_md=self.tie_in.md if self.tie_in else None,
                                           new_trajectory=not self.uid.isReadOnly(), dls_per_30m=self.dls_per_30m)
        if self._vs_direction() is None and any("vsec" in r.computed for r in filled):
            warnings.append("Sin dirección de sección vertical: se usa el azimut de cierre de la última estación. "
                            "Escribe la dirección del plan para que la sección vertical no cambie al avanzar el pozo.")
        return errors, warnings

    def _mark_rows(self, filled, flagged, unit: str) -> None:
        """Resalta la MD de las estaciones con dogleg sospechoso (color y explicación)."""
        warn = QColor(palette_named(QApplication.instance().property("theme_name") or "dark").warning_text)
        normal = self.table.palette().color(QPalette.ColorRole.Text)
        table_rows = [r for r in range(self.table.rowCount())
                      if any(_cell(self.table, r, c) for c in range(len(self.headers)))]
        self.table.blockSignals(True)
        for i, (r, row) in enumerate(zip(table_rows, filled)):
            item = self.table.item(r, 1)
            if item is None:
                continue
            bad = i in flagged
            item.setForeground(warn if bad else normal)
            item.setToolTip(f"DLS de {row.dls:.2f} {dls_uom(unit)}: revisa inclinación y azimut de esta estación "
                            "y de la anterior." if bad else "")
        self.table.blockSignals(False)

    def current_errors(self) -> List[str]:
        form = self.form()
        if not form.rows and self.uid.isReadOnly():
            return ["Agrega al menos una estación."]
        return form.errors(self.limits) + self._findings()[0]

    def current_warnings(self) -> List[str]:
        return self._findings()[1]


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
        self.warning = warning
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


def _warning(server: str) -> str:
    """Aviso de borrado: dice en qué servidor se aplica y que no tiene vuelta atrás."""
    where = f"Servidor: {server}. " if server else ""
    return where + _IRREVERSIBLE


class DeleteLogDataDialog(_ConfirmDialog):
    """Borra filas de un log por rango de índice o una curva completa (la curva índice no)."""

    def __init__(self, parent: Optional[QWidget], uid: str, curves: Sequence[Tuple[str, str, str]], *,
                 start: str, end: str, uom: str, time_index: bool, server: str = "") -> None:
        super().__init__(parent, f"Borrar datos de {uid}", _warning(server))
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

    def __init__(self, parent: Optional[QWidget], title: str, nodes: Sequence[Tuple[str, str]],
                 server: str = "") -> None:
        super().__init__(parent, f"Borrar {title[0].lower()}{title[1:]}", _warning(server))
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
