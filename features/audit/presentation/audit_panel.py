"""Panel "Auditoría": registro local de lo que el cliente escribió en el servidor."""
import csv
from typing import Optional
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.audit_xml_store import AuditXmlStore
from features.audit.domain.entry import AuditEntry
from features.audit.presentation.detail_dialog import AuditDetailDialog
from features.audit.presentation.labels import OPERATIONS, SOURCE_EVENTS, WARNINGS, result, when
from shared.licensing import AllowAllGate, LicenseGate, Module, requirement_hint
from ui.styles.tokens import DARK
from ui import layout_memory
from ui.icons import apply_icons, header_tips
from ui.tables import in_bulk

COLUMNS = ["Hora", "Operación", "Objeto", "UID", "Pozo / wellbore", "Detalle", "Resultado", "Mensaje", "ms",
           "Correlación"]
_CSV_EXTRA = ["HTTP", "Rango", "Curvas", "OptionsIn", "Bytes enviados", "Bytes recibidos"]
_OPERATIONS, _WARNINGS = OPERATIONS, WARNINGS
_ENTRY = Qt.ItemDataRole.UserRole + 2


class _Bridge(QObject):
    """Lleva las entradas nuevas al hilo de la interfaz."""
    arrived = Signal(object)


def _cells(e: AuditEntry):
    parents = " / ".join(x for x in (e.uid_well, e.uid_wellbore) if x)
    return [when(e.time), _OPERATIONS.get(e.operation, e.operation), e.object_type, e.uid, parents,
            e.detail, result(e), e.message, str(e.duration_ms), e.correlation_id[:8]]


