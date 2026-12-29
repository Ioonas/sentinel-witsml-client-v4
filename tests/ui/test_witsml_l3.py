"""Servidor WMLS L3: pruebas de los hallazgos del lote (ver docs/superpowers/plans/2026-12-29-auditoria-modular.md)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.unit.fakes import FakeWmls  # noqa: E402
from ui import layout_memory  # noqa: E402
from ui.styles.theme import stylesheet  # noqa: E402
from ui.styles.tokens import DARK, LIGHT  # noqa: E402

LONG = "Pozo de prueba 1 con nombre largo para la columna"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def settle(app, controller):
    for _ in range(50):
        controller.wait()
        app.processEvents()


def connected_panel(app, width, height, palette):
    port = FakeWmls()
    for i in range(1, 4):
        port.objects[ObjectType.WELL][f"W{i}"] = ("", "")
        port.names[f"W{i}"] = LONG if i == 1 else f"Pozo {i}"
    controller = WitsmlController(lambda u, n, p: port)
    app.setStyleSheet(stylesheet(palette, base_pt=10))
    panel = WitsmlPanel(controller)
    panel.resize(width, height)
    panel.show()
    panel.user.setText("svc")
    panel.password.setText("secreto")
    panel.connect_btn.click()
    settle(app, controller)
    for _ in range(3):
        app.processEvents()
    return panel


@pytest.mark.parametrize("palette", [DARK, LIGHT], ids=["oscuro", "claro"])
@pytest.mark.parametrize("width,height", [(1046, 720), (1686, 1080)])
def test_long_object_name_is_readable_in_the_contents_list(app, tmp_path, width, height, palette, monkeypatch):
    monkeypatch.setattr(layout_memory, "_path", tmp_path / "layout.json")  # sin preferencias guardadas
    panel = connected_panel(app, width, height, palette)
    try:
        t = panel.contents
        row = next(r for r in range(t.rowCount()) if t.item(r, 0).text() == LONG)
        fm = t.fontMetrics()
        # El nombre llena el espacio que dejan Tipo y Rango: sin hueco ni recorte innecesario.
        used = sum(t.columnWidth(c) for c in range(t.columnCount()))
        assert used >= t.viewport().width() - 2, (used, t.viewport().width())
        if width >= 1686:  # con ventana ancha el nombre completo cabe
            assert fm.horizontalAdvance(LONG) <= t.columnWidth(0) - 12, (t.columnWidth(0), fm.horizontalAdvance(LONG))
        assert row >= 0
    finally:
        app.setStyleSheet("")
