"""Reanudar al abrir: las transmisiones en marcha al cerrar la app arrancan solas al volver a abrirla."""
import pytest

pytest.importorskip("PySide6")
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.secret_store import MemorySecretStore  # noqa: E402
from tests.ui.test_destinations_ui import _Audit, source, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from tests.unit.test_pipeline import FakeTransport  # noqa: E402


def reopen(w, tmp_path):
    """Una app nueva sobre la misma configuración."""
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), w["wmls"],
                           transport_factory=lambda cfg: FakeTransport(), secrets=MemorySecretStore())
    ctrl.audit = _Audit()
    return ctrl


def test_running_at_close_resumes_on_open(world, tmp_path):
    w = world
    w["ctrl"].save_source(source())
    w["ctrl"].start("Equipo")
    w["ctrl"].stop_all()  # cerrar la app
    assert w["ctrl"].source("Equipo").was_running
    ctrl = reopen(w, tmp_path)
    assert ctrl.resume_on_open() == ["Equipo"]
    assert ctrl.is_running("Equipo")
    assert [e.operation for e in ctrl.audit.entries] == ["TransmissionResumed"]
    ctrl.stop_all()


def test_stopped_by_hand_does_not_resume(world, tmp_path):
    w = world
    w["ctrl"].save_source(source())
    w["ctrl"].start("Equipo")
    w["ctrl"].stop("Equipo")
    ctrl = reopen(w, tmp_path)
    assert ctrl.resume_on_open() == [] and not ctrl.is_running("Equipo")


def test_option_off_does_not_resume(world, tmp_path):
    w = world
    cfg = source()
    cfg.resume_on_open = False
    w["ctrl"].save_source(cfg)
    w["ctrl"].start("Equipo")
    w["ctrl"].stop_all()
    ctrl = reopen(w, tmp_path)
    assert ctrl.resume_on_open() == []


def test_resume_that_cannot_start_is_reported_and_audited(world, tmp_path):
    w = world
    from tests.ui.test_destinations_ui import BACKUP
    w["secrets"].put(BACKUP.secret_key, "clave")
    w["ctrl"].save_source(source(BACKUP))
    w["ctrl"].start("Equipo")
    w["ctrl"].stop_all()
    ctrl = reopen(w, tmp_path)  # en esta app no está guardada la contraseña del respaldo
    errors = []
    ctrl.error.connect(lambda n, m: errors.append(m))
    assert ctrl.resume_on_open() == []
    assert errors and "TransmissionNotResumed" in [e.operation for e in ctrl.audit.entries]
