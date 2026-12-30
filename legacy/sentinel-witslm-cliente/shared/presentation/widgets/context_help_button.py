"""
shared/presentation/widgets/context_help_button.py
Botón compacto y accesible para abrir la ayuda contextual de una vista.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QWidget

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class ContextHelpButton(QPushButton):
    """Acción de ayuda reutilizable, sin texto visible y con nombre accesible."""

    def __init__(
        self,
        tooltip: str = "Mostrar ayuda de esta vista",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self._theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self.setFixedSize(self._density.help_button_width, self._density.help_button_height)
        self.setToolTip(tooltip)
        self.setAccessibleName("Ayuda contextual")
        self.setAccessibleDescription(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self._apply_theme(self._tokens)
        self._theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self._apply_density)

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self.setFixedSize(metrics.help_button_width, metrics.help_button_height)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.setIcon(IconProvider.get_icon(AppIcon.HELP, color=tokens.text_secondary))
        self.setIconSize(QSize(self._density.icon_size, self._density.icon_size))
