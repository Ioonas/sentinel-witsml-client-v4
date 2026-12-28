"""Comandos de la app: el mismo texto y atajo aparecen en la barra de menús y en la paleta Ctrl+K."""
from dataclasses import dataclass
from typing import Callable

# Orden fijo de los menús; cualquier grupo nuevo va al final.
GROUP_ORDER = ["Archivo", "Conexión", "Vista", "Herramientas", "Ayuda"]


@dataclass(frozen=True)
class Command:
    title: str
    group: str
    shortcut: str = ""
    run: Callable[[], None] = lambda: None


def ordered_groups(commands) -> list:
    seen = []
    for name in GROUP_ORDER + [c.group for c in commands]:
        if name not in seen and any(c.group == name for c in commands):
            seen.append(name)
    return seen
