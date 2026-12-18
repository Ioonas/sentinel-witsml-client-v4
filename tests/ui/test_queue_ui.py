import dataclasses
from collections import namedtuple

import httpx
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.transmission_queue.adapters.sqlite_spool import SpoolStore  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType, WmlsResult  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.secret_store import MemorySecretStore  # noqa: E402
from tests.ui.test_destinations_ui import BACKUP, feed, server, source  # noqa: E402
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from tests.unit.test_pipeline import FakeTransport  # noqa: E402

Usage = namedtuple("Usage", "total used free")
GB = 1024 ** 3


class Disk:
    def __init__(self, free):
        self.free = free

    def __call__(self, path):
        return Usage(100 * GB, 0, self.free)


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def world(app, tmp_path):
    port = server()
    wmls = WitsmlController(lambda u, n, p: port)
    transports = []

    def transport_factory(cfg):
        transports.append(FakeTransport())
        return transports[-1]

    audit, disk, clock = AuditLog(tmp_path / "audit.jsonl"), Disk(50 * GB), Clock()
    secrets = MemorySecretStore()
    secrets.put(BACKUP.secret_key, "x")
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), wmls, transport_factory=transport_factory,
                           port_factory=lambda u, n, p: port, secrets=secrets, audit=audit,
                           spool=SpoolStore(tmp_path / "cola.db"), disk_usage=disk, clock=clock)
    MappingPanel(ctrl).create_from_service("Depth_RN", "0110")
    ctrl.save_profile_by_name("Depth_RN")
    ctrl.save_source(source(BACKUP))
    w = dict(app=app, wmls=wmls, ctrl=ctrl, port=port, transports=transports, audit=audit, disk=disk,
             clock=clock, tmp=tmp_path)
    yield w
    ctrl.stop_all()
    ctrl.wait()
    wmls.wait()


def run(w, rounds=6):
    for _ in range(rounds):
        w["ctrl"].pump_all()
        spin(w["app"], w["ctrl"], w["wmls"], 5)


def go_down(port):
    def down(*a, **k):
        raise httpx.ConnectError("sin red")
    port.update_in_store = down


def test_rows_wait_in_the_queue_while_the_server_is_down(world):
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)                         # crea el log
    go_down(w["port"])
    feed(w, 100, 101, 102)
    run(w)
    w["ctrl"].stop("Equipo")
    w["ctrl"].wait()
    assert w["ctrl"].queued("Equipo") == 3


def test_volume_alerts_only_on_level_changes(world):
    w = world
    reports = []
    w["ctrl"].volume.connect(reports.append)
    w["ctrl"].check_volume(force=True)
    w["disk"].free = 0.5 * GB                  # queda menos que la reserva de 2 GB
    w["clock"].t = 5
    w["ctrl"].check_volume()                   # aún no pasan 10 s: no mide
    w["clock"].t = 11
    w["ctrl"].check_volume()
    w["clock"].t = 22
    w["ctrl"].check_volume()                   # mismo nivel: no se repite en Auditoría
    w["disk"].free = 50 * GB
    w["clock"].t = 33
    w["ctrl"].check_volume()
    ops = [e.operation for e in w["audit"].recent()]
    assert ops == ["QueueNormal", "QueueCritical"]  # recent(): lo más nuevo primero
    assert reports[-1].level == "normal" and len(reports) == 4


def test_reserve_reached_stops_accepting_in_running_destinations(world):
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    w["disk"].free = 0.5 * GB
    w["ctrl"].check_volume(force=True)
    sender = w["ctrl"]._pipelines["Equipo"].senders[0]
    assert sender.feeder.buffer.accepting is False
    w["disk"].free = 50 * GB
    w["ctrl"].check_volume(force=True)
    assert sender.feeder.buffer.accepting is True


def test_set_aside_from_the_controller_is_audited(world):
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    w["port"].fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    feed(w, 100, 101)
    run(w, 3)
    assert w["ctrl"].set_aside("Equipo", "Respaldo") == 2
    entry = w["audit"].recent()[0]
    assert entry.operation == "QueueSetAside" and "2 filas" in entry.detail


def tx_panel(w):
    from features.transmission.presentation.transmission_panel import TransmissionPanel
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    return panel


def queue_col(panel):
    from features.transmission.presentation.transmission_panel import DEST_COLUMNS
    return DEST_COLUMNS.index("En cola")


def test_destination_table_shows_queue_and_set_aside_only_on_data_error(world, monkeypatch):
    w = world
    panel = tx_panel(w)
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    go_down(w["port"])
    feed(w, 100, 101, 102)
    run(w)
    assert panel.dest_table.item(0, queue_col(panel)).text().startswith("3 filas · ")
    panel.dest_table.selectRow(0)
    assert not panel.rejection_bar.isVisibleTo(panel)


def test_deleting_a_source_with_queued_rows_asks_first(world, monkeypatch):
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    go_down(w["port"])
    feed(w, 100, 101)
    run(w)
    w["ctrl"].stop("Equipo")
    w["ctrl"].wait()
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
    panel = SourcesPanel(w["ctrl"])
    panel.sources.setCurrentRow(0)
    panel._delete()
    assert "2 filas en cola" in asked[0] and w["ctrl"].queued("Equipo") == 0
    assert w["audit"].recent()[0].operation == "QueueDiscarded"


