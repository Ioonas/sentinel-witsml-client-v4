"""
features/channel_mapping/presentation/dialogs/new_tab_dialog.py
Diálogo modal para crear o renombrar pestañas operativas de mapeo.
"""
from typing import Optional, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QFrame, QWidget
)
from PySide6.QtCore import Qt, Signal

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class NewTabDialog(QDialog):
    tab_confirmed = Signal(str)

    SUGGESTED_NAMES: List[str] = [
        "General", "Perforación", "Mudlogging",
        "MPD / Presión", "Direccional", "Cementación"
    ]

    def __init__(self, existing_tabs: Optional[List[str]] = None, current_name: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.existing_tabs = [t.strip().lower() for t in (existing_tabs or [])]
        self.original_name = current_name.strip()
        self.is_renaming = bool(self.original_name)

        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)

    def _setup_ui(self):
        self.setWindowTitle("Renombrar Pestaña" if self.is_renaming else "Nueva Pestaña")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumWidth(440)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        header_layout = QHBoxLayout()
        self.lbl_icon = QLabel()
        header_layout.addWidget(self.lbl_icon)

        self.lbl_title = QLabel("Editar nombre de la pestaña" if self.is_renaming else "Crear nueva pestaña operativa")
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: bold;")
        header_layout.addWidget(self.lbl_title, 1)
        layout.addLayout(header_layout)

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Nombre de la pestaña (ej. Mudlogging)...")
        self.txt_name.setClearButtonEnabled(True)
        if self.is_renaming:
            self.txt_name.setText(self.original_name)
            self.txt_name.selectAll()
        self.txt_name.textChanged.connect(self._validate_input)
        layout.addWidget(self.txt_name)

        self.lbl_validation = QLabel()
        self.lbl_validation.setStyleSheet("font-size: 11px;")
        self.lbl_validation.setVisible(False)
        layout.addWidget(self.lbl_validation)

        self.chips_frame = QFrame()
        chips_layout = QHBoxLayout(self.chips_frame)
        chips_layout.setContentsMargins(0, 4, 0, 4)
        chips_layout.setSpacing(6)

        for name in self.SUGGESTED_NAMES:
            btn_chip = QPushButton(name)
            btn_chip.setCursor(Qt.PointingHandCursor)
            btn_chip.clicked.connect(lambda checked=False, n=name: self._select_suggested(n))
            chips_layout.addWidget(btn_chip)
        chips_layout.addStretch()
        layout.addWidget(self.chips_frame)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)

        action_label = "Renombrar" if self.is_renaming else "Crear Pestaña"
        self.btn_confirm = QPushButton(action_label)
        self.btn_confirm.setDefault(True)
        self.btn_confirm.clicked.connect(self._on_confirm)
        btn_layout.addWidget(self.btn_confirm)

        layout.addLayout(btn_layout)
        self._validate_input(self.txt_name.text())

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        icon_ref = AppIcon.LOCK_UNLOCKED if self.is_renaming else AppIcon.ACTION_ADD
        self.lbl_icon.setPixmap(
            IconProvider.get_icon(icon_ref, color=tokens.border_focus).pixmap(18, 18)
        )
        self.btn_confirm.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_SAVE if self.is_renaming else AppIcon.ACTION_ADD, color="#FFFFFF")
        )
        self.btn_cancel.setIcon(
            IconProvider.get_icon(AppIcon.STATE_ERROR, color=tokens.text_secondary)
        )

    def _select_suggested(self, name: str):
        self.txt_name.setText(name)
        self.txt_name.setFocus()

    def _validate_input(self, text: str):
        cleaned = text.strip()
        if not cleaned:
            self.lbl_validation.setText("El nombre no puede estar vacío.")
            self.lbl_validation.setStyleSheet(f"color: {self._tokens.semantic_error}; font-size: 11px;")
            self.lbl_validation.setVisible(True)
            self.btn_confirm.setEnabled(False)
            return

        if cleaned.lower() != self.original_name.lower() and cleaned.lower() in self.existing_tabs:
            self.lbl_validation.setText("Ya existe una pestaña con este nombre.")
            self.lbl_validation.setStyleSheet(f"color: {self._tokens.semantic_warning}; font-size: 11px;")
            self.lbl_validation.setVisible(True)
            self.btn_confirm.setEnabled(False)
            return

        self.lbl_validation.setVisible(False)
        self.btn_confirm.setEnabled(True)

    def _on_confirm(self):
        val = self.txt_name.text().strip()
        if val:
            self.tab_confirmed.emit(val)
            self.accept()