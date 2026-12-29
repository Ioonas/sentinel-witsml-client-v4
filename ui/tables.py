"""
Llenado rápido de tablas.

Con columnas en «ajustar al contenido» (ResizeToContents), Qt vuelve a medir la columna entera cada
vez que cambia una celda: llenar o actualizar N filas cuesta N² mediciones (con 80 canales, más de un
segundo por cambio). `bulk_update` pasa esas columnas a tamaño fijo mientras se llena y las ajusta una
sola vez al final, sin redibujar a medias.
"""
from contextlib import contextmanager
from typing import Iterator, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidgetItem

_FIT = QHeaderView.ResizeMode.ResizeToContents


@contextmanager
def bulk_update(table: QAbstractItemView) -> Iterator[None]:
    header = table.horizontalHeader()
    fit = [i for i in range(header.count()) if header.sectionResizeMode(i) == _FIT]
    nested = table.property("bulk_depth") or 0
    table.setProperty("bulk_depth", nested + 1)
    if nested == 0:
        table.setUpdatesEnabled(False)
        for i in fit:
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
    try:
        yield
    finally:
        table.setProperty("bulk_depth", nested)
        if nested == 0:
            for i in fit:
                header.setSectionResizeMode(i, _FIT)  # una sola medición por columna
            table.setUpdatesEnabled(True)


def in_bulk(attr: str):
    """Decorador de métodos que llenan o actualizan `self.<attr>` celda por celda.

    Como Qt con los slots, descarta los argumentos de una señal que el método no recibe
    (p. ej. `toggled(bool)` conectado a un método sin parámetros).
    """
    import inspect
    from functools import wraps

    def wrap(method):
        params = list(inspect.signature(method).parameters.values())[1:]
        varargs = any(p.kind == p.VAR_POSITIONAL for p in params)
        limit = sum(p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in params)

        @wraps(method)
        def run(self, *args, **kwargs):
            with bulk_update(getattr(self, attr)):
                return method(self, *(args if varargs else args[:limit]), **kwargs)
        return run
    return wrap


_MONO_FAMILIES = ["JetBrains Mono", "Cascadia Mono", "Consolas"]


_figure_font: Optional[QFont] = None


def _figure() -> QFont:
    """Una sola fuente para todas las cifras: crear una por celda alarga la carga de tablas grandes."""
    global _figure_font
    if _figure_font is None:
        _figure_font = QFont()
        _figure_font.setStyleHint(QFont.StyleHint.Monospace)
        _figure_font.setFamilies(_MONO_FAMILIES)
    return _figure_font


def numeric_item(text: str = "") -> QTableWidgetItem:
    """Celda con una cifra: alineada a la derecha y con ancho fijo, para que no baile al actualizarse."""
    item = QTableWidgetItem(text)
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    item.setFont(_figure())
    return item


def align_headers(table, right=frozenset()) -> None:
    """Encabezados alineados como sus celdas: cifras (columnas en `right`) a la derecha, texto a la izquierda."""
    for c in range(table.columnCount()):
        item = table.horizontalHeaderItem(c)
        if item is None:
            continue
        side = Qt.AlignmentFlag.AlignRight if c in right else Qt.AlignmentFlag.AlignLeft
        item.setTextAlignment(side | Qt.AlignmentFlag.AlignVCenter)
