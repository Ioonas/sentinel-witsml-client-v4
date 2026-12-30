"""
features/channel_mapping/presentation/views/mapping_status_banner_widget.py
Franja fija de estado e indicadores maestros HMI adaptada con HmiStatusBadge.
Alineada con Industrial Slate: actualiza en tiempo real conteos y roles activos.
"""
from typing import List, Tuple, Optional, Any
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel
from PySide6.QtCore import Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.widgets.hmi_status_badge import HmiStatusBadge, BadgeSeverity


class MappingStatusBannerWidget(QFrame):
    """Cintillo horizontal de 30 px con métricas de pestaña e indicadores maestros."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self.setFixedHeight(self._density.status_banner_height)

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 2, 10, 2)
        self._layout.setSpacing(10)

        self.lbl_metrics = QLabel("Canales: 0  |  Ruteados: 0  |  En Vivo: 0")
        self._layout.addWidget(self.lbl_metrics)
        self._layout.addStretch()

        self.badge_depth = HmiStatusBadge(
            text="Profundidad: Sin asignar",
            severity=BadgeSeverity.ERROR,
            icon_ref=AppIcon.INDEX_DEPTH
        )
        self.badge_time = HmiStatusBadge(
            text="Tiempo: Sin asignar",
            severity=BadgeSeverity.ERROR,
            icon_ref=AppIcon.INDEX_TIME
        )

        self._layout.addWidget(self.badge_depth)
        self._layout.addWidget(self.badge_time)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self.setFixedHeight(metrics.status_banner_height)
        self._layout.setContentsMargins(8, 1, 8, 1)
        self._layout.setSpacing(metrics.layout_spacing)
        self._apply_theme(self._tokens)

    def update_metrics(self, total: int = 0, routed: int = 0, live: int = 0):
        self.lbl_metrics.setText(f"Canales: {total}  |  Ruteados: {routed}  |  En Vivo: {live}")

    def update_depth_badge(self, depth_channels: List[Any]):
        if not depth_channels:
            self.badge_depth.set_status("Profundidad: Sin asignar", BadgeSeverity.ERROR, AppIcon.INDEX_DEPTH)
            return

        first = depth_channels[0]
        if isinstance(first, (list, tuple)) and len(first) >= 2:
            code, mnem = first[0], first[1]
        elif isinstance(first, dict):
            code, mnem = first.get("code", ""), first.get("mnemonic", "")
        else:
            code, mnem = str(first), ""

        extra = f" (+{len(depth_channels) - 1})" if len(depth_channels) > 1 else ""
        label = f"Profundidad: {code} [{mnem}]{extra}" if mnem else f"Profundidad: {code}{extra}"
        self.badge_depth.set_status(label, BadgeSeverity.SUCCESS, AppIcon.INDEX_DEPTH)

    def update_time_badge(self, time_channel: Optional[Any]):
        if not time_channel:
            self.badge_time.set_status("Tiempo: Sin asignar", BadgeSeverity.ERROR, AppIcon.INDEX_TIME)
            return

        if isinstance(time_channel, (list, tuple)) and len(time_channel) >= 2:
            code, mnem = time_channel[0], time_channel[1]
        elif isinstance(time_channel, dict):
            code, mnem = time_channel.get("code", ""), time_channel.get("mnemonic", "")
        else:
            code, mnem = str(time_channel), ""

        label = f"Tiempo: {code} [{mnem}]" if mnem else f"Tiempo: {code}"
        self.badge_time.set_status(label, BadgeSeverity.INFO, AppIcon.INDEX_TIME)

    # Aliases de compatibilidad polimórfica
    set_depth_indices = update_depth_badge
    set_depth_channel = update_depth_badge
    set_time_index = update_time_badge
    set_time_channel = update_time_badge

    def clear(self):
        self.lbl_metrics.setText("Canales: 0  |  Ruteados: 0  |  En Vivo: 0")
        self.update_depth_badge([])
        self.update_time_badge(None)

    clear_badges = clear

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.setStyleSheet(f"""
            QFrame {{
                background-color: {tokens.bg_surface};
                border-top: 1px solid {tokens.border_subtle};
                border-bottom: 1px solid {tokens.border_subtle};
            }}
        """)
        self.lbl_metrics.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px; "
            f"font-weight: bold; background-color: transparent;"
        )