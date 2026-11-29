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
)
