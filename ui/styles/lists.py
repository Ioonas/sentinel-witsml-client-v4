"""Estilo común de las listas de fuentes: separación entre elementos para que una fuente no se pegue a la siguiente."""
from PySide6.QtWidgets import QListWidget


def style_source_list(lst: QListWidget) -> None:
    lst.setObjectName("SourceList")  # la hoja de estilo le da relleno a cada elemento
    lst.setSpacing(4)
