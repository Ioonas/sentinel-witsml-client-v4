"""
ui/styles/tokens.py
Definición inmutable y fuertemente tipada de los tokens visuales para Industrial Slate.
"""
from dataclasses import dataclass
from enum import Enum


class ThemeMode(str, Enum):
    DARK = "dark"
    LIGHT = "light"


@dataclass(frozen=True)
class ThemeTokens:
    name: str
    is_dark: bool

    # Fondos y superficies
    bg_canvas: str
    bg_surface: str
    bg_elevated: str

    # Bordes
    border_subtle: str
    border_muted: str
    border_default: str
    border_focus: str

    # Tipografía
    text_primary: str
    text_secondary: str
    text_disabled: str

    # Acentos de interacción
    accent_primary: str
    accent_hover: str
    selection_bg: str
    selection_fg: str
    text_on_accent: str

    # Semántica de Estado / HMI
    semantic_success: str
    semantic_warning: str
    semantic_error: str
    semantic_info: str
    semantic_pending: str


DARK_INDUSTRIAL_SLATE = ThemeTokens(
    name="Industrial Slate Dark",
    is_dark=True,
    bg_canvas="#202B36",
    bg_surface="#293744",
    bg_elevated="#334454",
    border_subtle="#2D3B47",
    border_muted="#334454",
    border_default="#435361",
    border_focus="#70B5C8",
    text_primary="#EDF2F6",
    text_secondary="#B3C0CB",
    text_disabled="#5A6B7A",
    accent_primary="#397C91",
    accent_hover="#4894AB",
    selection_bg="#334454",
    selection_fg="#FFFFFF",
    text_on_accent="#FFFFFF",
    semantic_success="#216747",
    semantic_warning="#80520D",
    semantic_error="#A52F32",
    semantic_info="#245D78",
    semantic_pending="#63449A"
)

LIGHT_INDUSTRIAL_SLATE = ThemeTokens(
    name="Industrial Slate Light",
    is_dark=False,
    bg_canvas="#F1F3F2",
    bg_surface="#FFFFFF",
    bg_elevated="#DCE8EB",
    border_subtle="#E2E8F0",
    border_muted="#DCE8EB",
    border_default="#CBD5E1",
    border_focus="#397C91",
    text_primary="#202B36",
    text_secondary="#475569",
    text_disabled="#94A3B8",
    accent_primary="#397C91",
    accent_hover="#2E6577",
    selection_bg="#DCE8EB",
    selection_fg="#202B36",
    text_on_accent="#FFFFFF",
    semantic_success="#216747",
    semantic_warning="#80520D",
    semantic_error="#A52F32",
    semantic_info="#245D78",
    semantic_pending="#63449A"
)