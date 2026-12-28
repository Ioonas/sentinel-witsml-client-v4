import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.licensing import FixedGate, Module  # noqa: E402
from shared.secret_store import MemorySecretStore  # noqa: E402
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from tests.unit.fakes import FakeWmls  # noqa: E402
from tests.unit.test_pipeline import FakeTransport  # noqa: E402

BACKUP = Destination("Respaldo", use_panel_connection=False, url="https://respaldo/witsml", user="svc",
                     well="W", wellbore="B", log="L2", log_name="RT respaldo")
PRINCIPAL = Destination("Principal", well="W", wellbore="B", log="L", log_name="RT")


def server():
    p = FakeWmls()
    p.objects[ObjectType.WELL]["W"] = ("", "")
    p.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    return p


@pytest.fixture
def world(app, tmp_path):
    panel_port, backup_port = server(), server()
    opened = []

    def port_factory(url, user, pwd):
        opened.append((url, user, pwd))
        return backup_port

    wmls = WitsmlController(lambda u, n, p: panel_port)
    transports = []

    def transport_factory(cfg):
        transports.append(FakeTransport())
        return transports[-1]

    secrets = MemorySecretStore()
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), wmls, transport_factory=transport_factory,
                           port_factory=port_factory, secrets=secrets)
    MappingPanel(ctrl).create_from_service("Depth_RN", "0110")
    ctrl.save_profile_by_name("Depth_RN")
    yield dict(app=app, wmls=wmls, ctrl=ctrl, panel_port=panel_port, backup_port=backup_port, opened=opened,
               transports=transports, secrets=secrets)
    ctrl.stop_all()  # sin fuentes vivas ni trabajos pendientes al cerrar Qt
    ctrl.wait()
    wmls.wait()


def source(*destinations):
    return SourceConfig("Equipo", TransportKind.UDP, port=1153, profile_name="Depth_RN",
                        destinations=list(destinations))


def feed(w, *depths):
    for d in depths:
        w["transports"][-1].on_bytes(f"&&\r\n0110 {d}\r\n0113 5\r\n!!".encode())


def run(w, rounds=6):
    for _ in range(rounds):
        w["ctrl"].pump_all()
        spin(w["app"], w["ctrl"], w["wmls"], 5)


def test_two_destinations_receive_the_same_rows(world):
    w = world
    w["secrets"].put(BACKUP.secret_key, "clave-larga-de-prueba")
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    states = []
    w["ctrl"].send_state.connect(lambda n, s: states.append(s))
    w["ctrl"].save_source(source(PRINCIPAL, BACKUP))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100, 101)
    run(w)
    assert "L" in w["panel_port"].objects[ObjectType.LOG]
    assert "L2" in w["backup_port"].objects[ObjectType.LOG]
    assert w["opened"] == [("https://respaldo/witsml", "svc", "clave-larga-de-prueba")]
    last = {d["name"]: d for d in states[-1]["destinations"]}
    assert last["Principal"]["sent_rows"] == 2 and last["Respaldo"]["sent_rows"] == 2


def test_missing_password_blocks_start(world):
    w = world
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    w["ctrl"].save_source(source(BACKUP))
    w["ctrl"].start("Equipo")
    assert not w["ctrl"].is_running("Equipo")
    assert "Falta la contraseña" in errors[0] and "svc @ respaldo" in errors[0]


def test_second_destination_needs_multi_server(world):
    w = world
    w["ctrl"].gate = FixedGate({Module.CORE})
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    w["secrets"].put(BACKUP.secret_key, "x")
    w["ctrl"].save_source(source(PRINCIPAL, BACKUP))
    w["ctrl"].start("Equipo")
    assert not w["ctrl"].is_running("Equipo") and "varios servidores" in errors[0]


def test_invalid_destination_blocks_start(world):
    w = world
    errors = []
    w["ctrl"].error.connect(lambda n, m: errors.append(m))
    w["ctrl"].save_source(source(Destination("Malo", well="W", wellbore="B", log="L", channels=["NOPE"])))
    w["ctrl"].start("Equipo")
    assert not w["ctrl"].is_running("Equipo") and "NOPE" in errors[0] and "Malo" in errors[0]


def test_panel_disconnected_waits_while_backup_keeps_sending(world):
    w = world
    w["secrets"].put(BACKUP.secret_key, "x")
    states = []
    w["ctrl"].send_state.connect(lambda n, s: states.append(s))
    w["ctrl"].save_source(source(PRINCIPAL, BACKUP))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100)
    run(w)
    last = {d["name"]: d for d in states[-1]["destinations"]}
    assert last["Respaldo"]["sent_rows"] == 1
    assert last["Principal"]["state"] == "waiting" and last["Principal"]["pending"] == 1
    assert "panel" in last["Principal"]["message"].lower()


