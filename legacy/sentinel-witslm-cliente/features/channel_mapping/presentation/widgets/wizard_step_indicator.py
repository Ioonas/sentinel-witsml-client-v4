"""
features/channel_mapping/presentation/widgets/wizard_step_indicator.py
Indicador visual horizontal de progreso por etapas para asistentes industriales.
Alineado estrictamente con el sistema de diseño Industrial Slate y sin emojis.
"""
from typing import List, Optional
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QFrame
from PySide6.QtCore import Qt

from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider


class WizardStepIndicator(QWidget):
    """Componente horizontal de navegación en 3 fases para asistentes."""

    def __init__(self, steps: List[str], current_step: int = 0, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._steps = steps
        self._current_step = current_step
        self._theme = ThemeManager()
        self._step_widgets: List[QFrame] = []
        self._step_labels: List[QLabel] = []
        self._icon_labels: List[QLabel] = []

        self._setup_ui()
        self._apply_theme(self._theme.tokens)
        self._theme.theme_changed.connect(self._apply_theme)

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(8, 4, 8, 4)
        main_layout.setSpacing(6)

        for idx, title in enumerate(self._steps):
            step_frame = QFrame(self)
            frame_layout = QHBoxLayout(step_frame)
            frame_layout.setContentsMargins(10, 6, 10, 6)
            frame_layout.setSpacing(8)

            lbl_icon = QLabel(step_frame)
            lbl_icon.setAlignment(Qt.AlignCenter)
            lbl_icon.setFixedSize(16, 16)

            lbl_text = QLabel(f"{idx + 1}. {title}", step_frame)
            lbl_text.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)

            frame_layout.addWidget(lbl_icon)
            frame_layout.addWidget(lbl_text)

            main_layout.addWidget(step_frame)
            self._step_widgets.append(step_frame)
            self._icon_labels.append(lbl_icon)
            self._step_labels.append(lbl_text)

            # Divisor visual entre pasos (excepto el último)
            if idx < len(self._steps) - 1:
                divider = QFrame(self)
                divider.setFrameShape(QFrame.HLine)
                divider.setFixedHeight(2)
                main_layout.addWidget(divider)

    def set_current_step(self, step_index: int):
        """Actualiza el paso activo del asistente y refresca los estilos."""
        if 0 <= step_index < len(self._steps):
            self._current_step = step_index
            self._apply_theme(self._theme.tokens)

    def _apply_theme(self, tokens: ThemeTokens):
        for idx, (frame, lbl_txt, lbl_ico) in enumerate(
            zip(self._step_widgets, self._step_labels, self._icon_labels)
        ):
            if idx < self._current_step:
                # Paso completado
                frame.setStyleSheet(f"""
                    QFrame {{
                        background-color: {tokens.bg_surface};
                        border: 1px solid {tokens.semantic_success};
                        border-radius: 6px;
                    }}
                """)
                lbl_txt.setStyleSheet(f"color: {tokens.text_primary}; font-weight: 600; font-size: 11px;")
                lbl_ico.setPixmap(
                    IconProvider.get_icon(AppIcon.STATUS_OK, color=tokens.semantic_success).pixmap(14, 14)
                )
            elif idx == self._current_step:
                # Paso activo
                frame.setStyleSheet(f"""
                    QFrame {{
                        background-color: {tokens.bg_elevated};
                        border: 1px solid {tokens.accent_primary};
                        border-radius: 6px;
                    }}
                """)
                lbl_txt.setStyleSheet(f"color: {tokens.text_primary}; font-weight: bold; font-size: 11px;")
                lbl_ico.setPixmap(
                    IconProvider.get_icon(AppIcon.SETTINGS, color=tokens.accent_primary).pixmap(14, 14)
                )
            else:
                # Paso pendiente
                frame.setStyleSheet(f"""
                    QFrame {{
                        background-color: {tokens.bg_canvas};
                        border: 1px solid {tokens.border_subtle};
                        border-radius: 6px;
                    }}
                """)
                lbl_txt.setStyleSheet(f"color: {tokens.text_disabled}; font-weight: normal; font-size: 11px;")
                lbl_ico.setPixmap(
                    IconProvider.get_icon(AppIcon.STATE_PENDING, color=tokens.text_disabled).pixmap(14, 14)
                )