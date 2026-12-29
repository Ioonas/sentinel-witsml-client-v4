"""Estado vacío de una vista: qué falta (diagnóstico), un icono y, si hay, el paso siguiente."""
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from ui.icons import icon


class EmptyState(QWidget):
    def __init__(self, diagnosis: str = "", glyph: str = "info", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._callback: Optional[Callable[[], None]] = None
        column = QVBoxLayout(self)
        column.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._column = column
        column.setSpacing(10)
        # Icono decorativo: deshabilitado para que tome el color atenuado del tema.
        self.glyph = QToolButton()
        self.glyph.setIcon(icon(glyph))
        self.glyph.setIconSize(self.glyph.iconSize() * 2)
        self.glyph.setStyleSheet("QToolButton { border: none; background: transparent; }")
        self.glyph.setEnabled(False)
        self.glyph.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.glyph.setToolTip(diagnosis)
        self.glyph.setAccessibleName(diagnosis or "Estado vacío")
        column.addWidget(self.glyph, 0, Qt.AlignmentFlag.AlignHCenter)
        self._label = QLabel(diagnosis)
        self._label.setObjectName("EmptyState")
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self._label)
        self.button = QPushButton()
        self.button.setObjectName("Primary")
        self.button.clicked.connect(self._fire)
        self.button.hide()
        column.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)

    def pin_top(self, margin: int = 28) -> None:
        """Ancla el contenido arriba, con el mismo margen en todas las vistas: estados contiguos quedan alineados."""
        self._column.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self._column.setContentsMargins(0, margin, 0, 0)

    def text(self) -> str:
        return self._label.text()

    def setText(self, text: str) -> None:  # noqa: N802 - misma firma que QLabel, para las vistas que ya lo usan
        self._label.setText(text)
        self.glyph.setToolTip(text)
        self.glyph.setAccessibleName(text or "Estado vacío")

    def setAction(self, text: str, callback: Callable[[], None], tip: str = "") -> None:  # noqa: N802
        """Botón con el paso siguiente. `tip` explica qué hace el botón (por omisión, su texto)."""
        self._callback = callback
        self.button.setText(text)
        self.button.setToolTip(tip or text)
        self.button.show()

    def _fire(self) -> None:
        if self._callback is not None:
            self._callback()
