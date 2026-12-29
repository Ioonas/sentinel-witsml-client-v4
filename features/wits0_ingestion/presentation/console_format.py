"""Colores de la consola WITS0. Funciones puras, sin Qt.

Tema oscuro: paleta «SCADA Dark» (fondo #0B0F14). Tema claro: mismos roles con tintas oscuras,
porque la consola usa el fondo del tema. Advertencias y errores llevan una marca al inicio, no
el fondo de la línea completa.
"""
import re
from typing import List, Tuple

WARNING_MARK = "▌ "  # borde izquierdo aproximado: un bloque de 1 carácter en el color del rol

COLORS = {
    "dark": {
        "data": "#D6DEE8", "delimiter": "#58A6FF", "channel": "#79C0FF", "metadata": "#6E7D91",
        "ok": "#2ECC71", "warning": "#F59E0B", "error": "#F85149",
    },
    "light": {
        "data": "#1F2A37", "delimiter": "#1D4ED8", "channel": "#0E7490", "metadata": "#4B5B6B",
        "ok": "#15803D", "warning": "#8A5300", "error": "#B42318",
    },
}

# Tipo de línea → rol y si lleva marca. "data" es el flujo recibido; el resto son mensajes del sistema.
_KIND_ROLE = {"system": "metadata", "ok": "ok", "warning": "warning", "error": "error"}
_MARKED = {"warning", "error"}
_CHANNEL = re.compile(r"^(\d{4})")
_DELIM = re.compile(r"(&&|!!)")


def segments(kind: str, line: str) -> List[Tuple[str, str]]:
    """Trozos (texto, rol) de una línea de la consola."""
    if kind == "data":
        return _data_segments(line)
    if kind not in _KIND_ROLE:
        raise ValueError(f"tipo de línea desconocido: {kind}")
    role = _KIND_ROLE[kind]
    text = WARNING_MARK + line if kind in _MARKED else line
    return [(text, role)]


def _data_segments(line: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for piece in _DELIM.split(line):
        if piece == "":
            continue
        if piece in ("&&", "!!"):
            out.append((piece, "delimiter"))
            continue
        m = _CHANNEL.match(piece)
        if m:
            out.append((m.group(1), "channel"))
            if piece[4:]:
                out.append((piece[4:], "data"))
        else:
            out.append((piece, "data"))
    return out or [("", "data")]


# Estado del transporte → (tipo de línea, rótulo). Se escribe en la consola al cambiar de estado.
_STATUS_LINE = {
    "connecting": ("system", "conectando a"),
    "connected": ("ok", "conectado:"),
    "listening": ("system", "escuchando en"),
    "reconnecting": ("warning", "reintentando:"),
    "error": ("error", "error:"),
    "stopped": ("system", "detenida"),
}


def status_notice(state: str, detail: str):
    """(tipo, texto) del mensaje del sistema para un cambio de estado, o None si no se muestra."""
    if state not in _STATUS_LINE:
        return None
    kind, label = _STATUS_LINE[state]
    return kind, f"{label} {detail}".rstrip() if detail else label