def test_settings_have_queue_levels(world):
    from features.settings.presentation.settings_panel import SettingsPanel
    w = world
    panel = SettingsPanel(w["ctrl"], data_dir=w["tmp"], on_theme=lambda t: None)
    panel.queue_warn.setValue(40)
    panel.queue_reserve.setValue(5)
    panel.save()
    s = w["ctrl"].config.settings
    assert (s.queue_warn_pct, s.queue_reserve_gb) == (40, 5)


def test_stopped_source_shows_what_waits_on_disk(world):
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    go_down(w["port"])
    feed(w, 100, 101)
    run(w)
    w["ctrl"].stop("Equipo")
    w["ctrl"].wait()
    panel = SourcesPanel(w["ctrl"])
    panel.sources.setCurrentRow(0)
    assert "Datos en cola: 2 filas" in panel.sources.item(0).text()
    tx = tx_panel(w)
    assert tx.dest_table.item(0, queue_col(tx)).text().startswith("2 filas · ")


def test_rejection_bar_offers_set_aside_on_data_error(world):
    w = world
    panel = tx_panel(w)
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    w["port"].fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    feed(w, 100, 101)
    run(w, 3)
    # Sin elegir fila y desde la pestaña Canales: la barra se ve igual.
    assert panel.tabs.currentIndex() == 0
    assert panel.rejection_bar.isVisibleTo(panel) and "-1056" in panel.rejection_text.text()
    panel.set_aside_btn.click()
    run(w, 2)
    assert not panel.rejection_bar.isVisibleTo(panel)


def test_removing_a_destination_with_queued_rows_asks_and_discards_on_save(world, monkeypatch):
    from features.wits0_ingestion.presentation.sources_panel import SourceDialog
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    go_down(w["port"])
    feed(w, 100, 101)
    run(w)
    w["ctrl"].stop("Equipo")
    w["ctrl"].wait()
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
    cfg = w["ctrl"].source("Equipo")
    dlg = SourceDialog(None, ["Depth_RN"], cfg, ["Equipo"], queued=lambda d: w["ctrl"].queued("Equipo", d.name))
    dlg.destination_list.setCurrentRow(0)
    dlg._remove_destination()
    assert "2 filas en cola" in asked[0] and dlg.discarded[0].name == "Respaldo"


def test_fix_rejected_batch_in_place_and_retry(world):
    from features.error_fixes.application.fix_service import FixService
    w = world
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    w["port"].fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    feed(w, 100, 101)
    run(w, 3)
    fx = FixService(w["ctrl"])
    diagnosis, rows, mnemonics = fx.rejected_batch("Equipo", "Respaldo")
    assert diagnosis.code == -1056 and [f.id for f in diagnosis.fixes][0] == "sort_rows" and len(rows) == 2
    summary = fx.fix_rejected("Equipo", "Respaldo", "sort_rows")
    assert "reordenada" in summary
    run(w, 3)
    assert w["ctrl"].queued("Equipo") == 0  # se reintentó y salió


def test_how_to_fix_from_the_rejection_bar_and_quarantine_dialog(world):
    from features.error_fixes.application.fix_service import FixService
    from features.transmission.presentation.transmission_panel import TransmissionPanel
    w = world
    panel = TransmissionPanel(w["ctrl"], fixer=FixService(w["ctrl"]))
    panel.select("Equipo")
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    w["port"].fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    feed(w, 100, 101)
    run(w, 3)
    assert panel.fix_btn.isVisibleTo(panel)
    dlg = panel.open_fix()
    assert "orden" in dlg.view.title.text().lower()
    dlg.run_fix("sort_rows")
    assert "Corregido en la cola" in dlg.view.result.text()
    run(w, 3)
    assert w["ctrl"].queued("Equipo") == 0
    dlg.close()
    # Un segundo rechazo apartado a cuarentena se reintegra desde su diálogo.
    w["port"].fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    feed(w, 102, 103)
    run(w, 3)
    w["ctrl"].set_aside("Equipo", "Respaldo")
    panel.tabs.setCurrentIndex(1)
    panel.dest_table.selectRow(0)
    assert panel.quarantine_btn.text() == "Cuarentena (2)" and panel.quarantine_btn.isEnabled()
    q = panel.open_quarantine()
    assert q.batches.count() == 1
    q.apply("sort_rows")
    q.requeue()
    run(w, 3)
    assert q.batches.count() == 0 and w["ctrl"].queued("Equipo") == 0


def test_unit_rejection_is_fixed_by_sending_in_the_log_units(world):
    from features.error_fixes.application.fix_service import FixService
    w = world
    sent_xml = []
    original = w["port"].update_in_store
    w["port"].update_in_store = lambda t, x, o="": (sent_xml.append(x), original(t, x, o))[1]
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    run(w)
    w["port"].fail_next["update"] = WmlsResult(-452, "unidad de 'ROPA' en unitList ('min/m') no coincide con "
                                                    "logCurveInfo ('s/m')")
    feed(w, 100)
    run(w, 3)
    fx = FixService(w["ctrl"])
    diagnosis, rows, _ = fx.rejected_batch("Equipo", "Respaldo")
    assert [f.id for f in diagnosis.fixes] == ["use_log_units"]
    summary = fx.fix_rejected("Equipo", "Respaldo", "use_log_units")
    assert "ROPA" in summary and "s/m" in summary
    assert w["ctrl"].source("Equipo").destinations[0].units == {"ROPA": "s/m"}
    run(w, 3)
    assert w["ctrl"].queued("Equipo") == 0
    sent = sent_xml[-1]
    assert "s/m" in sent and "<data>100,,,300," in sent  # 5 min/m = 300 s/m
