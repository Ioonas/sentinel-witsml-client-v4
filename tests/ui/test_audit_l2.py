"""Auditoría L2: pruebas de los hallazgos del lote (ver docs/superpowers/plans/2026-12-29-auditoria-modular.md)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from tests.unit.test_audit import entry  # noqa: E402
from ui.styles.theme import stylesheet  # noqa: E402
from ui.styles.tokens import DARK, LIGHT  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def shown_panel(app, tmp_path, width, height, palette):
    log = AuditLog(tmp_path / "a.jsonl")
    for i in range(3):
        log.append(entry(i))
    app.setStyleSheet(stylesheet(palette, base_pt=10))
    panel = AuditPanel(log)
    panel.resize(width, height)
    panel.show()
    for _ in range(3):
        app.processEvents()
    return panel


@pytest.mark.parametrize("palette", [DARK, LIGHT], ids=["oscuro", "claro"])
@pytest.mark.parametrize("width,height", [(1046, 720), (1686, 1080)])
def test_operation_combo_shows_its_full_first_label(app, tmp_path, width, height, palette):
    panel = shown_panel(app, tmp_path, width, height, palette)
    try:
        combo = panel.operation
        needed = combo.fontMetrics().horizontalAdvance("Todas las operaciones") + 40  # 40 px: flecha y margen
        assert combo.width() >= needed, (combo.width(), needed)
    finally:
        app.setStyleSheet("")


def test_loading_5000_operations_stays_under_a_second(app, tmp_path):
    # Medición L2: ~240 ms con 5000 filas y 10–25 ms por filtro. El límite de 1 s solo vigila regresiones grandes.
    import time
    from features.audit.adapters.audit_log import AuditLog as _Log
    log = _Log(tmp_path / "grande.jsonl")
    for i in range(5000):
        log.append(entry(i, -433 if i % 9 == 0 else 1))
    start = time.perf_counter()
    panel = AuditPanel(log)
    panel.show()
    app.processEvents()
    elapsed = time.perf_counter() - start
    assert panel.table.rowCount() == 5000
    assert elapsed < 1.0, elapsed
