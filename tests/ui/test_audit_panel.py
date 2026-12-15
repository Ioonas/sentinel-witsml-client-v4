import csv
import threading

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from tests.unit.test_audit import entry  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def visible_rows(panel):
    return [r for r in range(panel.table.rowCount()) if not panel.table.isRowHidden(r)]


def test_panel_lists_newest_first_with_readable_columns(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    log.append(entry(1))
    log.append(entry(2, code=-433))
    panel = AuditPanel(log)
    assert panel.table.rowCount() == 2
    assert panel.table.item(0, 3).text() == "W2" and panel.table.item(0, 6).text() == "Error -433"
    assert panel.table.item(1, 1).text() == "Alta" and panel.table.item(1, 6).text() == "Correcto"
    assert panel.table.item(0, 0).text() == "2026-12-14 18:00:00"


def test_filters(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    for i, code in enumerate([1, -433, 1]):
        log.append(entry(i, code))
    panel = AuditPanel(log)
    panel.only_errors.setChecked(True)
    assert len(visible_rows(panel)) == 1
    panel.only_errors.setChecked(False)
    panel.search.setText("w2")
    assert [panel.table.item(r, 3).text() for r in visible_rows(panel)] == ["W2"]
    assert "1 de 3" in panel.count.text()


def test_live_updates_from_worker_threads(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    panel = AuditPanel(log)
    t = threading.Thread(target=lambda: log.append(entry(7)))
    t.start()
    t.join()
    for _ in range(20):
        app.processEvents()
    assert panel.table.rowCount() == 1 and panel.table.item(0, 3).text() == "W7"


def test_export_csv_writes_visible_rows(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    log.append(entry(1))
    log.append(entry(2, code=-433))
    panel = AuditPanel(log)
    panel.only_errors.setChecked(True)
    out = tmp_path / "export.csv"
    assert panel.export_to(out) == 1
    rows = list(csv.reader(out.open(encoding="utf-8-sig")))
    assert rows[0][0] == "Hora" and rows[1][3] == "W2" and len(rows) == 2


def test_empty_state_explains(app, tmp_path):
    panel = AuditPanel(AuditLog(tmp_path / "a.jsonl"))
    assert not panel.empty_hint.isHidden() and "Aún no hay" in panel.empty_hint.text()


def test_long_cells_show_full_text_in_tooltip(app, tmp_path):
    from dataclasses import replace
    log = AuditLog(tmp_path / "a.jsonl")
    log.append(replace(entry(1, code=-409), message="log requiere una curva de indice cuyo mnemonico coincida"))
    panel = AuditPanel(log)
    assert panel.table.item(0, 7).toolTip().startswith("log requiere una curva")


def test_source_silence_is_shown_as_a_warning(app, tmp_path):
    from features.audit.adapters.audit_log import AuditLog
    from features.audit.domain.entry import AuditEntry
    from features.audit.presentation.audit_panel import AuditPanel
    log = AuditLog(tmp_path / "a.jsonl")
    panel = AuditPanel(log)
    log.append(AuditEntry("2026-12-14T23:40:00-06:00", "SourceSilent", "fuente WITS0", "", "", "Equipo 12", -1,
                          "Sin tramas desde hace 7 s (cadencia habitual 1 s).", "UDP", 0, ""))
    app.processEvents()
    assert panel.table.item(0, 1).text() == "Fuente callada" and panel.table.item(0, 6).text() == "Aviso"
    labels = [panel.operation.itemText(i) for i in range(panel.operation.count())]
    assert "Fuente callada" in labels and "Fuente reanudada" in labels


def test_main_wires_audit_into_sources(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    assert window._wits0.audit is not None
