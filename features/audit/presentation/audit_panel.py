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
from features.audit.domain.entry import AuditEntry
from shared.licensing import AllowAllGate, LicenseGate, Module, requirement_hint
from ui.styles.tokens import DARK

COLUMNS = ["Hora", "Operación", "Objeto", "UID", "Pozo / wellbore", "Detalle", "Resultado", "Mensaje", "ms"]
_OPERATIONS = {"AddToStore": "Alta", "UpdateInStore": "Actualización", "DeleteFromStore": "Borrado",
               "SourceSilent": "Fuente callada", "SourceResumed": "Fuente reanudada"}
_WARNINGS = {"SourceSilent"}  # eventos de las fuentes: aviso, no error del servidor


class _Bridge(QObject):
    """Lleva las entradas nuevas al hilo de la interfaz."""
    arrived = Signal(object)


def _time(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso


def _result(e: AuditEntry) -> str:
    if e.operation in _WARNINGS:
        return "Aviso"
    if e.code > 0:
        return "Correcto"
    return "Sin respuesta" if e.code == 0 else f"Error {e.code}"


def _cells(e: AuditEntry):
    parents = " / ".join(x for x in (e.uid_well, e.uid_wellbore) if x)
    return [_time(e.time), _OPERATIONS.get(e.operation, e.operation), e.object_type, e.uid, parents,
            e.detail, _result(e), e.message, str(e.duration_ms)]


class AuditPanel(QWidget):
    def __init__(self, log: AuditLog, gate: Optional[LicenseGate] = None) -> None:
        super().__init__()
        self.gate = gate or AllowAllGate()
        self.log = log
        self._bridge = _Bridge()
        self._bridge.arrived.connect(self._prepend)
        log.subscribe(self._bridge.arrived.emit)
        self._build()
        for e in reversed(log.recent()):
            self._prepend(e)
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
        self.search.setPlaceholderText("Buscar por UID, objeto, detalle o mensaje")
        self.operation = QComboBox()
        self.operation.addItem("Todas las operaciones", "")
        for key, label in _OPERATIONS.items():
            self.operation.addItem(label, label)
        self.only_errors = QCheckBox("Solo errores")
        self.export_btn = QPushButton("Exportar CSV…")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.operation)
        bar.addWidget(self.only_errors)
        bar.addWidget(self.export_btn)
        root.addLayout(bar)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(4, 220)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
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
        self.export_btn.clicked.connect(self._export)
        if not self.gate.allows(Module.REPORTING):
            self.export_btn.setEnabled(False)
            self.export_btn.setToolTip(requirement_hint(Module.REPORTING))

    def _prepend(self, e: AuditEntry) -> None:
        self.table.insertRow(0)
        for c, value in enumerate(_cells(e)):
            item = QTableWidgetItem(value)
            if len(value) > 20:
                item.setToolTip(value)
            if c == 6 and not e.ok:
                item.setForeground(QColor(DARK.warning_text if e.operation in _WARNINGS else DARK.danger_text))
                item.setData(Qt.ItemDataRole.UserRole, "error")
            self.table.setItem(0, c, item)
        self.table.item(0, 0).setData(Qt.ItemDataRole.UserRole + 1, e.ok)
        if self.table.rowCount() > 5000:
            self.table.removeRow(self.table.rowCount() - 1)
        self._apply_row(0)
        self._update_count()

    def _matches(self, r: int) -> bool:
        if self.only_errors.isChecked() and self.table.item(r, 0).data(Qt.ItemDataRole.UserRole + 1):
            return False
        op = self.operation.currentData()
        if op and self.table.item(r, 1).text() != op:
            return False
        needle = self.search.text().strip().lower()
        if needle:
            haystack = " ".join(self.table.item(r, c).text() for c in (2, 3, 4, 5, 7)).lower()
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

    def export_to(self, path: Path) -> int:
        """Exporta las filas visibles. Devuelve cuántas escribió."""
        rows = [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]
        with Path(path).open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel respeta acentos
            writer = csv.writer(f)
            writer.writerow(COLUMNS)
            for r in rows:
                writer.writerow([self.table.item(r, c).text() for c in range(len(COLUMNS))])
        return len(rows)

    def _export(self) -> None:
        name = f"auditoria-{datetime.now():%Y%m%d-%H%M}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar auditoría", str(Path.home() / name), "CSV (*.csv)")
        if path:
            n = self.export_to(Path(path))
            self.count.setText(f"{n} operaciones exportadas a {path}")
