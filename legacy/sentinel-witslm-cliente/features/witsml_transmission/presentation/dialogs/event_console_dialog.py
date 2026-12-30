"""
features/witsml_transmission/presentation/dialogs/event_console_dialog.py
Consola flotante no modal para el seguimiento de eventos y logs en tiempo real.
Totalmente compatible con múltiples signaturas de inicialización (audit_repo, parent).
"""
import time
from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTextEdit, QPushButton, QCheckBox, QWidget
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class EventConsoleDialog(QDialog):
    """Consola flotante no modal para monitoreo continuo de transacciones SOAP y telemetría."""

    def __init__(self, audit_repo_or_parent=None, parent: Optional[QWidget] = None, **kwargs):
        # Detección inteligente de orden de parámetros
        if parent is None and isinstance(audit_repo_or_parent, QWidget):
            real_parent = audit_repo_or_parent
            self.audit_repo = None
        else:
            real_parent = parent
            self.audit_repo = audit_repo_or_parent

        super().__init__(real_parent)
        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

        self.setWindowTitle("Consola de Eventos y Auditoría WITSML")
        self.resize(800, 500)
        self.setModal(False)
        self.setWindowFlags(Qt.Window | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)

    def _setup_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        # Área de Texto Monospaced
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        lay.addWidget(self.txt_log, 1)

        # Barra de Control Inferior
        bar = QHBoxLayout()
        self.chk_autoscroll = QCheckBox("Auto-scroll")
        self.chk_autoscroll.setChecked(True)
        bar.addWidget(self.chk_autoscroll)

        bar.addStretch()

        self.btn_clear = QPushButton(" Limpiar Consola")
        self.btn_clear.clicked.connect(self.txt_log.clear)
        bar.addWidget(self.btn_clear)

        self.btn_close = QPushButton(" Cerrar")
        self.btn_close.clicked.connect(self.close)
        bar.addWidget(self.btn_close)

        lay.addLayout(bar)

    def append_event(self, text: str, level: str = "info"):
        ts = time.strftime("%H:%M:%S")
        tokens = self._tokens
        color = tokens.text_primary
        if level == "error":
            color = tokens.semantic_error
        elif level == "warning":
            color = tokens.semantic_warning
        elif level == "success":
            color = tokens.semantic_success

        html = f'<span style="color: {tokens.text_secondary};">[{ts}]</span> <span style="color: {color};">{text}</span>'
        self.txt_log.append(html)

        if self.chk_autoscroll.isChecked():
            self.txt_log.moveCursor(QTextCursor.End)

    # Alias auditado para compatibilidad con código existente
    append_log = append_event

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.setStyleSheet(f"background-color: {tokens.bg_surface}; color: {tokens.text_primary};")
        self.txt_log.setStyleSheet(f"""
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 11px;
            background-color: {tokens.bg_canvas};
            color: {tokens.text_primary};
            border: 1px solid {tokens.border_default};
            border-radius: 4px;
        """)
        self.btn_clear.setIcon(IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error))
        self.btn_close.setIcon(IconProvider.get_icon(AppIcon.STATE_ERROR, color=tokens.text_secondary))