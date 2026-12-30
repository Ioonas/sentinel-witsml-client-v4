"""
features/witsml_transmission/presentation/views/server_card_widget.py
Tarjeta de métricas y visualización vectorial para un servidor WITSML.
"""
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame
)
from PySide6.QtCore import Qt, QTimer, QRectF
from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QLinearGradient

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class ServerVectorCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = ThemeManager()
        self._density_manager = DensityManager()
        self._density = self._density_manager.metrics
        self.setFixedHeight(self._density.server_canvas_height)
        self._is_active = False
        self._pulse_pos = 0.0

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(40)
        self._anim_timer.timeout.connect(self._step_animation)
        self._density_manager.density_changed.connect(self._apply_density)

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self.setFixedHeight(metrics.server_canvas_height)
        self.update()

    def set_active(self, active: bool):
        self._is_active = active
        if active and not self._anim_timer.isActive():
            self._anim_timer.start()
        elif not active and self._anim_timer.isActive():
            self._anim_timer.stop()
            self._pulse_pos = 0.0
            self.update()

    def _step_animation(self):
        self._pulse_pos = (self._pulse_pos + 0.04) % 1.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        tokens = self._theme.tokens

        rect = self.rect()
        painter.fillRect(rect, QBrush(QColor(tokens.bg_surface)))

        painter.setPen(QPen(QColor(tokens.border_subtle), 1))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)

        w = rect.width()
        h = rect.height()
        y_center = h / 2.0

        painter.setPen(QPen(QColor(tokens.border_default), 1.5, Qt.DashLine))
        painter.drawLine(20, y_center, w - 20, y_center)

        if self._is_active:
            particle_x = 20 + self._pulse_pos * (w - 40)
            glow_gradient = QLinearGradient(particle_x - 12, y_center, particle_x + 12, y_center)
            glow_gradient.setColorAt(0.0, QColor(0, 0, 0, 0))
            glow_gradient.setColorAt(0.5, QColor(tokens.border_focus))
            glow_gradient.setColorAt(1.0, QColor(0, 0, 0, 0))

            painter.setBrush(QBrush(glow_gradient))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QRectF(particle_x - 10, y_center - 6, 20, 12))

            painter.setBrush(QBrush(QColor(tokens.semantic_success)))
            painter.drawEllipse(QRectF(particle_x - 3, y_center - 3, 6, 6))

        painter.setBrush(QBrush(QColor(tokens.semantic_success if self._is_active else tokens.text_disabled)))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QRectF(12, y_center - 4, 8, 8))
        painter.drawEllipse(QRectF(w - 20, y_center - 4, 8, 8))


class ServerCardWidget(QFrame):
    def __init__(self, server_key: str, display_name: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.server_key = server_key
        self.display_name = display_name
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self.setFrameShape(QFrame.StyledPanel)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 10, 12, 10)
        self._layout.setSpacing(6)

        self._header_layout = QHBoxLayout()
        self.lbl_icon = QLabel()
        self._header_layout.addWidget(self.lbl_icon)

        self.lbl_title = QLabel(self.display_name)
        self.lbl_title.setStyleSheet("font-weight: bold; font-size: 13px;")
        self._header_layout.addWidget(self.lbl_title, 1)

        self.badge_status = QLabel("DETENIDO")
        self._header_layout.addWidget(self.badge_status)
        self._layout.addLayout(self._header_layout)

        self.canvas = ServerVectorCanvas(self)
        self._layout.addWidget(self.canvas)

        self._metrics_layout = QHBoxLayout()
        self.lbl_latency = QLabel("Latencia: -- ms")
        self.lbl_sent = QLabel("Envíos: 0")
        self.lbl_errors = QLabel("Errores: 0")

        self._metrics_layout.addWidget(self.lbl_latency)
        self._metrics_layout.addWidget(self.lbl_sent)
        self._metrics_layout.addWidget(self.lbl_errors)
        self._layout.addLayout(self._metrics_layout)

    def update_metrics(self, is_active: bool, latency_ms: float, total_sent: int, total_errors: int, last_msg: str = ""):
        self.canvas.set_active(is_active)
        self.lbl_latency.setText(f"Latencia: {latency_ms:.1f} ms" if latency_ms >= 0 else "Latencia: -- ms")
        self.lbl_sent.setText(f"Envíos: {total_sent}")
        self.lbl_errors.setText(f"Errores: {total_errors}")

        tokens = self._tokens
        if is_active:
            self.badge_status.setText("TRANSMITIENDO")
            self.badge_status.setStyleSheet(f"""
                background-color: {tokens.bg_elevated};
                color: {tokens.semantic_success};
                border: 1px solid {tokens.semantic_success};
                border-radius: 4px;
                padding: {self._density.badge_padding_v}px {self._density.badge_padding_h}px;
                font-size: {self._density.badge_font_size}px;
                font-weight: bold;
            """)
        else:
            self.badge_status.setText("DETENIDO")
            self.badge_status.setStyleSheet(f"""
                background-color: {tokens.bg_elevated};
                color: {tokens.text_disabled};
                border: 1px solid {tokens.border_subtle};
                border-radius: 4px;
                padding: {self._density.badge_padding_v}px {self._density.badge_padding_h}px;
                font-size: {self._density.badge_font_size}px;
                font-weight: bold;
            """)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(
            metrics.card_margin_h, metrics.card_margin_v,
            metrics.card_margin_h, metrics.card_margin_v,
        )
        self._layout.setSpacing(metrics.card_spacing)
        self._header_layout.setSpacing(metrics.card_spacing)
        self._metrics_layout.setSpacing(metrics.card_spacing)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.setStyleSheet(f"""
            ServerCardWidget {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 6px;
            }}
        """)
        self.lbl_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-weight: bold; "
            f"font-size: {self._density.font_size_title}px;"
        )
        metric_style = (
            f"color: {tokens.text_secondary}; "
            f"font-size: {self._density.font_size_small}px;"
        )
        self.lbl_latency.setStyleSheet(metric_style)
        self.lbl_sent.setStyleSheet(metric_style)
        self.lbl_errors.setStyleSheet(metric_style)

        self.lbl_icon.setPixmap(
            IconProvider.get_icon(AppIcon.SERVER_ACTIVE, color=tokens.border_focus).pixmap(
                self._density.icon_size + 2, self._density.icon_size + 2
            )
        )
        self.update_metrics(self.canvas._is_active, -1.0, 0, 0)