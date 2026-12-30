"""
features/witsml_transmission/presentation/views/witsml_control_bar_widget.py
Barra de control y estado de emisión SOAP WITSML con HmiStatusBadge e Industrial Slate.
"""
from typing import Optional
from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QLabel
from PySide6.QtCore import Signal, Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.widgets.hmi_status_badge import HmiStatusBadge, BadgeSeverity


class WitsmlControlBarWidget(QWidget):
    toggle_transmission_requested = Signal()
    open_console_requested = Signal()

    console_requested = open_console_requested
    start_requested = Signal()
    stop_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self._is_transmitting = False

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 6, 0, 4)
        self._layout.setSpacing(12)

        self.btn_toggle = QPushButton(" INICIAR TRANSMISIÓN")
        self.btn_toggle.clicked.connect(self._on_toggle_clicked)
        self._layout.addWidget(self.btn_toggle)

        self.badge_status = HmiStatusBadge(
            text="DETENIDO",
            severity=BadgeSeverity.ERROR,
            icon_ref=AppIcon.TRANSMIT_STOP
        )
        self._layout.addWidget(self.badge_status)

        self.lbl_stats = QLabel("Lotes: 0  |  Cadencia: 0.0 pkt/s  |  Latencia Prom: -- ms")
        self._layout.addWidget(self.lbl_stats)
        self._layout.addStretch()

        self.btn_console = QPushButton(" Consola de Eventos")
        self.btn_console.clicked.connect(self.open_console_requested.emit)
        self._layout.addWidget(self.btn_console)

    def _on_toggle_clicked(self):
        self.toggle_transmission_requested.emit()
        if self._is_transmitting:
            self.stop_requested.emit()
        else:
            self.start_requested.emit()

    def set_transmitting(self, active: bool, active_servers_count: int = 0):
        self._is_transmitting = active
        tokens = self._tokens

        if active:
            label_text = " DETENER TRANSMISIÓN"
            self.btn_toggle.setText(label_text)
            self.btn_toggle.setIcon(
                IconProvider.get_icon(AppIcon.TRANSMIT_STOP, color=tokens.text_on_accent)
            )
            self.btn_toggle.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.semantic_error};
                    color: {tokens.text_on_accent};
                    font-weight: bold;
                    padding: {self._density.button_padding_v + 1}px {self._density.button_padding_h + 4}px;
                    border-radius: 4px;
                }}
                QPushButton:hover {{
                    background-color: {tokens.semantic_error};
                    border: 1px solid {tokens.border_focus};
                }}
            """)
            badge_text = f"TRANSMITIENDO ({active_servers_count})" if active_servers_count > 0 else "TRANSMITIENDO"
            self.badge_status.set_status(badge_text, BadgeSeverity.SUCCESS, AppIcon.LIVE_TELEMETRY)
        else:
            self.btn_toggle.setText(" INICIAR TRANSMISIÓN")
            self.btn_toggle.setIcon(
                IconProvider.get_icon(AppIcon.TRANSMIT_START, color=tokens.text_on_accent)
            )
            self.btn_toggle.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.accent_primary};
                    color: {tokens.text_on_accent};
                    font-weight: bold;
                    padding: {self._density.button_padding_v + 1}px {self._density.button_padding_h + 4}px;
                    border-radius: 4px;
                }}
                QPushButton:hover {{
                    background-color: {tokens.accent_hover};
                }}
            """)
            self.badge_status.set_status("DETENIDO", BadgeSeverity.ERROR, AppIcon.TRANSMIT_STOP)

    def set_transmission_active(self, is_active: bool, active_count: int = 0):
        self.set_transmitting(is_active, active_count)

    def set_transmitting_state(self, is_active: bool, active_count: int = 0):
        """Alias de compatibilidad usado por WitsmlPanel."""
        self.set_transmitting(is_active, active_count)

    def set_status_text(self, text: str):
        """Actualiza el texto del badge de estado sin alterar el botón."""
        if self._is_transmitting:
            self.badge_status.set_status(text, BadgeSeverity.SUCCESS, AppIcon.LIVE_TELEMETRY)
        else:
            self.badge_status.set_status(text, BadgeSeverity.ERROR, AppIcon.TRANSMIT_STOP)

    def update_metrics(self, batches: int, cadence: float, avg_latency: float):
        lat_text = f"{avg_latency:.1f} ms" if avg_latency >= 0 else "-- ms"
        self.lbl_stats.setText(f"Lotes: {batches:,}  |  Cadencia: {cadence:.1f} pkt/s  |  Latencia Prom: {lat_text}")

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 3, 0, 2)
        self._layout.setSpacing(metrics.layout_spacing)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.lbl_stats.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px; "
            "font-weight: bold;"
        )
        self.btn_console.setIcon(IconProvider.get_icon(AppIcon.EVENT_CONSOLE, color=tokens.text_primary))
        self.set_transmitting(self._is_transmitting)