class AuditPanel(QWidget):
    def __init__(self, log: AuditLog, gate: Optional[LicenseGate] = None,
                 xml_store: Optional[AuditXmlStore] = None, fixer=None) -> None:
        super().__init__()
        self.gate = gate or AllowAllGate()
        self.log = log
        self.xml_store = xml_store
        self.fixer = fixer  # FixService: correcciones desde el detalle de un error
        self._bridge = _Bridge()
        self._bridge.arrived.connect(self._prepend)
        log.subscribe(self._bridge.arrived.emit)
        self._build()
        self._reload()

        apply_icons(self, (
            ("export_btn", "download", "Exportar CSV · guarda en un CSV las entradas que se ven con el filtro", True),
            ("detail_btn", "", "Ver detalle · la petición, la respuesta y cómo corregir el error", False),
        ))
    @in_bulk("table")
    def _reload(self) -> None:
        """Reconstruye la tabla: lo comprimido (si se pidió), luego lo reciente; lo más nuevo arriba."""
        older = self.log.archived() if self.include_archive.isChecked() and hasattr(self.log, "archived") else []
        entries = list(reversed(older + list(reversed(self.log.recent()))))[:5000]  # lo más nuevo arriba (tope)
        # De una vez y en orden: insertar arriba una por una movía todas las filas (miles de entradas: segundos).
        self.table.setRowCount(len(entries))
        for r, e in enumerate(entries):
            self._set_row(r, e)
        self._apply_filter()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        title = QLabel("Auditoría")
        title.setObjectName("Title")
        hint = QLabel("Cada alta, actualización y borrado enviado al servidor, desde el panel WMLS o desde las "
                      f"fuentes WITS0, incluidos los que fallaron. Se guarda en {self.log.path}.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(hint)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Buscar por UID, objeto, detalle, mensaje o ID de correlación")
        self.operation = QComboBox()
        self.operation.addItem("Todas las operaciones", "")
        for key, label in _OPERATIONS.items():
            self.operation.addItem(label, label)
        # Las etiquetas largas no ensanchan la página (con letra grande no cabría en 1280×720).
        self.operation.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.operation.setMinimumContentsLength(12)
        self.search.setMinimumWidth(120)
        self.only_errors = QCheckBox("Solo errores")
        self.include_archive = QCheckBox("Con historial")
        self.include_archive.setToolTip("Las operaciones más viejas que el límite de Configuración se guardan en "
                                        "archivos .gz mensuales; márcalo para buscar también en ellas.")
        self.export_btn = QPushButton("Exportar CSV…")
        self.detail_btn = QPushButton("Ver detalle")
        self.detail_btn.setEnabled(False)
        self.detail_btn.setToolTip("También con doble clic en la fila")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.operation)
        bar.addWidget(self.only_errors)
        bar.addWidget(self.include_archive)
        bar.addWidget(self.detail_btn)
        bar.addWidget(self.export_btn)
        root.addLayout(bar)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(4, 220)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        layout_memory.remember_header("auditoria.tabla", header)  # ancho y orden de las columnas
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        root.addWidget(self.table, 1)
        self.empty_hint = QLabel("Aún no hay operaciones registradas. Aparecerán aquí al crear, actualizar o "
                                 "borrar objetos, o al enviar datos desde una fuente WITS0.")
        self.empty_hint.setObjectName("Muted")
        self.empty_hint.setObjectName("EmptyState")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        root.addWidget(self.empty_hint, 1)  # ocupa el lugar de la tabla: el encabezado queda arriba
        self.count = QLabel()
        self.count.setObjectName("Muted")
        root.addWidget(self.count)

        self.search.textChanged.connect(self._apply_filter)
        self.operation.currentIndexChanged.connect(self._apply_filter)
        self.only_errors.toggled.connect(self._apply_filter)
        self.include_archive.toggled.connect(self._reload)
        self.export_btn.clicked.connect(self._export)
        self.detail_btn.clicked.connect(self._open_selected)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.open_detail(r).open())
        self.table.itemSelectionChanged.connect(self._selection_changed)
        if not self.gate.allows(Module.REPORTING):
            self.export_btn.setEnabled(False)
            self.export_btn.setToolTip(requirement_hint(Module.REPORTING))

    def _prepend(self, e: AuditEntry) -> None:
        self.table.insertRow(0)
        self._set_row(0, e)
        if self.table.rowCount() > 5000:
            self.table.removeRow(self.table.rowCount() - 1)
        self._apply_row(0)
        self._update_count()

    def _set_row(self, row: int, e: AuditEntry) -> None:
        for c, value in enumerate(_cells(e)):
            item = QTableWidgetItem(value)
            if len(value) > 20:
                item.setToolTip(value)
            if c == 9 and e.correlation_id:
                item.setToolTip(e.correlation_id)
            if c == 6 and not e.ok:
                item.setForeground(QColor(DARK.warning_text if e.operation in _WARNINGS else DARK.danger_text))
                item.setData(Qt.ItemDataRole.UserRole, "error")
            self.table.setItem(row, c, item)
        self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole + 1, e.ok)
        self.table.item(row, 0).setData(_ENTRY, e)

    def _matches(self, r: int) -> bool:
        if self.only_errors.isChecked() and self.table.item(r, 0).data(Qt.ItemDataRole.UserRole + 1):
            return False
        op = self.operation.currentData()
        if op and self.table.item(r, 1).text() != op:
            return False
        needle = self.search.text().strip().lower()
        if needle:
            haystack = " ".join([self.table.item(r, c).text() for c in (2, 3, 4, 5, 7)]
                                + [self.entry_at(r).correlation_id]).lower()
            return needle in haystack
        return True

    def _apply_row(self, r: int) -> None:
        self.table.setRowHidden(r, not self._matches(r))

    def _apply_filter(self) -> None:
        for r in range(self.table.rowCount()):
            self._apply_row(r)
        self._update_count()

    def _update_count(self) -> None:
        total = self.table.rowCount()
        shown = sum(1 for r in range(total) if not self.table.isRowHidden(r))
        self.count.setText(f"{shown} de {total} operaciones" if total else "")
        self.empty_hint.setVisible(total == 0)
        self.table.setVisible(total > 0)

    def _selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        self.detail_btn.setEnabled(bool(rows))
        entry = self.entry_at(rows[0].row()) if rows else None
        fixable = entry is not None and not entry.ok and entry.operation not in SOURCE_EVENTS
        # Un error del servidor se puede corregir desde su detalle: el botón lo anticipa.
        self.detail_btn.setText("Ver detalle y corregir…" if fixable else "Ver detalle")

    def column(self, name: str) -> int:
        return COLUMNS.index(name)

    def entry_at(self, row: int) -> AuditEntry:
        return self.table.item(row, 0).data(_ENTRY)

    def open_detail(self, row: int) -> AuditDetailDialog:
        e = self.entry_at(row)
        xml = self.xml_store.get(e.id) if (self.xml_store and not e.ok) else None
        return AuditDetailDialog(self, e, xml, fixer=self.fixer)

    def _open_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.open_detail(rows[0].row()).open()

    def export_to(self, path: Path) -> int:
        """Exporta las filas visibles, con el ID de correlación completo. Devuelve cuántas escribió."""
        rows = [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]
        with Path(path).open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel respeta acentos
            writer = csv.writer(f)
            writer.writerow(COLUMNS + _CSV_EXTRA)
            for r in rows:
                e = self.entry_at(r)
                cells = [self.table.item(r, c).text() for c in range(len(COLUMNS) - 1)]
                writer.writerow(cells + [e.correlation_id, str(e.http_status or ""), e.index_range, e.curves,
                                         e.options_in, str(e.bytes_out or ""), str(e.bytes_in or "")])
        return len(rows)

    def _export(self) -> None:
        name = f"auditoria-{datetime.now():%Y%m%d-%H%M}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar auditoría", str(Path.home() / name), "CSV (*.csv)")
        if path:
            n = self.export_to(Path(path))
            self.count.setText(f"{n} operaciones exportadas a {path}")
