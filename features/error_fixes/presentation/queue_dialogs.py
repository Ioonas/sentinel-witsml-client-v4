"""Corrección sobre la cola en disco: el lote rechazado de un destino y la cuarentena."""
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from features.error_fixes.application.fix_service import FixService, code_of
from features.error_fixes.domain.diagnose import diagnose_rows, fix_rows
from features.error_fixes.presentation.diagnosis_view import DiagnosisView


class RejectedBatchDialog(QDialog):
    """«Cómo corregirlo…» de la barra de rechazo: corrige las filas en disco y reintenta."""

    def __init__(self, parent: Optional[QWidget], fixer: FixService, source: str, dest: str) -> None:
        super().__init__(parent)
        self.fixer, self.source, self.dest = fixer, source, dest
        self.setWindowTitle(f"Corregir el lote rechazado · {dest}")
        self.setMinimumWidth(620)
        root = QVBoxLayout(self)
        root.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        self.view = DiagnosisView(self)
        root.addWidget(self.view)
        diagnosis, rows, _ = fixer.rejected_batch(source, dest)
        info = QLabel(f"Lote en la cola: {len(rows)} filas"
                      + (f", de {rows[0][0]} a {rows[-1][0]}." if rows else "."))
        info.setObjectName("Muted")
        root.insertWidget(0, info)
        self.view.show_diagnosis(diagnosis)
        self.view.fix_requested.connect(self.run_fix)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def run_fix(self, fix_id: str) -> None:
        try:
            if fix_id == "add_curves":
                self.view.show_result("Agregando las curvas al log…", True)
                self.fixer.add_missing_curves(self.source, self.dest, self._curves_added)
                return
            summary = self.fixer.fix_rejected(self.source, self.dest, fix_id)
        except ValueError as exc:
            self.view.show_result(str(exc), False)
            return
        self.view.show_result(f"Corregido en la cola ({summary}); se reintenta el envío.", True)
        for b in self.view.fix_buttons:
            b.setEnabled(False)

    def _curves_added(self, result) -> None:
        if isinstance(result, list):
            self.view.show_result(f"Curvas agregadas: {', '.join(result)}. Se reintenta el envío.", True)
            for b in self.view.fix_buttons:
                b.setEnabled(False)
        else:
            self.view.show_result(f"No se pudieron agregar: {result}", False)


class QuarantineDialog(QDialog):
    """Lotes apartados de un destino: diagnóstico, corrección, reintegrar a la cola o descartar."""

    def __init__(self, parent: Optional[QWidget], fixer: FixService, source: str, dest: str) -> None:
        super().__init__(parent)
        self.fixer, self.source, self.dest = fixer, source, dest
        self.store = fixer.c.spool
        self._rows: List[List[str]] = []
        self.setWindowTitle(f"Cuarentena · {dest}")
        self.resize(820, 520)
        root = QVBoxLayout(self)
        hint = QLabel("Lotes que se apartaron de la cola por un rechazo del servidor. Corrige y reintégralos (salen "
                      "antes que los datos más nuevos) o descártalos.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)
        body = QHBoxLayout()
        self.batches = QListWidget()
        self.batches.setMaximumWidth(280)
        self.batches.setWordWrap(True)
        body.addWidget(self.batches)
        right = QVBoxLayout()
        self.view = DiagnosisView(self)
        right.addWidget(self.view)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.discard_btn = QPushButton("Descartar lote…")
        self.discard_btn.setObjectName("Danger")
        self.requeue_btn = QPushButton("Reintegrar a la cola")
        self.requeue_btn.setObjectName("Primary")
        actions.addWidget(self.discard_btn)
        actions.addWidget(self.requeue_btn)
        right.addLayout(actions)
        right.addStretch(1)
        body.addLayout(right, 1)
        root.addLayout(body, 1)
        self.empty = QLabel("No hay lotes en cuarentena.")
        self.empty.setObjectName("EmptyState")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.batches.currentItemChanged.connect(lambda *_: self._show())
        self.view.fix_requested.connect(self.apply)
        self.requeue_btn.clicked.connect(self.requeue)
        self.discard_btn.clicked.connect(self.discard)
        self.reload()

    def reload(self) -> None:
        self.segments = self.fixer.quarantined(self.source, self.dest)
        self.batches.clear()
        for s in self.segments:
            item = QListWidgetItem(f"{s.first_index} → {s.last_index}\n{len(s.rows)} filas · {s.last_error or 'rechazado'}")
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            self.batches.addItem(item)
        has = bool(self.segments)
        self.empty.setVisible(not has)
        for w in (self.view, self.requeue_btn, self.discard_btn):
            w.setEnabled(has)
        if has:
            self.batches.setCurrentRow(0)

    def _segment(self):
        row = self.batches.currentRow()
        return self.segments[row] if 0 <= row < len(self.segments) else None

    def _show(self) -> None:
        seg = self._segment()
        if seg is None:
            return
        self._rows = [list(r) for r in seg.rows]
        self.view.show_diagnosis(diagnose_rows(code_of(seg.last_error), seg.last_error, list(seg.header.mnemonics),
                                               self._rows))
        self.view.result.hide()

    def apply(self, fix_id: str) -> None:
        seg = self._segment()
        if seg is None:
            return
        try:
            self._rows, summary = fix_rows(fix_id, self._rows, list(seg.header.mnemonics))
        except ValueError as exc:
            self.view.show_result(str(exc), False)
            return
        self.view.show_result(f"Corrección lista ({summary}). Reintégralo a la cola para enviarlo.", True)

    def requeue(self) -> None:
        seg = self._segment()
        if seg is None:
            return
        self.fixer.requeue(self.source, self.dest, seg.id, self._rows)
        self.reload()

    def discard(self) -> None:
        seg = self._segment()
        if seg is None or QMessageBox.question(
                self, "Descartar lote", f"¿Descartar {len(seg.rows)} filas de la cuarentena? No se enviarán y quedará "
                "registrado en Auditoría.") != QMessageBox.StandardButton.Yes:
            return
        self.store.delete([seg.id])
        self.fixer.c._audit_queue("QueueDiscarded", f"{len(seg.rows)} filas descartadas de la cuarentena",
                                  f"{self.source} › {self.dest}", -1, seg.last_error)
        self.reload()
