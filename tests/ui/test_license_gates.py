"""Puntos de licencia: con la puerta por omisión todo está disponible; sin el módulo, deshabilitado y explicado."""
import pytest

pytest.importorskip("PySide6")
from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourceDialog  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from shared.licensing import AllowAllGate, FixedGate, Module  # noqa: E402
from tests.ui.test_wits0_panels import app, env, spin  # noqa: E402,F401

CORE_ONLY = FixedGate({Module.CORE})


def serial_item(dlg):
    model = dlg.kind.model()
    return next(model.item(i) for i in range(model.rowCount()) if "Serie" in model.item(i).text())


def test_serial_transport(app):
    open_dlg = SourceDialog(None, ["P"])  # se conserva la referencia: el modelo vive con el diálogo
    assert serial_item(open_dlg).isEnabled()
    locked = SourceDialog(None, ["P"], gate=CORE_ONLY)
    item = serial_item(locked)
    assert not item.isEnabled() and "Ingesta serie" in item.toolTip()


def test_serial_source_does_not_start_without_module(env):
    app, port, wmls, ctrl, transports, store = env
    ctrl.gate = CORE_ONLY
    ctrl.save_source(SourceConfig("Puerto", TransportKind.SERIAL, serial_port="COM3"))
    errors = []
    ctrl.error.connect(lambda n, m: errors.append(m))
    ctrl.start("Puerto")
    assert not ctrl.is_running("Puerto") and "Ingesta serie" in errors[0]


def test_new_trajectory(env):
    app, port, wmls, ctrl, transports, store = env
    assert WitsmlPanel(wmls).gate.allows(Module.TRAJECTORY)
    panel = WitsmlPanel(wmls, gate=CORE_ONLY)
    panel._update_actions()
    assert not panel.new_traj_btn.isEnabled() and "Trayectorias" in panel.new_traj_btn.toolTip()


def test_audit_export(app, tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    assert AuditPanel(log).export_btn.isEnabled()
    panel = AuditPanel(log, gate=CORE_ONLY)
    assert not panel.export_btn.isEnabled() and "Exportación" in panel.export_btn.toolTip()


def test_main_window_shares_one_gate(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    window = main.build_window()
    wmls_panel, audit_panel = window.page("Servidor WMLS"), window.page("Auditoría")
    assert isinstance(window._wits0.gate, AllowAllGate)
    assert wmls_panel.gate is window._wits0.gate is audit_panel.gate
