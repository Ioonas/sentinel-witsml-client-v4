"""
shared/presentation/dialogs/context_help_dialog.py
Diálogo modal reutilizable de ayuda contextual para las vistas de Sentinel.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
)

from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from shared.presentation.widgets.industrial_card import IndustrialCard
from ui.styles.density import DensityMetrics
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


@dataclass(frozen=True)
class HelpSection:
    """Bloque de contenido de ayuda: título, descripción y acciones disponibles."""

    title: str
    description: str = ""
    bullets: Sequence[str] = ()

    def as_text(self) -> str:
        parts = []
        if self.description:
            parts.append(self.description.strip())
        if self.bullets:
            parts.append("\n".join(f"• {item.strip()}" for item in self.bullets if item.strip()))
        return "\n\n".join(part for part in parts if part)


class ContextHelpDialog(BaseIndustrialDialog):
    """Presenta la ayuda específica de la vista que la invoca."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        sections: Iterable[HelpSection] = (),
        parent: Optional[QWidget] = None,
    ):
        super().__init__(
            title=title,
            icon_ref=AppIcon.HELP,
            subtitle=subtitle,
            parent=parent,
        )
        self._apply_help_minimum_size(self._density)
        self._theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self._theme_manager.tokens

        self.btn_accept.setVisible(False)
        self.btn_cancel.setVisible(False)

        self.btn_close = QPushButton(" Cerrar")
        self.btn_close.setDefault(True)
        self.btn_close.clicked.connect(self.accept)
        self.footer_layout.addWidget(self.btn_close)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 6, 0)
        content_layout.setSpacing(self._density.card_spacing)
        self._scroll_content_layout = content_layout

        sections = list(sections)
        if not sections:
            empty = QLabel("Esta vista no tiene temas de ayuda adicionales.")
            empty.setWordWrap(True)
            content_layout.addWidget(empty)
        else:
            for section in sections:
                card = IndustrialCard(section.title, icon_ref=AppIcon.INFO)
                text_label = QLabel(section.as_text())
                text_label.setWordWrap(True)
                text_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
                card.add_widget(text_label)
                content_layout.addWidget(card)

        content_layout.addStretch(1)
        scroll.setWidget(content)
        self.content_layout.addWidget(scroll, 1)

        self._apply_theme(self._tokens)
        self._theme_manager.theme_changed.connect(self._apply_theme)

    def _apply_help_minimum_size(self, metrics: DensityMetrics) -> None:
        self.setMinimumSize(
            560 if metrics.is_compact else 640,
            400 if metrics.is_compact else 520,
        )

    def _apply_density(self, metrics: DensityMetrics) -> None:
        super()._apply_density(metrics)
        self._apply_help_minimum_size(metrics)
        if hasattr(self, "_scroll_content_layout"):
            self._scroll_content_layout.setSpacing(metrics.card_spacing)

    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.btn_close.setIcon(
            IconProvider.get_icon(AppIcon.CHECK, color=tokens.text_secondary)
        )
