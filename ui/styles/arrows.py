"""Flecha de los combos: el chevron de los íconos, con el color del tema (Qt no conoce currentColor en las hojas)."""
from __future__ import annotations

import tempfile
from pathlib import Path

_ICONS = Path(__file__).resolve().parents[2] / "assets" / "icons"
_ICON = _ICONS / "chevron-down.svg"


def arrow_chevron(color: str) -> str:
    """Escribe el chevron con ese color en un archivo temporal y devuelve su ruta para la hoja de estilo."""
    return _write_icon(_ICON, "chevron", color)


def check_mark(color: str) -> str:
    """La marca de «marcado» de las casillas, con el color del tema: un estado sin color también se ve."""
    return _write_icon(_ICONS / "check.svg", "check", color)


def dot_mark(color: str) -> str:
    """El punto de la opción marcada: el estado no depende solo del relleno."""
    return _write_icon(_ICONS / "dot.svg", "dot", color)


def _write_icon(source: Path, name: str, color: str) -> str:
    svg = source.read_text(encoding="utf-8").replace("currentColor", color)
    path = Path(tempfile.gettempdir()) / f"sentinel-{name}-{color.lstrip('#')}.svg"
    if not path.exists() or path.read_text(encoding="utf-8") != svg:
        path.write_text(svg, encoding="utf-8")
    return path.as_posix()
