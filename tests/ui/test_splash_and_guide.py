import pytest

pytest.importorskip("PySide6")
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def test_splash_shows_step_and_waits_the_minimum(app):
    from ui.splash import MIN_SECONDS, Splash
    t = [0.0]
    s = Splash(clock=lambda: t[0])
    s.set_step("Abriendo la cola en disco…")
    assert s.step == "Abriendo la cola en disco…"
    assert s.remaining() == pytest.approx(MIN_SECONDS)
    t[0] = 5
    assert s.remaining() == 0
    img = s.grab().toImage()
    assert img.width() == 540 and img.height() == 320
    s.close()


def test_splash_finish_shows_the_window_and_calls_then(app):
    from PySide6.QtWidgets import QWidget
    from ui.splash import Splash
    t = [0.0]
    s = Splash(clock=lambda: t[0])
    t[0] = 99.0  # ya pasó el mínimo
    win = QWidget()
    called = []
    s.finish(win, lambda: called.append(True))
    for _ in range(20):
        app.processEvents()
    assert called and win.isVisible()
    win.close()


def test_guide_first_time_offers_dont_show_again(app):
    from ui.flow_guide import FlowGuide
    g = FlowGuide(None, first_time=True)
    assert g.dont_show.isChecked() and not g.dont_show.isHidden()
    assert FlowGuide(None).dont_show.isHidden()
