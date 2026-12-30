"""
shared/presentation/widgets/industrial_card.py
Contenedor visual reutilizable para secciones y tarjetas de Industrial Slate.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
)

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class IndustrialCard(QFrame):
    """Tarjeta compacta con cabecera opcional, icono y cuerpo extensible."""

    def __init__(
        self,
        title: str = "",
        icon_ref: Optional[AppIcon] = None,
        subtitle: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("industrial_card")
        self._icon_ref = icon_ref
        self._theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self._theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(
            self._density.card_margin_h,
            self._density.card_margin_v,
            self._density.card_margin_h,
            self._density.card_margin_v,
        )
        self._root_layout.setSpacing(self._density.card_spacing)

        self.header_layout = QHBoxLayout()
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setSpacing(self._density.card_spacing)

        self._icon_label = QLabel()
        self._icon_label.setFixedSize(self._density.icon_size, self._density.icon_size)
        self.header_layout.addWidget(self._icon_label)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(0)

        self.title_label = QLabel(title)
        self.title_label.setWordWrap(False)
        title_layout.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        title_layout.addWidget(self.subtitle_label)

        self.header_layout.addLayout(title_layout, 1)

        self._header_actions = QHBoxLayout()
        self._header_actions.setContentsMargins(0, 0, 0, 0)
        self._header_actions.setSpacing(self._density.card_spacing)
        self.header_layout.addLayout(self._header_actions)

        self._root_layout.addLayout(self.header_layout)

        self.body = QWidget()
        self.body.setObjectName("industrial_card_body")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(self._density.card_spacing)
        self._root_layout.addWidget(self.body, 1)

        self._apply_theme(self._tokens)
        self._theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self._apply_density)

    def add_header_widget(self, widget: QWidget) -> None:
        """Añade una acción compacta a la cabecera de la tarjeta."""
        self._header_actions.addWidget(widget)

    def add_widget(self, widget: QWidget, stretch: int = 0) -> None:
        self.body_layout.addWidget(widget, stretch)

    def add_layout(self, layout) -> None:
        self.body_layout.addLayout(layout)

    def add_stretch(self, stretch: int = 1) -> None:
        self.body_layout.addStretch(stretch)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._root_layout.setContentsMargins(
            metrics.card_margin_h,
            metrics.card_margin_v,
            metrics.card_margin_h,
            metrics.card_margin_v,
        )
        self._root_layout.setSpacing(metrics.card_spacing)
        self.header_layout.setSpacing(metrics.card_spacing)
        self._header_actions.setSpacing(metrics.card_spacing)
        self.body_layout.setSpacing(metrics.card_spacing)
        self._icon_label.setFixedSize(metrics.icon_size, metrics.icon_size)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.setStyleSheet(
            f"""
            QFrame#industrial_card {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 6px;
            }}
            QWidget#industrial_card_body {{
                background-color: transparent;
            }}
            """
        )
        self.title_label.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; font-weight: bold;"
        )
        self.subtitle_label.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
        )
        if self._icon_ref is not None:
            self._icon_label.setPixmap(
                IconProvider.get_icon(self._icon_ref, color=tokens.border_focus).pixmap(
                    self._density.icon_size, self._density.icon_size
                )
            )
            self._icon_label.setVisible(True)
        else:
            self._icon_label.setVisible(False)
