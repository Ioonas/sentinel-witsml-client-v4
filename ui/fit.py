"""
Diálogos altos que caben en pantallas de 720 px con letra grande: el contenido va en un área con
desplazamiento y los errores y botones quedan siempre a la vista abajo.
"""
from typing import Tuple

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QFontMetrics, QGuiApplication
from PySide6.QtWidgets import QDialog, QFrame, QLineEdit, QScrollArea, QVBoxLayout, QWidget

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


def refit_placeholder(field: QLineEdit) -> None:
    """Vuelve a medir el campo después de cambiar su texto de ayuda."""
    fit = getattr(field, "_placeholder_fit", None)
    if fit is not None:
        fit.apply()


class _PlaceholderFit(QObject):
    """Recalcula el ancho mínimo cuando cambian la fuente o el tema: el tema llega después de crear la ventana."""

    def __init__(self, field: QLineEdit, extra: int) -> None:
        super().__init__(field)
        self.field, self.extra = field, extra

    def apply(self) -> None:
        text = self.field.placeholderText()
        icons = 24 * len(self.field.actions())  # el ojo o la lupa que ocupan el borde del campo
        width = QFontMetrics(self.field.font()).horizontalAdvance(text) + 28 + self.extra + icons  # relleno y borde
        self.field.setMinimumWidth(width)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - API de Qt
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange, QEvent.Type.Polish):
            self.apply()
        return False


def keep_placeholder_visible(field: QLineEdit, extra: int = 12) -> None:
    """El campo nunca es más angosto que su texto de ayuda, con un margen para que no se recorte."""
    fit = _PlaceholderFit(field, extra)
    field._placeholder_fit = fit  # se conserva junto al campo
    field.installEventFilter(fit)
    fit.apply()
