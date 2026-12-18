"""Campos de contraseña con un botón (ojo) para mostrarla u ocultarla."""
from typing import Optional

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLineEdit

from ui.icons import icon

_SHOW = "Mostrar la contraseña"
_HIDE = "Ocultar la contraseña"


def add_reveal(edit: QLineEdit) -> QAction:
    """Agrega el ojo al final del campo. La contraseña vuelve a ocultarse al cerrar el diálogo que lo contiene."""
    action = edit.addAction(icon("eye"), QLineEdit.ActionPosition.TrailingPosition)
    action.setObjectName("reveal_password")
    action.setToolTip(_SHOW)
    action.setText(_SHOW)  # nombre accesible del botón

    def toggle() -> None:
        _show(edit, action, edit.echoMode() == QLineEdit.EchoMode.Password)

    action.triggered.connect(toggle)
    edit.installEventFilter(_HideOnClose(edit))  # al cerrar el diálogo o la ventana, vuelve a ocultarse
    return action


class _HideOnClose(QObject):
    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Hide and isinstance(watched, QLineEdit):
            hide(watched)
        return False


def _show(edit: QLineEdit, action: QAction, shown: bool) -> None:
    try:
        edit.setEchoMode(QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password)
        action.setIcon(icon("eye-off" if shown else "eye"))
        action.setToolTip(_HIDE if shown else _SHOW)
        action.setText(action.toolTip())
    except RuntimeError:  # la ventana se está destruyendo: ya no hay nada que mostrar ni ocultar
        pass


def hide(edit: QLineEdit) -> None:
    try:
        action = reveal_action(edit)
    except RuntimeError:
        return
    if action is not None:
        _show(edit, action, False)


def reveal_action(edit: QLineEdit) -> Optional[QAction]:
    return next((a for a in edit.actions() if a.objectName() == "reveal_password"), None)
