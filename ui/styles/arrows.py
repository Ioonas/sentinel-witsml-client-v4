"""Flecha de los combos: el chevron de los íconos, con el color del tema (Qt no conoce currentColor en las hojas)."""
from __future__ import annotations

import tempfile
from pathlib import Path

_ICON = Path(__file__).resolve().parents[2] / "assets" / "icons" / "chevron-down.svg"


def arrow_chevron(color: str) -> str:
    """Escribe el chevron con ese color en un archivo temporal y devuelve su ruta para la hoja de estilo."""
    svg = _ICON.read_text(encoding="utf-8").replace("currentColor", color)
    path = Path(tempfile.gettempdir()) / f"sentinel-chevron-{color.lstrip('#')}.svg"
    if not path.exists() or path.read_text(encoding="utf-8") != svg:
        path.write_text(svg, encoding="utf-8")
    return path.as_posix()
