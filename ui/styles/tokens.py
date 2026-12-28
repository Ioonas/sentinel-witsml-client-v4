"""Tokens Industrial Slate (valores de referencia de la guía de estilo v1)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    bg_canvas: str
    bg_surface: str
    bg_elevated: str
    border_default: str
    text_primary: str
    text_secondary: str
    text_disabled: str
    accent_primary: str
    focus: str
    # Estados semánticos. Rellenos con texto blanco >= 4.5:1; danger_text >= 4.5:1
    # sobre canvas, superficie y elevado (verificado el 14-dic-2026).
    success: str = "#2E7D57"
    warning: str = "#9A6B1F"
    danger: str = "#A8413B"
    danger_text: str = "#F09A93"
    warning_text: str = "#E6C07B"
    success_text: str = "#7FCFA0"
    on_accent: str = "#FFFFFF"
    # Series de las gráficas del visor (las cuatro primeras van con focus y los estados).
    series_violet: str = "#C3A6E0"
    series_cyan: str = "#7FD3D6"


FONT_UI = '"Roboto Flex", "Segoe UI", sans-serif'
FONT_MONO = '"JetBrains Mono", "Cascadia Mono", Consolas, monospace'


DARK = Palette(
    bg_canvas="#202B36",
    bg_surface="#293744",
    bg_elevated="#334454",
    border_default="#435361",
    text_primary="#EDF2F6",
    text_secondary="#B3C0CB",
    text_disabled="#93A0AC",
    accent_primary="#397C91",
    focus="#70B5C8",
)

LIGHT = Palette(
    bg_canvas="#F1F3F2",
    bg_surface="#FFFFFF",
    bg_elevated="#DCE8EB",
    border_default="#CBD5E1",
    text_primary="#202B36",
    text_secondary="#475569",
    text_disabled="#94A3B8",
    accent_primary="#397C91",
    focus="#397C91",
    success="#2E7D57",
    warning="#9A6B1F",
    danger="#A8413B",
    danger_text="#A8413B",
    warning_text="#7A5414",
    success_text="#246347",
    series_violet="#6B4B9A",
    series_cyan="#1F6F75",
)


def palette_named(name: str) -> Palette:
    return LIGHT if name == "light" else DARK
