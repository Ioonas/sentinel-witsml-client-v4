"""
shared/presentation/widgets/segmented_filter.py
Control horizontal segmentado (Pill Filter) compartido para tablas y filtros.
Alineado estrictamente con el sistema de diseño Industrial Slate y geometría de píldora.
"""
from typing import List, Tuple, Optional
from PySide6.QtWidgets import QFrame, QHBoxLayout, QRadioButton, QButtonGroup, QWidget
from PySide6.QtCore import Signal, Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class SegmentedPillFilter(QFrame):
    """Filtro segmentado en forma de cápsula continua sin saltos rectangulares en selección."""

    filter_changed = Signal(int, str)

    def __init__(self, options: List[Tuple[str, str]], default_index: int = 0, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._options = options
        self._theme = ThemeManager()
        self._density_manager = DensityManager()
        self._density: DensityMetrics = self._density_manager.metrics
        self._buttons: List[QRadioButton] = []

        self._setup_ui(default_index)
        self._apply_theme(self._theme.tokens)
        self._theme.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self, default_index: int):
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(2, 2, 2, 2)
        self._layout.setSpacing(2)

        self._btn_group = QButtonGroup(self)
        self._btn_group.idClicked.connect(self._on_button_clicked)

        for idx, (label_text, _) in enumerate(self._options):
            rb = QRadioButton(label_text)
            rb.setCursor(Qt.PointingHandCursor)
            self._btn_group.addButton(rb, idx)
            self._layout.addWidget(rb)
            self._buttons.append(rb)

        if 0 <= default_index < len(self._buttons):
            self._buttons[default_index].setChecked(True)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._apply_theme(self._theme.tokens)

    def _on_button_clicked(self, idx: int):
        if 0 <= idx < len(self._options):
            _, key = self._options[idx]
            self.filter_changed.emit(idx, key)

    def update_label(self, idx: int, new_label: str):
        if 0 <= idx < len(self._buttons):
            self._buttons[idx].setText(new_label)

    def _apply_theme(self, tokens: ThemeTokens):
        """Aplica la curvatura de píldora garantizando border-radius tanto en reposo como en selección."""
        pill_radius = max(8, self._density.control_height // 2 - 2)
        frame_radius = pill_radius + 3
        self.setStyleSheet(f"""
            QFrame {{
                background-color: {tokens.bg_canvas};
                border: 1px solid {tokens.border_default};
                border-radius: {frame_radius}px;
            }}
            QRadioButton {{
                background-color: transparent;
                color: {tokens.text_secondary};
                font-size: {self._density.font_size_small}px;
                font-weight: 600;
                padding: {self._density.button_padding_v}px {self._density.button_padding_h}px;
                border: none;
                border-radius: {pill_radius}px;
            }}
            QRadioButton::indicator {{
                width: 0px;
                height: 0px;
            }}
            QRadioButton:hover {{
                color: {tokens.text_primary};
                background-color: {tokens.bg_elevated};
                border: none;
                border-radius: {pill_radius}px;
            }}
            QRadioButton:checked {{
                color: {tokens.text_on_accent};
                background-color: {tokens.accent_primary};
                border: none;
                border-radius: {pill_radius}px;
            }}
            QRadioButton:checked:hover {{
                color: {tokens.text_on_accent};
                background-color: {tokens.accent_hover};
                border: none;
                border-radius: {pill_radius}px;
            }}
        """)