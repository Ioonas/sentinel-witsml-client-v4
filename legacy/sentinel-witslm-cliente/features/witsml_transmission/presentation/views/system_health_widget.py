"""
features/witsml_transmission/presentation/views/system_health_widget.py
Monitor de telemetría de CPU, memoria RAM y latencia del sistema bajo Industrial Slate.
"""
from typing import Optional
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar, QFrame
from PySide6.QtCore import Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class SystemHealthWidget(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 10, 12, 10)
        self._layout.setSpacing(12)

        self.card = QFrame()
        self._card_layout = QVBoxLayout(self.card)
        self._card_layout.setContentsMargins(12, 12, 12, 12)
        self._card_layout.setSpacing(10)

        self._row_cpu = QHBoxLayout()
        self.lbl_cpu_title = QLabel("Uso de CPU:")
        self.lbl_cpu_title.setFixedWidth(110)
        self._row_cpu.addWidget(self.lbl_cpu_title)

        self.pb_cpu = QProgressBar()
        self.pb_cpu.setRange(0, 100)
        self.pb_cpu.setValue(12)
        self._row_cpu.addWidget(self.pb_cpu, 1)
        self._card_layout.addLayout(self._row_cpu)

        self._row_mem = QHBoxLayout()
        self.lbl_mem_title = QLabel("Memoria RAM:")
        self.lbl_mem_title.setFixedWidth(110)
        self._row_mem.addWidget(self.lbl_mem_title)

        self.pb_mem = QProgressBar()
        self.pb_mem.setRange(0, 100)
        self.pb_mem.setValue(45)
        self._row_mem.addWidget(self.pb_mem, 1)
        self._card_layout.addLayout(self._row_mem)

        self.lbl_threads = QLabel("Hilos activos: 4  |  Conexiones de Red: 1  |  Estado SQLite: OK")
        self._card_layout.addWidget(self.lbl_threads)

        self._layout.addWidget(self.card)
        self._layout.addStretch()

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(
            metrics.card_margin_h, metrics.card_margin_v,
            metrics.card_margin_h, metrics.card_margin_v,
        )
        self._layout.setSpacing(metrics.card_spacing)
        self._card_layout.setContentsMargins(
            metrics.card_margin_h, metrics.card_margin_v,
            metrics.card_margin_h, metrics.card_margin_v,
        )
        self._card_layout.setSpacing(metrics.card_spacing)
        self._row_cpu.setSpacing(metrics.card_spacing)
        self._row_mem.setSpacing(metrics.card_spacing)
        title_width = 90 if metrics.is_compact else 110
        self.lbl_cpu_title.setFixedWidth(title_width)
        self.lbl_mem_title.setFixedWidth(title_width)
        progress_height = 16 if metrics.is_compact else 20
        self.pb_cpu.setFixedHeight(progress_height)
        self.pb_mem.setFixedHeight(progress_height)
        self._apply_theme(self._tokens)

    def update_health(self, cpu_pct: float, mem_pct: float, thread_cnt: int = 4):
        self.pb_cpu.setValue(int(cpu_pct))
        self.pb_mem.setValue(int(mem_pct))
        self.lbl_threads.setText(f"Hilos activos: {thread_cnt}  |  Conexiones de Red: 1  |  Estado SQLite: OK")

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.card.setStyleSheet(f"""
            QFrame {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 6px;
            }}
        """)
        self.lbl_cpu_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; "
            "font-weight: bold;"
        )
        self.lbl_mem_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; "
            "font-weight: bold;"
        )
        self.lbl_threads.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px;"
        )