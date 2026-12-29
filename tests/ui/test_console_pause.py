"""Pausa de consola: lo que llega en pausa se recupera al reanudar, sin perder el orden."""
import pytest

pytest.importorskip("PySide6")
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from tests.ui.test_destinations_ui import world  # noqa: E402,F401  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401  # noqa: E402,F401


@pytest.fixture
def panel(world):
    world["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    p = SourcesPanel(world["ctrl"])
    p.sources.setCurrentRow(0)
    return p


def test_lines_received_while_paused_come_back_on_resume(world, panel):
    panel.pause_btn.click()
    world["ctrl"].raw.emit("Mon", "0108 1\r\n0110 2\r\n")
    assert "0110 2" not in panel.console.toPlainText()
    panel.pause_btn.click()
    text = panel.console.toPlainText()
    assert text.index("0108 1") < text.index("0110 2")


def test_resume_shows_the_newest_ten_thousand_and_says_how_many_were_omitted(world, panel):
    panel.pause_btn.click()
    for i in range(25_000):
        world["ctrl"].raw.emit("Mon", f"0108 {i}\r\n")
    panel.pause_btn.click()
    text = panel.console.toPlainText()
    lines = text.split("\n")
    assert "15 000 líneas omitidas durante la pausa" in lines[0]
    assert lines[1] == "0108 15000" and lines[-1] == "0108 24999"
    assert len(lines) == 10_001


def test_status_notices_during_pause_are_kept(world, panel):
    panel.pause_btn.click()
    world["ctrl"].status.emit("Mon", "connected", "10.0.0.5:5000")
    assert "conectado" not in panel.console.toPlainText()
    panel.pause_btn.click()
    assert "conectado: 10.0.0.5:5000" in panel.console.toPlainText()


def test_changing_source_while_paused_drops_the_other_sources_lines(world, panel):
    world["ctrl"].save_source(SourceConfig("Otra", TransportKind.UDP))
    panel.pause_btn.click()
    world["ctrl"].raw.emit("Mon", "0108 9\r\n")
    panel.sources.setCurrentRow(1)
    panel.sources.setCurrentRow(0)
    panel.pause_btn.click()
    assert "0108 9" not in panel.console.toPlainText()
