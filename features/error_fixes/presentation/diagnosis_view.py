"""«Cómo corregirlo»: qué pasó, qué se encontró y las correcciones preparadas (botones)."""
from typing import List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from features.error_fixes.domain.diagnose import Diagnosis, FixResult


class DiagnosisView(QFrame):
    fix_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Surface")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        head = QLabel("CÓMO CORREGIRLO")
        head.setObjectName("SectionTitle")
        lay.addWidget(head)
        self.title = QLabel()
        self.title.setObjectName("Subtitle")
        self.title.setWordWrap(True)
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        self.findings = QLabel()
        self.findings.setObjectName("Muted")
        self.findings.setWordWrap(True)
        for w in (self.title, self.explanation, self.findings):
            lay.addWidget(w)
        self.buttons = QHBoxLayout()
        lay.addLayout(self.buttons)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.hide()
        lay.addWidget(self.result)
        self.fix_buttons: List[QPushButton] = []

    def show_diagnosis(self, d: Diagnosis) -> None:
        self.title.setText(f"{d.title} ({d.code})" if d.code else d.title)
        self.explanation.setText(d.explanation)
        self.findings.setText("\n".join(f"• {f}" for f in d.findings))
        self.findings.setVisible(bool(d.findings))
        for b in self.fix_buttons:
            b.deleteLater()
        self.fix_buttons = []
        while self.buttons.count():
            self.buttons.takeAt(0)
        for i, fix in enumerate(d.fixes):
            b = QPushButton(fix.label)
            b.setToolTip(fix.description)
            if i == 0:
                b.setObjectName("Primary")
            b.clicked.connect(lambda _=False, f=fix.id: self.fix_requested.emit(f))
            self.buttons.addWidget(b)
            self.fix_buttons.append(b)
        self.buttons.addStretch(1)
        if not d.fixes:
            none = QLabel("No hay una corrección automática para este caso; sigue la explicación.")
            none.setObjectName("Muted")
            self.buttons.insertWidget(0, none)

    def show_result(self, text: str, ok: bool) -> None:
        self.result.setObjectName("Success" if ok else "Error")
        self.result.style().unpolish(self.result)
        self.result.style().polish(self.result)
        self.result.setText(text)
        self.result.show()


class FixPreviewDialog(QDialog):
    """Antes de reenviar: resumen de cambios y el XML corregido junto al original."""

    def __init__(self, parent: Optional[QWidget], result: FixResult, original: str, target: str) -> None:
        super().__init__(parent)
        from features.audit.presentation.detail_dialog import pretty
        from features.audit.domain.entry import trim_data_rows
        self.setWindowTitle("Revisar la corrección")
        self.resize(860, 600)
        root = QVBoxLayout(self)
        op = {"AddToStore": "alta", "UpdateInStore": "actualización", "DeleteFromStore": "borrado"}.get(
            result.operation, result.operation)
        summary = QLabel(f"<b>{result.summary}</b><br>Se enviará como {op} a {target}"
                         + (f", en {len(result.batches)} lotes" if len(result.batches) > 1 else "") + ".")
        summary.setWordWrap(True)
        root.addWidget(summary)
        tabs = QTabWidget()
        for title, xml in (("Corregido", result.xml_in), ("Original", original)):
            view = QPlainTextEdit(trim_data_rows(pretty(xml))[0])
            view.setReadOnly(True)
            view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            tabs.addTab(view, title)
        root.addWidget(tabs, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.send_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.send_btn.setText("Reenviar corregido")
        self.send_btn.setObjectName("Primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