def test_retry_destination_resumes_after_rejection(world):
    w = world
    w["secrets"].put(BACKUP.secret_key, "x")
    from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError

    def denied(*a, **k):
        raise WmlsHttpError(401, "credenciales rechazadas")
    original, w["backup_port"].get_from_store = w["backup_port"].get_from_store, denied
    states = []
    w["ctrl"].send_state.connect(lambda n, s: states.append(s))
    w["ctrl"].save_source(source(BACKUP))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100)
    run(w)
    assert states[-1]["destinations"][0]["state"] == "auth"
    w["backup_port"].get_from_store = original
    w["ctrl"].set_password(BACKUP, "nueva", remember=False)
    w["ctrl"].retry_destination("Equipo", "Respaldo")
    run(w)
    assert states[-1]["destinations"][0]["state"] == "ready" and states[-1]["destinations"][0]["sent_rows"] == 1
    assert w["opened"][-1][2] == "nueva"


class _Audit:
    def __init__(self):
        self.entries = []

    def append(self, e):
        self.entries.append(e)


def test_rejected_credentials_are_audited_once_and_the_recovery_too(world):
    w = world
    w["ctrl"].audit = audit = _Audit()
    w["secrets"].put(BACKUP.secret_key, "x")
    from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError

    def denied(*a, **k):
        raise WmlsHttpError(401, "credenciales rechazadas")
    original, w["backup_port"].get_from_store = w["backup_port"].get_from_store, denied
    w["ctrl"].save_source(source(BACKUP))
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100)
    run(w)
    w["ctrl"].retry_destination("Equipo", "Respaldo")   # vuelve a fallar: no se repite la entrada
    run(w)
    auth = [e for e in audit.entries if e.operation == "AuthRejected"]
    assert len(auth) == 1
    assert auth[0].uid == "Equipo › Respaldo" and auth[0].server == BACKUP.url and auth[0].http_status == 401
    assert "svc" in auth[0].detail and auth[0].code < 0
    w["backup_port"].get_from_store = original
    w["ctrl"].set_password(BACKUP, "nueva", remember=False)
    w["ctrl"].retry_destination("Equipo", "Respaldo")
    run(w)
    assert [e.operation for e in audit.entries if e.operation.startswith("Auth")] == ["AuthRejected", "AuthAccepted"]


# ---- interfaz ------------------------------------------------------------------

from features.wits0_ingestion.presentation.destination_dialog import DestinationDialog  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourceDialog, SourcesPanel  # noqa: E402


def profile_of(w):
    return w["ctrl"].profile("Depth_RN")


def test_destination_dialog_panel_connection(world):
    dlg = DestinationDialog(None, profile_of(world))
    assert dlg.panel_radio.isChecked() and not dlg.url.isVisibleTo(dlg)
    assert not dlg.save_button().isEnabled()
    dlg.name.setText("Principal")
    dlg.well.setText("W"); dlg.wellbore.setText("B"); dlg.log.setText("L")
    assert dlg.save_button().isEnabled()
    assert dlg.destination() == Destination("Principal", True, well="W", wellbore="B", log="L")


def test_destination_dialog_other_server_and_channels(world):
    dlg = DestinationDialog(None, profile_of(world), existing_names=["Principal"])
    dlg.other_radio.setChecked(True)
    dlg.name.setText("Principal")
    assert "Ya existe" in dlg.errors.text()
    dlg.name.setText("Respaldo")
    dlg.url.setText("https://respaldo/witsml"); dlg.user.setText("svc")
    dlg.well.setText("W"); dlg.wellbore.setText("B"); dlg.log.setText("L2")
    assert "contraseña" in dlg.errors.text().lower()
    dlg.password.setText("clave")
    dlg.some_channels.setChecked(True)
    assert dlg.channel_list.count() == len(profile_of(world).active())
    assert not dlg.save_button().isEnabled()  # «Solo estos» sin ninguno marcado
    dlg.channel_list.item(0).setCheckState(Qt.CheckState.Checked)
    dlg.depth_offset.setValue(2.5)
    assert dlg.save_button().isEnabled(), dlg.errors.text()
    d = dlg.destination()
    assert (d.use_panel_connection, d.url, d.channels, d.depth_offset) == \
        (False, "https://respaldo/witsml", [dlg.channel_list.item(0).text().split()[0]], 2.5)
    assert dlg.password_text() == "clave" and dlg.remember.isChecked()


def test_destination_dialog_known_password_is_optional(world):
    dlg = DestinationDialog(None, profile_of(world), destination=BACKUP, has_password=True)
    assert dlg.other_radio.isChecked() and "guardada" in dlg.password.placeholderText()
    assert dlg.save_button().isEnabled(), dlg.errors.text()
    assert dlg.password_text() is None


