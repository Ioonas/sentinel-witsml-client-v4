"""
Diálogos altos que caben en pantallas de 720 px con letra grande: el contenido va en un área con
desplazamiento y los errores y botones quedan siempre a la vista abajo.
"""
from typing import Tuple

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QFrame, QScrollArea, QVBoxLayout, QWidget

SCREEN_MARGIN = 48  # barra de título de la ventana y algo de aire


def scroll_body(dialog: QDialog) -> Tuple[QVBoxLayout, QVBoxLayout]:
    """
    Arma el diálogo con un cuerpo desplazable. Devuelve (cuerpo, pie): lo que va en el cuerpo se desplaza
    si no cabe; lo del pie (errores, botones) siempre se ve.
    """
    outer = QVBoxLayout(dialog)
    scroll = QScrollArea()
    scroll.setObjectName("FitScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    content = QWidget()
    body = QVBoxLayout(content)
    body.setContentsMargins(0, 0, 0, 0)
    scroll.setWidget(content)
    outer.addWidget(scroll, 1)
    dialog._fit_scroll, dialog._fit_content = scroll, content
    return body, outer


def fit_to_screen(dialog: QDialog) -> None:
    """Tamaño inicial: el que pide el contenido, sin pasar del alto disponible de la pantalla."""
    content = getattr(dialog, "_fit_content", None)
    if content is None:
        return
    screen = dialog.screen() or QGuiApplication.primaryScreen()
    available = screen.availableGeometry().height() - SCREEN_MARGIN if screen is not None else 10 ** 4
    outer = dialog.layout()
    m = outer.contentsMargins()
    footer = sum(outer.itemAt(i).sizeHint().height() + outer.spacing() for i in range(1, outer.count()))
    want = content.sizeHint()
    scrollbar = dialog._fit_scroll.verticalScrollBar().sizeHint().width()
    height = min(want.height() + footer + m.top() + m.bottom(), available)
    width = max(dialog.minimumWidth(), want.width() + m.left() + m.right() + scrollbar)
    dialog.resize(width, height)
