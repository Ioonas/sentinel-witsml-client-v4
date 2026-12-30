import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402


@pytest.fixture
def window(monkeypatch, tmp_path):
    import main
    from tests.unit.fakes import FakeWmls
    monkeypatch.setattr(main, "HttpxWmlsClient", lambda url, user, pwd, timeout=None: FakeWmls())
    win = main.build_window()
    yield win
    win.close()


def test_status_bar_leaves_error_after_a_successful_operation(window):
    QApplication.processEvents()
    panel = window.findChildren(WitsmlPanel)[0]
    c = panel.c
    c.error.emit("El servidor no respondió.")
    window._status_timer.timeout.emit()
    assert "Error" in window.indicators.wmls.text()
    # Una operación que sí responde quita el error de la barra inferior.
    c.saved.emit("Guardado.")
    window._status_timer.timeout.emit()
    assert "Error" not in window.indicators.wmls.text()
