"""Memoria de diseño: tamaño de ventana y divisores sobreviven a cerrar y abrir la app."""
import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QMainWindow, QSplitter, QWidget  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui import layout_memory  # noqa: E402


@pytest.fixture(autouse=True)
def fresh(tmp_path):
    layout_memory.use(tmp_path / "layout.json")
    layout_memory._tracked.clear()
    yield tmp_path / "layout.json"
    layout_memory.use(None)
    layout_memory._tracked.clear()


def two_pane(app):
    split = QSplitter()
    split.addWidget(QWidget())
    split.addWidget(QWidget())
    split.resize(1000, 600)  # con un ancho fijo los tamaños son comparables
    split.show()
    app.processEvents()
    return split


def test_splitter_sizes_come_back_after_reopen(app, fresh):
    first = two_pane(app)
    layout_memory.remember_splitter("prueba.principal", first)
    first.setSizes([300, 700])
    first.show()
    app.processEvents()
    layout_memory.save_all()
    assert json.loads(fresh.read_text())["prueba.principal"] == first.sizes()

    layout_memory._tracked.clear()
    second = two_pane(app)
    second.setSizes([500, 500])
    layout_memory.remember_splitter("prueba.principal", second)
    assert second.sizes() == first.sizes()


def test_window_geometry_comes_back_after_reopen(app, fresh):
    win = QMainWindow()
    win.resize(600, 400)  # menor que la pantalla de la prueba: Qt no recorta la geometría
    win.move(QPoint(40, 60))
    layout_memory.remember_window("ventana", win)
    win.show()
    app.processEvents()
    layout_memory.save_all()

    layout_memory._tracked.clear()
    again = QMainWindow()
    layout_memory.remember_window("ventana", again)
    assert again.width() == 600 and again.height() == 400


def test_restored_geometry_off_every_screen_is_recentered(app, fresh):
    win = QMainWindow()
    win.resize(900, 600)
    win.move(QPoint(-30000, -30000))
    layout_memory._tracked["ventana"] = win
    layout_memory.save_all()
    raw = json.loads(fresh.read_text())["ventana"]
    assert raw  # la geometría se guardó aunque esté fuera de pantalla

    layout_memory._tracked.clear()
    again = QMainWindow()
    layout_memory.remember_window("ventana", again)
    screens = [s.availableGeometry() for s in QGuiApplication.screens()]
    assert any(s.intersects(again.frameGeometry()) for s in screens)


def test_nothing_is_written_when_no_file_is_configured(app, tmp_path):
    layout_memory.use(None)
    widget = QSplitter()
    layout_memory.remember_splitter("sin.archivo", widget)
    layout_memory.save_all()  # no falla ni crea nada
    assert not list(tmp_path.iterdir())


def test_a_widget_deleted_before_saving_does_not_stop_the_save(app, fresh):
    keep = two_pane(app)
    layout_memory.remember_splitter("vive", keep)
    layout_memory.remember_splitter("borrado", two_pane(app))
    keep.setSizes([200, 600])
    app.processEvents()
    layout_memory._tracked["borrado"].deleteLater()
    app.processEvents()
    layout_memory.save_all()  # no revienta aunque un widget ya no exista
    assert json.loads(fresh.read_text())["vive"] == keep.sizes()
