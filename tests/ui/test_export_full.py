"""Exportar la consola exporta todo lo recibido, también lo que la pausa no mostró."""
import pytest

pytest.importorskip("PySide6")
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from tests.ui.test_recording_ctrl import feed, monitor_only, run, world  # noqa: E402,F401  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401  # noqa: E402,F401


def test_status_changes_are_kept_in_the_recording(world):
    w = world
    monitor_only(w)
    w["ctrl"].status.emit("Equipo", "connected", "10.0.0.5:5000")
    w["ctrl"].status.emit("Equipo", "reconnecting", "el equipo cerró la conexión")
    events = [(kind, text) for _, kind, text in w["recording"].events("Equipo")]
    assert events[-2:] == [("ok", "conectado: 10.0.0.5:5000"),
                           ("warning", "reintentando: el equipo cerró la conexión")]


def test_export_has_every_frame_received_while_the_console_was_paused(world, tmp_path):
    w = world
    monitor_only(w)
    panel = SourcesPanel(w["ctrl"])
    panel.sources.setCurrentRow(0)
    panel.pause_btn.click()
    frames = 10_500  # más que lo que la consola retiene: la pausa omite las más viejas
    feed(w, *range(frames))
    run(w, 2)
    panel.pause_btn.click()
    out = tmp_path / "todo.txt"
    panel.export_console(out)
    text = out.read_text(encoding="utf-8")
    assert text.startswith("Consola WITS0 · Equipo")
    assert "0110 0\n" in text  # la primera trama
    assert f"0110 {frames - 1}\n" in text  # la última
    assert text.count("\n0110 ") + text.startswith("0110 ") == frames  # cada trama, también las omitidas
