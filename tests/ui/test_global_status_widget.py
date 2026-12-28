"""Barra inferior: los indicadores muestran el estado con texto y color, nunca solo color."""
import pytest

pytest.importorskip("PySide6")
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui.global_status import Snapshot, StatusIndicators  # noqa: E402


def test_indicators_show_text_and_level(app):
    bar = StatusIndicators()
    bar.show_state(Snapshot("Recibiendo", "Conectado", "12", "último hace 0,4 s", "Normal"), "dark")
    assert bar.wits0.text() == "● WITS0 Recibiendo" and bar.wits0.objectName() == "Success"
    assert bar.wmls.text() == "● WMLS Conectado"
    assert bar.rate.text() == "12 tramas/s · último hace 0,4 s"
    assert bar.pressure.text() == "Normal" and bar.pressure.objectName() == "Muted"
    assert bar.theme.text() == "Tema oscuro"


def test_paused_by_error_is_an_error_level(app):
    bar = StatusIndicators()
    bar.show_state(Snapshot("Error", "Sin conexión", "0", "sin datos", "Pausado por error"), "light")
    assert bar.pressure.objectName() == "Error"
    assert bar.wits0.objectName() == "Error"
    assert bar.theme.text() == "Tema claro"


def test_no_source_running_shows_stopped(app):
    bar = StatusIndicators()
    bar.show_state(Snapshot("Detenida", "Sin conexión", "0", "sin datos", "Normal"), "dark")
    assert bar.wits0.text() == "● WITS0 Detenida" and bar.wits0.objectName() == "Muted"
