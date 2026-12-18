"""Flujo «recibir primero» en Transmisión: grabar, mapear después y transmitir lo grabado."""
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QMessageBox  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.transmission.presentation.transmission_panel import TransmissionPanel  # noqa: E402
from features.transmission.presentation.transmit_dialog import TransmitDialog, default_since  # noqa: E402
from features.wits0_recording.adapters.recording_store import RecordingSummary  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL  # noqa: E402
from tests.ui.test_recording_ctrl import feed, indexes, monitor_only, run, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401


def test_monitoring_shows_recording_and_what_is_missing(world):
    w = world
    monitor_only(w)
    p = TransmissionPanel(w["ctrl"])
    p.select("Equipo")
    feed(w, 100, 101)
    run(w, 2)
    p._show()
    assert p.badge.text() == "Recibiendo y grabando"
    assert "Grabado: 2 tramas" in p.recording_label.text()
    assert not p.transmit_btn.isHidden() and not p.transmit_btn.isEnabled()
    assert "perfil" in p.missing.text() and "destino" in p.missing.text() and "se graba" in p.missing.text()
    assert p.cards["mapeo"].combo.isEnabled()
    assert p.resume_check.isChecked()


def test_transmit_button_sends_recorded_then_live(world, monkeypatch):
    w = world
    monitor_only(w)
    feed(w, 100, 101)
    run(w, 2)
    MappingPanel(w["ctrl"]).create_from_service("Depth_RN", "0110")
    w["ctrl"].save_profile_by_name("Depth_RN")
    p = TransmissionPanel(w["ctrl"])
    p.select("Equipo")
    p.cards["mapeo"].combo.setCurrentIndex(p.cards["mapeo"].combo.findData("Depth_RN"))
    w["ctrl"].set_destinations("Equipo", [PRINCIPAL])
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    p._show()
    assert p.transmit_btn.isEnabled() and p.missing.isHidden()
    dlg = p.transmit_dialog()
    assert dlg.recorded_radio.isChecked() and "2 tramas grabadas" in dlg.info.text()
    monkeypatch.setattr(TransmitDialog, "exec", lambda self: True)
    p.open_transmit()
    feed(w, 102)
    run(w)
    assert indexes(w) == ["100", "101", "102"]
    p._show()
    assert p.badge.text() == "Transmitiendo" and p.transmit_btn.isHidden() and not p.stop_sending_btn.isHidden()
    assert not p.cards["mapeo"].combo.isEnabled()
    p.stop_sending_btn.click()
    assert w["ctrl"].is_running("Equipo") and not w["ctrl"].is_sending("Equipo")


def test_from_now_only(world):
    summary = RecordingSummary(5, datetime(2026, 12, 18, 9, tzinfo=timezone.utc),
                               datetime(2026, 12, 18, 10, tzinfo=timezone.utc), 100)
    dlg = TransmitDialog(None, "Equipo", summary, lambda since: 5)
    dlg.now_radio.setChecked(True)
    assert dlg.since_value() is None and not dlg.since.isEnabled()
    assert "no se envía" in dlg.info.text()


def test_nothing_recorded_only_offers_now(world):
    dlg = TransmitDialog(None, "Equipo", RecordingSummary(0, None, None, 0), lambda since: 0)
    assert not dlg.recorded_radio.isEnabled() and dlg.since_value() is None


def test_default_since_is_today_or_the_start():
    now = datetime(2026, 12, 18, 18, tzinfo=timezone.utc)
    old = RecordingSummary(9, now - timedelta(days=3), now, 1)
    assert default_since(old, now) > now - timedelta(days=1)
    recent = RecordingSummary(9, now - timedelta(hours=1), now, 1)
    assert default_since(recent, now) == now - timedelta(hours=1)


def test_resume_checkbox_is_saved(world):
    w = world
    monitor_only(w)
    p = TransmissionPanel(w["ctrl"])
    p.select("Equipo")
    p.resume_check.setChecked(False)
    assert w["ctrl"].source("Equipo").resume_on_open is False


def test_export_and_delete_recording(world, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    w = world
    monitor_only(w)
    feed(w, 100)
    run(w, 2)
    p = TransmissionPanel(w["ctrl"])
    p.select("Equipo")
    out = tmp_path / "x.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    p.export_recording()
    assert "0110 100" in out.read_text(encoding="utf-8") and "1 tramas" in p.next_step.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    p.delete_recording()
    assert w["ctrl"].recording_summary("Equipo").frames == 0
    assert "RecordingDeleted" in [e.operation for e in w["audit"].entries]


def test_first_steps_start_with_the_source_and_open_the_guide(world, monkeypatch):
    from ui.flow_guide import FlowGuide
    p = TransmissionPanel(world["ctrl"])
    p.empty.refresh()
    first = next(k for k, (mark, btn) in p.empty.rows.items() if btn and btn.objectName() == "Primary")
    assert first == "fuente"
    opened = []
    monkeypatch.setattr(FlowGuide, "exec", lambda self: opened.append(self) or 0)
    p.empty.guide_btn.click()
    assert opened and opened[0].receive_first and opened[0].configure_first
