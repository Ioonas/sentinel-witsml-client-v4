"""
shared/presentation/widgets/hmi_status_badge.py
Componente visual compartido para indicadores de estado HMI sincronizado con Industrial Slate.
"""
from typing import Optional
from enum import Enum
from PySide6.QtWidgets import QLabel, QWidget
from PySide6.QtCore import Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class BadgeSeverity(str, Enum):
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
    INFO = "info"
    PENDING = "pending"


class HmiStatusBadge(QLabel):
    def __init__(
        self,
        text: str = "",
        severity: BadgeSeverity = BadgeSeverity.INFO,
        icon_ref: Optional[AppIcon] = None,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self._severity = severity
        self._icon_ref = icon_ref
        self._text_val = text
        self._theme = ThemeManager()
        self._density_manager = DensityManager()
        self._density: DensityMetrics = self._density_manager.metrics

        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(self._density.badge_height)
        self._apply_style(self._theme.tokens)
        self._theme.theme_changed.connect(self._apply_style)
        self._density_manager.density_changed.connect(self._apply_density)

    def set_status(
        self,
        text: str,
        severity: BadgeSeverity,
        icon_ref: Optional[AppIcon] = None
    ) -> None:
        self._text_val = text
        self._severity = severity
        if icon_ref is not None:
            self._icon_ref = icon_ref
        self._apply_style(self._theme.tokens)

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self.setFixedHeight(metrics.badge_height)
        self._apply_style(self._theme.tokens)

    def _apply_style(self, tokens: ThemeTokens) -> None:
        color_map = {
            BadgeSeverity.SUCCESS: tokens.semantic_success,
            BadgeSeverity.WARNING: tokens.semantic_warning,
            BadgeSeverity.ERROR: tokens.semantic_error,
            BadgeSeverity.INFO: tokens.semantic_info,
            BadgeSeverity.PENDING: tokens.semantic_pending,
        }
        color_hex = color_map.get(self._severity, tokens.text_secondary)
        self.setText(f" {self._text_val} ")
        self.setStyleSheet(f"""
            QLabel {{
                background-color: {tokens.bg_elevated};
                color: {color_hex};
                border: 1px solid {color_hex};
                border-radius: 4px;
                padding: {self._density.badge_padding_v}px {self._density.badge_padding_h}px;
                font-size: {self._density.badge_font_size}px;
                font-weight: bold;
            }}
        """)