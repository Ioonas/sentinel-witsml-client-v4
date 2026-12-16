"""
Íconos Lucide (ISC, ver assets/icons/LICENSE-lucide.txt) teñidos con la paleta del tema.

Cada QIcon usa un motor propio que lee el tema activo al pintar: al cambiar de claro a oscuro
los íconos ya colocados se recolorean solos. Deshabilitado usa text_disabled; role="danger"
usa danger_text y role="accent" el color de acento.
"""
from pathlib import Path
from typing import Dict

from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QApplication

from ui.styles.tokens import palette_named

ICON_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"
ICON_NAMES = sorted(p.stem for p in ICON_DIR.glob("*.svg"))
_SOURCES: Dict[str, str] = {}


def _source(name: str) -> str:
    if name not in _SOURCES:
        path = ICON_DIR / f"{name}.svg"
        if not path.exists():
            raise KeyError(f"Ícono no encontrado: {name}")
        _SOURCES[name] = path.read_text(encoding="utf-8")
    return _SOURCES[name]


def _color(role: str, mode: QIcon.Mode) -> str:
    app = QApplication.instance()
    pal = palette_named((app.property("theme_name") if app else None) or "dark")
    if mode == QIcon.Mode.Disabled:
        return pal.text_disabled
    if role == "danger":
        return pal.danger_text
    if role == "accent":
        return pal.focus
    if role == "on_accent":
        return pal.on_accent
    return pal.text_primary


class _TintedEngine(QIconEngine):
    def __init__(self, name: str, role: str) -> None:
        super().__init__()
        self.name, self.role = name, role
        _source(name)  # falla al crear, no al pintar

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:  # noqa: N802
        svg = _source(self.name).replace("currentColor", _color(self.role, mode))
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        side = min(rect.width(), rect.height())
        target = QRectF(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2, side, side)
        renderer.render(painter, target)

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:  # noqa: N802
        img = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint(p, QRect(QPoint(0, 0), size), mode, state)
        p.end()
        return QPixmap.fromImage(img)

    def clone(self) -> "QIconEngine":
        return _TintedEngine(self.name, self.role)


def icon(name: str, role: str = "text") -> QIcon:
    return QIcon(_TintedEngine(name, role))


def icon_button(button: QAbstractButton, name: str, tip: str, role: str = "text") -> None:
    """Botón de solo ícono: el tooltip dice «Acción · qué pasa después» y la acción es su nombre accesible."""
    button.setIcon(icon(name, role))
    button.setText("")
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" · ")[0])
    button.setIconSize(QSize(18, 18))
    button.setProperty("iconOnly", True)  # la hoja de estilo le quita el relleno de los botones de texto


def decorate(button: QAbstractButton, name: str, tip: str, role: str = "text") -> None:
    """Ícono junto al texto, más el tooltip «Acción · qué pasa después»."""
    button.setIcon(icon(name, role))
    button.setIconSize(QSize(16, 16))
    button.setToolTip(tip)


def apply_icons(owner, spec) -> None:
    """
    spec: (atributo, ícono o "", tooltip, solo_ícono). Un atributo que no existe es un error de escritura.
    Si el botón ya tenía un tooltip propio (una licencia que falta, un aviso), ese se conserva.
    """
    for attr, name, tip, icon_only in spec:
        button = getattr(owner, attr)
        action = tip.split(" · ")[0]
        tip = button.toolTip() or tip
        if icon_only:
            icon_button(button, name, tip)
        elif name:
            decorate(button, name, tip)
        else:
            button.setToolTip(tip)
        button.setAccessibleName(action)


def header_tips(table, tips) -> None:
    """Tooltip por encabezado de columna: qué muestra cada una."""
    for c, tip in enumerate(tips):
        item = table.horizontalHeaderItem(c)
        if item is not None:
            item.setToolTip(tip)
