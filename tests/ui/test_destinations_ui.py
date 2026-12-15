import pytest

pytest.importorskip("PySide6")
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
    return dict(app=app, wmls=wmls, ctrl=ctrl, panel_port=panel_port, backup_port=backup_port, opened=opened,
                transports=transports, secrets=secrets)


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
