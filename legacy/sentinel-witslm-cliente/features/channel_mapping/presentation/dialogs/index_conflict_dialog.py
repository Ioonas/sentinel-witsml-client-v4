"""
features/channel_mapping/presentation/dialogs/index_conflict_dialog.py
Diálogo modal para resolver conflictos de rol maestro al renombrar mnemónicos WITSML.
"""
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QRadioButton, QButtonGroup, QFrame
)
from PySide6.QtCore import Qt

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog


class IndexConflictDialog(BaseIndustrialDialog):
    """Diálogo modal para determinar la gobernanza del índice maestro al cambiar de mnemónico."""

    ACTION_PRESERVE = "preserve"
    ACTION_DEMOTE = "demote"
    ACTION_CANCEL = "cancel"

    def __init__(
        self,
        old_mnemonic: str,
        new_mnemonic: str,
        index_type: str = "Profundidad",
        parent: Optional[QWidget] = None
    ):
        self.old_mnemonic = old_mnemonic
        self.new_mnemonic = new_mnemonic
        self.index_type = index_type
        self._selected_action = self.ACTION_PRESERVE

        super().__init__(
            title="Resolución de Conflicto de Índice Maestro",
            icon_ref=AppIcon.INDEX_DEPTH if index_type.lower() == "profundidad" else AppIcon.INDEX_TIME,
            subtitle=f"El canal '{old_mnemonic}' posee el rol de Índice Maestro de {index_type}.",
            parent=parent
        )
        self.resize(500, 300)
        self._setup_content()

    def _setup_content(self):
        lay = self.content_layout
        tok = self._tokens

        panel_desc = QFrame()
        panel_desc.setStyleSheet(f"""
            QFrame {{
                background-color: {tok.bg_canvas};
                border: 1px solid {tok.border_subtle};
                border-radius: 6px;
                padding: 8px;
            }}
        """)
        p_lay = QVBoxLayout(panel_desc)
        p_lay.setContentsMargins(8, 8, 8, 8)

        lbl = QLabel(
            f"Está modificando el mnemónico <b>'{self.old_mnemonic}'</b> a <b>'{self.new_mnemonic}'</b>.<br>"
            f"Este canal funge actualmente como la referencia maestra de <b>{self.index_type}</b> para la transmisión WITSML."
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {tok.text_primary}; font-size: 11px;")
        p_lay.addWidget(lbl)
        lay.addWidget(panel_desc)

        self.bg_actions = QButtonGroup(self)

        self.rb_preserve = QRadioButton(f"Mantener rol de Índice Maestro de {self.index_type} para '{self.new_mnemonic}'")
        self.rb_preserve.setStyleSheet(f"color: {tok.text_primary}; font-weight: bold;")
        self.rb_preserve.setChecked(True)
        self.bg_actions.addButton(self.rb_preserve, 0)
        lay.addWidget(self.rb_preserve)

        self.rb_demote = QRadioButton(f"Degradar '{self.new_mnemonic}' a Canal Estándar (Sin Índice Maestro)")
        self.rb_demote.setStyleSheet(f"color: {tok.text_primary}; font-weight: bold;")
        self.bg_actions.addButton(self.rb_demote, 1)
        lay.addWidget(self.rb_demote)

        self.btn_accept.setText("Aplicar Cambio")
        self.btn_accept.setIcon(IconProvider.get_icon(AppIcon.CHECK, color="#FFFFFF"))
        self.btn_accept.clicked.connect(self._on_accept)

    def _on_accept(self):
        if self.rb_demote.isChecked():
            self._selected_action = self.ACTION_DEMOTE
        else:
            self._selected_action = self.ACTION_PRESERVE
        self.accept()

    def get_action(self) -> str:
        return self._selected_action