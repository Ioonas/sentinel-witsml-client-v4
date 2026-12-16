import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from ui.icons import ICON_NAMES, icon, icon_button  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _ink(app, theme, mode=QIcon.Mode.Normal):
    app.setProperty("theme_name", theme)
    img = icon("folder").pixmap(QSize(24, 24), mode).toImage()
    return {img.pixelColor(x, y).name() for x in range(24) for y in range(24) if img.pixelColor(x, y).alpha() > 200}


def test_icon_renders_with_theme_text_color(app):
    assert "#edf2f6" in _ink(app, "dark")
    assert "#202b36" in _ink(app, "light")  # el mismo QIcon se recolorea con el tema


def test_disabled_icon_uses_disabled_color(app):
    assert "#93a0ac" in _ink(app, "dark", QIcon.Mode.Disabled)


def test_unknown_icon_names_the_missing_file(app):
    with pytest.raises(KeyError, match="no-existe"):
        icon("no-existe")


def test_every_declared_icon_exists(app):
    for name in ICON_NAMES:
        assert not icon(name).pixmap(16, 16).isNull()


def test_icon_button_keeps_only_icon_with_tooltip_and_accessible_name(app):
    b = QToolButton()
    b.setText("Agregar datos")
    icon_button(b, "list-plus", "Agregar datos · añade filas al final del log")
    assert b.text() == "" and b.toolTip() == "Agregar datos · añade filas al final del log"
    assert b.accessibleName() == "Agregar datos" and not b.icon().isNull()
