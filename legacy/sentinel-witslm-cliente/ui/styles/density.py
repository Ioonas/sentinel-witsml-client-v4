"""
ui/styles/density.py
Capa de densidad visual de Industrial Slate.

La densidad no sustituye al tema: ajusta métricas de tipografía, espaciado y
alturas de control para que la interfaz quepa en pantallas industriales de baja
resolución (por ejemplo 1366x768) sin perder la estructura visual existente.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication


class DensityMode(str, Enum):
    COMFORTABLE = "comfortable"
    COMPACT = "compact"


@dataclass(frozen=True)
class DensityMetrics:
    """Métricas inmutables que consumen QSS y componentes visuales."""

    mode: DensityMode

    # Tipografía
    font_size: int
    font_size_small: int
    font_size_title: int

    # Controles de entrada
    control_height: int
    button_padding_v: int
    button_padding_h: int
    input_padding_v: int
    input_padding_h: int
    combo_min_height: int
    combo_dropdown_width: int
    combo_item_min_height: int

    # Tablas, pestañas y menús
    table_row_height: int
    table_item_padding: int
    header_padding_v: int
    header_padding_h: int
    tab_padding_v: int
    tab_padding_h: int
    menu_padding: int
    menu_item_padding_v: int
    menu_item_padding_h: int
    tooltip_padding_v: int
    tooltip_padding_h: int
    scrollbar_size: int
    scrollbar_min_handle: int

    # Layout general
    layout_margin: int
    layout_spacing: int

    # Tarjetas y componentes compartidos
    card_margin_h: int
    card_margin_v: int
    card_spacing: int
    badge_height: int
    badge_font_size: int
    badge_padding_v: int
    badge_padding_h: int
    help_button_width: int
    help_button_height: int
    status_banner_height: int
    server_canvas_height: int
    icon_size: int

    # Diálogos
    dialog_margin_h: int
    dialog_margin_v: int
    dialog_spacing: int
    table_min_height: int

    @property
    def is_compact(self) -> bool:
        return self.mode == DensityMode.COMPACT


COMFORTABLE_DENSITY = DensityMetrics(
    mode=DensityMode.COMFORTABLE,
    font_size=12,
    font_size_small=11,
    font_size_title=13,
    control_height=30,
    button_padding_v=5,
    button_padding_h=14,
    input_padding_v=5,
    input_padding_h=8,
    combo_min_height=22,
    combo_dropdown_width=24,
    combo_item_min_height=26,
    table_row_height=28,
    table_item_padding=4,
    header_padding_v=5,
    header_padding_h=6,
    tab_padding_v=6,
    tab_padding_h=16,
    menu_padding=4,
    menu_item_padding_v=6,
    menu_item_padding_h=12,
    tooltip_padding_v=5,
    tooltip_padding_h=9,
    scrollbar_size=10,
    scrollbar_min_handle=20,
    layout_margin=8,
    layout_spacing=8,
    card_margin_h=12,
    card_margin_v=10,
    card_spacing=8,
    badge_height=22,
    badge_font_size=10,
    badge_padding_v=1,
    badge_padding_h=6,
    help_button_width=28,
    help_button_height=26,
    status_banner_height=30,
    server_canvas_height=50,
    icon_size=16,
    dialog_margin_h=18,
    dialog_margin_v=16,
    dialog_spacing=12,
    table_min_height=190,
)


COMPACT_DENSITY = DensityMetrics(
    mode=DensityMode.COMPACT,
    font_size=11,
    font_size_small=10,
    font_size_title=12,
    control_height=24,
    button_padding_v=3,
    button_padding_h=10,
    input_padding_v=3,
    input_padding_h=6,
    combo_min_height=18,
    combo_dropdown_width=20,
    combo_item_min_height=22,
    table_row_height=22,
    table_item_padding=2,
    header_padding_v=3,
    header_padding_h=4,
    tab_padding_v=4,
    tab_padding_h=12,
    menu_padding=3,
    menu_item_padding_v=4,
    menu_item_padding_h=10,
    tooltip_padding_v=3,
    tooltip_padding_h=7,
    scrollbar_size=8,
    scrollbar_min_handle=16,
    layout_margin=6,
    layout_spacing=5,
    card_margin_h=8,
    card_margin_v=7,
    card_spacing=5,
    badge_height=18,
    badge_font_size=9,
    badge_padding_v=0,
    badge_padding_h=5,
    help_button_width=24,
    help_button_height=22,
    status_banner_height=24,
    server_canvas_height=42,
    icon_size=14,
    dialog_margin_h=12,
    dialog_margin_v=10,
    dialog_spacing=8,
    table_min_height=150,
)


class _DensityManagerCore(QObject):
    density_changed = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._metrics: DensityMetrics = COMFORTABLE_DENSITY

    @property
    def metrics(self) -> DensityMetrics:
        return self._metrics

    def set_metrics(self, metrics: DensityMetrics) -> None:
        if metrics == self._metrics:
            return
        self._metrics = metrics
        self.density_changed.emit(self._metrics)


class DensityManager:
    """Singleton ligero con detección automática y alternancia manual."""

    _core: Optional[_DensityManagerCore] = None

    def __new__(cls, *args, **kwargs):
        cls._ensure_core()
        return super().__new__(cls)

    @classmethod
    def _ensure_core(cls) -> _DensityManagerCore:
        if cls._core is None:
            cls._core = _DensityManagerCore()
        return cls._core

    @property
    def density_changed(self) -> Signal:
        return self._ensure_core().density_changed

    @property
    def metrics(self) -> DensityMetrics:
        return self._ensure_core().metrics

    @classmethod
    def get_metrics(cls) -> DensityMetrics:
        return cls._ensure_core().metrics

    @classmethod
    def set_metrics(cls, metrics: DensityMetrics) -> None:
        cls._ensure_core().set_metrics(metrics)

    @classmethod
    def set_compact(cls, compact: bool) -> None:
        cls.set_metrics(COMPACT_DENSITY if compact else COMFORTABLE_DENSITY)

    @classmethod
    def is_compact(cls) -> bool:
        return cls.get_metrics().is_compact

    @classmethod
    def metrics_for_screen(cls, screen=None) -> DensityMetrics:
        """Elige densidad según el área lógica disponible, no según DPI físico."""
        if screen is None:
            app = QApplication.instance()
            screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return COMFORTABLE_DENSITY
        available = screen.availableGeometry()
        if available.height() <= 800 or available.width() <= 1400:
            return COMPACT_DENSITY
        return COMFORTABLE_DENSITY

    @classmethod
    def apply_for_screen(cls, app: Optional[QApplication] = None, screen=None) -> DensityMetrics:
        if screen is None and app is not None:
            screen = app.primaryScreen()
        metrics = cls.metrics_for_screen(screen)
        cls.set_metrics(metrics)
        return metrics