def test_source_dialog_lists_destinations(world):
    w = world
    dlg = SourceDialog(None, ["Depth_RN"], profile_lookup=w["ctrl"].profile)
    dlg.name.setText("Equipo")
    dlg.profile.setCurrentIndex(dlg.profile.findData("Depth_RN"))
    assert "destino" in dlg.errors.text().lower()
    dlg.add_destination(PRINCIPAL)
    dlg.add_destination(BACKUP)
    assert dlg.destination_list.count() == 2 and "L2" in dlg.destination_list.item(1).text()
    assert dlg.save_button().isEnabled(), dlg.errors.text()
    assert [d.name for d in dlg.config().destinations] == ["Principal", "Respaldo"]
    dlg.profile.setCurrentIndex(0)  # solo monitorear
    assert not dlg.destinations_box.isVisibleTo(dlg) and dlg.config().destinations == []


def test_source_dialog_second_destination_needs_module(world):
    dlg = SourceDialog(None, ["Depth_RN"], gate=FixedGate({Module.CORE}), profile_lookup=world["ctrl"].profile)
    dlg.profile.setCurrentIndex(dlg.profile.findData("Depth_RN"))
    dlg.add_destination(PRINCIPAL)
    assert not dlg.add_dest_btn.isEnabled() and "varios servidores" in dlg.add_dest_btn.toolTip()


def test_panel_shows_one_row_per_destination_and_retries(world):
    w = world
    w["secrets"].put(BACKUP.secret_key, "x")
    w["ctrl"].save_source(source(PRINCIPAL, BACKUP))
    from features.transmission.presentation.transmission_panel import DEST_COLUMNS, TransmissionPanel
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    assert panel.dest_table.rowCount() == 2
    assert panel.dest_table.item(1, DEST_COLUMNS.index("Servidor")).text() == "● respaldo"  # catálogo (host) con su estado en línea
    panel.start_btn.click()
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100)
    run(w)
    w["app"].processEvents()
    states = [panel.dest_table.item(r, 1).text() for r in range(2)]
    assert states[0].startswith("Esperando") and states[1].startswith("Enviando") or states[1] == "Al día"
    called = []
    w["ctrl"].retry_destination = lambda s, d: called.append((s, d))
    panel.dest_table.selectRow(0)
    panel.retry_btn.click()
    assert called == [("Equipo", "Principal")]


def test_destination_test_reports_what_it_found(world):
    w = world
    results = []
    w["ctrl"].test_destination(BACKUP, "clave", lambda ok, msg: results.append((ok, msg)))
    spin(w["app"], w["ctrl"], w["wmls"])
    assert results[-1][0] and "se creará" in results[-1][1]
    assert w["opened"][-1] == ("https://respaldo/witsml", "svc", "clave")
    missing = Destination("X", well="NOPE", wellbore="B", log="L")
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["ctrl"].test_destination(missing, None, lambda ok, msg: results.append((ok, msg)))
    spin(w["app"], w["ctrl"], w["wmls"])
    assert not results[-1][0] and "NOPE" in results[-1][1]


def test_rows_not_sent_are_visible_and_audited_on_stop(world):
    from dataclasses import replace
    from features.transmission.presentation.transmission_panel import TransmissionPanel
    w = world
    w["ctrl"].audit = audit = _Audit()
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["ctrl"].save_source(source(replace(PRINCIPAL, review_log=False)))
    p = TransmissionPanel(w["ctrl"])
    p.select("Equipo")
    p.tabs.setCurrentIndex(1)
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100, 101, 99, 98)                                   # repaso: 99 y 98 no avanzan
    w["transports"][-1].on_bytes(b"&&\r\n0113 5\r\n!!")         # sin índice
    run(w)
    from features.transmission.presentation.transmission_panel import DEST_COLUMNS
    assert p.dest_table.item(0, DEST_COLUMNS.index("Enviadas")).text() == "2"
    assert p.dest_table.item(0, DEST_COLUMNS.index("Sin enviar")).text() == "3"
    cell = p.dest_table.item(0, DEST_COLUMNS.index("Sin enviar"))
    assert "2 por repaso" in cell.toolTip() and "1 sin índice" in cell.toolTip()
    w["ctrl"].stop("Equipo")
    w["ctrl"].wait()
    notes = [e for e in audit.entries if e.operation == "RowsNotSent"]
    assert len(notes) == 1 and "2 por repaso" in notes[0].detail and notes[0].uid == "Equipo › Principal"


def test_out_of_order_rows_go_to_the_review_log(world):
    from features.transmission.presentation.transmission_panel import TransmissionPanel
    w = world
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], w["ctrl"], w["wmls"])
    w["ctrl"].save_source(source(PRINCIPAL))
    p = TransmissionPanel(w["ctrl"])
    p.select("Equipo")
    w["ctrl"].start("Equipo")
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100, 101)
    run(w)
    import time
    time.sleep(0.002)
    feed(w, 99)                                                 # repaso
    run(w)
    assert "L-repaso" in w["panel_port"].objects[ObjectType.LOG]
    assert p.dest_table.item(0, 2).text() == "2"
    assert p.dest_table.item(0, 3).text() == "1"
    assert "log de repaso L-repaso" in p.dest_table.item(0, 3).toolTip()
