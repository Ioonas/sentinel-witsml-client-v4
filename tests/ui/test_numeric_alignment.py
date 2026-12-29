"""Cifras de Auditoría y Mapeo: alineadas a la derecha y con fuente monoespaciada, como en Transmisión."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401
from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.audit.domain.entry import AuditEntry  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from features.channel_mapping.domain.mapping import ChannelMapping  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import COL_OFFSET, MappingPanel  # noqa: E402


def _assert_figure(item):
    assert item.textAlignment() & Qt.AlignmentFlag.AlignRight
    assert item.font().styleHint() == item.font().StyleHint.Monospace


def test_audit_duration_is_a_right_aligned_monospace_figure(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    panel = AuditPanel(log)
    log.append(AuditEntry("2026-12-14T23:40:00-06:00", "SourceSilent", "fuente WITS0", "", "", "Equipo 12", -1,
                          "Sin tramas.", "UDP", 1234, ""))
    app.processEvents()
    _assert_figure(panel.table.item(0, 8))


def test_audit_text_column_is_not_a_figure(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    panel = AuditPanel(log)
    log.append(AuditEntry("2026-12-14T23:40:00-06:00", "SourceSilent", "fuente WITS0", "", "", "Equipo 12", -1,
                          "Sin tramas.", "UDP", 1234, ""))
    app.processEvents()
    assert not (panel.table.item(0, 7).textAlignment() & Qt.AlignmentFlag.AlignRight)


def test_mapping_offset_is_a_right_aligned_monospace_figure(env):  # noqa: F811
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_blank("P")
    panel._append_row(ChannelMapping(code="1", mnemonic="DEPTH", unit="m", offset=-2.5))
    _assert_figure(panel.channels.item(0, COL_OFFSET))
