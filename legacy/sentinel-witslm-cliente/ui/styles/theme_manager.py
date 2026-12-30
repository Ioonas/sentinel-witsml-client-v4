"""
ui/styles/theme_manager.py
Administrador centralizado y reactivo de temas visuales para Sentinel-WITSML.
Soporta invocación directa de clase (ThemeManager.setup_theme) e instanciación Singleton.
"""
from typing import Optional
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from ui.styles.tokens import (
    ThemeTokens, ThemeMode,
    DARK_INDUSTRIAL_SLATE, LIGHT_INDUSTRIAL_SLATE
)
from ui.styles.density import DensityManager
from ui.styles.qss_builder import QSSBuilder
from ui.styles.icon_provider import IconProvider


class _ThemeManagerCore(QObject):
    theme_changed = Signal(ThemeTokens)

    def __init__(self):
        super().__init__()
        self._tokens: ThemeTokens = DARK_INDUSTRIAL_SLATE

    @property
    def tokens(self) -> ThemeTokens:
        return self._tokens

    def set_tokens(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.theme_changed.emit(self._tokens)


class ThemeManager:
    _core: Optional[_ThemeManagerCore] = None

    def __new__(cls, *args, **kwargs):
        cls._ensure_core()
        return super().__new__(cls)

    @classmethod
    def _ensure_core(cls) -> _ThemeManagerCore:
        if cls._core is None:
            cls._core = _ThemeManagerCore()
        return cls._core

    @property
    def theme_changed(self) -> Signal:
        return self._ensure_core().theme_changed

    @property
    def tokens(self) -> ThemeTokens:
        return self._ensure_core().tokens

    @classmethod
    def get_tokens(cls) -> ThemeTokens:
        return cls._ensure_core().tokens

    @classmethod
    def setup_theme(cls, app: Optional[QApplication] = None, mode: ThemeMode = ThemeMode.DARK) -> None:
        cls.apply_theme(app, mode)

    @classmethod
    def apply_theme(cls, app: Optional[QApplication] = None, mode: ThemeMode = ThemeMode.DARK) -> None:
        core = cls._ensure_core()
        target_tokens = LIGHT_INDUSTRIAL_SLATE if mode == ThemeMode.LIGHT else DARK_INDUSTRIAL_SLATE
        IconProvider.clear_cache()
        qss = QSSBuilder.build_stylesheet(
            target_tokens,
            density=DensityManager.get_metrics(),
        )
        target_app = app or QApplication.instance()
        if target_app:
            target_app.setStyle("Fusion")
            target_app.setStyleSheet(qss)
        core.set_tokens(target_tokens)

    @classmethod
    def toggle_theme(cls, app: Optional[QApplication] = None) -> None:
        """Alterna entre Industrial Slate claro y oscuro conservando la reactividad."""
        current = cls.get_tokens()
        target_mode = ThemeMode.LIGHT if current.is_dark else ThemeMode.DARK
        cls.apply_theme(app, target_mode)

    @classmethod
    def refresh_stylesheet(cls, app: Optional[QApplication] = None) -> None:
        """Reaplica la hoja actual tras un cambio de densidad sin alterar el tema."""
        current = cls.get_tokens()
        target_mode = ThemeMode.LIGHT if not current.is_dark else ThemeMode.DARK
        cls.apply_theme(app, target_mode)

    @classmethod
    def get_progress_dialog_style(cls) -> str:
        tokens = cls.get_tokens()
        return f"""
            QProgressDialog {{
                background-color: {tokens.bg_surface};
                color: {tokens.text_primary};
            }}
            QProgressBar {{
                background-color: {tokens.bg_canvas};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                text-align: center;
            }}
            QProgressBar::chunk {{
                background-color: {tokens.accent_primary};
                border-radius: 3px;
            }}
        """