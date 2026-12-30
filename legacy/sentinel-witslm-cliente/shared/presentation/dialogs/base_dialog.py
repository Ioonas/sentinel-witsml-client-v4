"""
shared/presentation/dialogs/base_dialog.py
Diálogo modal base que estandariza la cabecera, iconografía y botonera en Industrial Slate.
"""
from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QWidget
)
from PySide6.QtCore import Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class BaseIndustrialDialog(QDialog):
    def __init__(
        self,
        title: str,
        icon_ref: AppIcon = AppIcon.SETTINGS,
        subtitle: str = "",
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self.density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self.density_manager.metrics
        self._icon_ref = icon_ref
        self._subtitle_text = subtitle

        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setModal(True)

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(
            self._density.dialog_margin_h,
            self._density.dialog_margin_v,
            self._density.dialog_margin_h,
            self._density.dialog_margin_v,
        )
        self._root_layout.setSpacing(self._density.dialog_spacing)

        # Cabecera
        self._header_layout = QHBoxLayout()
        self._lbl_header_icon = QLabel()
        self._lbl_header_title = QLabel(title)
        self._lbl_header_title.setStyleSheet(
            f"font-size: {self._density.font_size_title}px; font-weight: bold;"
        )

        self._header_layout.addWidget(self._lbl_header_icon)
        self._header_layout.addWidget(self._lbl_header_title, 1)
        self._root_layout.addLayout(self._header_layout)

        if self._subtitle_text:
            self._lbl_subtitle = QLabel(self._subtitle_text)
            self._lbl_subtitle.setStyleSheet("font-size: 11px;")
            self._root_layout.addWidget(self._lbl_subtitle)

        # Contenedor central
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(self._density.card_spacing)
        self._root_layout.addWidget(self.content_widget, 1)

        # Separador
        self._separator = QFrame()
        self._separator.setFrameShape(QFrame.HLine)
        self._separator.setFrameShadow(QFrame.Sunken)
        self._root_layout.addWidget(self._separator)

        # Botonera
        self.footer_layout = QHBoxLayout()
        self.footer_layout.addStretch()

        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.clicked.connect(self.reject)
        self.footer_layout.addWidget(self.btn_cancel)

        self.btn_accept = QPushButton("Aceptar")
        self.btn_accept.setDefault(True)
        self.btn_accept.clicked.connect(self.accept)
        self.footer_layout.addWidget(self.btn_accept)

        self._root_layout.addLayout(self.footer_layout)
        self._apply_dialog_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_dialog_theme)
        self.density_manager.density_changed.connect(self._apply_density)

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._root_layout.setContentsMargins(
            metrics.dialog_margin_h,
            metrics.dialog_margin_v,
            metrics.dialog_margin_h,
            metrics.dialog_margin_v,
        )
        self._root_layout.setSpacing(metrics.dialog_spacing)
        self.content_layout.setSpacing(metrics.card_spacing)
        self._apply_dialog_theme(self._tokens)

    def _apply_dialog_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self._lbl_header_icon.setPixmap(
            IconProvider.get_icon(self._icon_ref, color=tokens.border_focus).pixmap(
                self._density.icon_size + 4, self._density.icon_size + 4
            )
        )
        self._lbl_header_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size_title}px; font-weight: bold;"
        )
        if hasattr(self, "_lbl_subtitle"):
            self._lbl_subtitle.setStyleSheet(
                f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
            )

        self._separator.setStyleSheet(f"background-color: {tokens.border_subtle}; border: none; min-height: 1px;")
        self.btn_cancel.setIcon(IconProvider.get_icon(AppIcon.STATE_ERROR, color=tokens.text_secondary))
        self.btn_accept.setIcon(IconProvider.get_icon(AppIcon.ACTION_SAVE, color=tokens.text_on_accent))
        self.btn_accept.setStyleSheet(f"""
            QPushButton {{
                background-color: {tokens.accent_primary};
                color: {tokens.text_on_accent};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: {self._density.button_padding_v}px {self._density.button_padding_h}px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {tokens.accent_hover};
                border-color: {tokens.border_focus};
            }}
        """)