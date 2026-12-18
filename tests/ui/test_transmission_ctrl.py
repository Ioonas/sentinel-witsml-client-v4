import dataclasses

import pytest

pytest.importorskip("PySide6")
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.secret_store import MemorySecretStore  # noqa: E402
from tests.ui.test_destinations_ui import feed, server  # noqa: E402
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from tests.unit.test_pipeline import FakeTransport  # noqa: E402

RT = ServerConfig("rt", "https://rt.sentinel.mx/witsml", "svc")


@pytest.fixture
def world(app, tmp_path):
    port = server()
    port.objects[ObjectType.WELL]["W2"] = ("", "")
    port.names.update({"W": "Pozo uno", "W2": "Pozo dos", "B": "Agujero"})
    opened = []

    def factory(url, user, pwd):
        opened.append((url, user, pwd))
        return port

    wmls = WitsmlController(lambda u, n, p: port)
    transports = []

    def transport_factory(cfg):
        transports.append(FakeTransport())
        return transports[-1]

    secrets = MemorySecretStore()
    secrets.put(RT.secret_key, "clave")
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), wmls, transport_factory=transport_factory,
                           port_factory=factory, secrets=secrets)
    MappingPanel(ctrl).create_from_service("Depth_RN", "0110")
    ctrl.save_profile_by_name("Depth_RN")
    ctrl.put_server(RT)
    w = dict(app=app, ctrl=ctrl, wmls=wmls, port=port, opened=opened, transports=transports)
    yield w
    ctrl.stop_all()
    ctrl.wait()
    wmls.wait()


def wait(w, results):
    for _ in range(50):
        spin(w["app"], w["ctrl"], w["wmls"], 2)
        if results:
            return results[0]
    raise AssertionError("sin respuesta")


def test_browse_lists_wells_wellbores_and_logs_from_a_catalog_server(world):
    w = world
    got = []
    w["ctrl"].browse("rt", "well", (), got.append)
    assert wait(w, got) == [("W", "Pozo uno"), ("W2", "Pozo dos")]
    got.clear()
    w["ctrl"].browse("rt", "wellbore", ("W",), got.append)
    assert wait(w, got) == [("B", "Agujero")]
    assert w["opened"][0] == (RT.url, RT.user, "clave")


def test_browse_reports_errors_as_text(world):
    w = world
    got = []
    w["ctrl"].browse("", "well", (), got.append)  # panel sin conectar
    assert isinstance(wait(w, got), str) and "panel" in got[0].lower()


def test_create_well_and_wellbore(world):
    w = world
    got = []
    w["ctrl"].create_well("rt", "SWC-W9", "Pozo nueve", got.append)
    assert wait(w, got) is True and "SWC-W9" in w["port"].objects[ObjectType.WELL]
    got.clear()
    w["ctrl"].create_wellbore("rt", "SWC-W9", "SWC-B9", "Agujero nueve", "Pozo nueve", got.append)
    assert wait(w, got) is True and w["port"].objects[ObjectType.WELLBORE]["SWC-B9"][0] == "SWC-W9"


def test_editing_a_server_updates_its_destinations(world):
    w = world
    c = w["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L")]))
    c.put_server(dataclasses.replace(RT, url="https://nuevo.sentinel.mx/witsml"), previous_name="rt")
    d = c.source("Equipo").destinations[0]
    assert (d.url, d.server) == ("https://nuevo.sentinel.mx/witsml", "rt")
    c.put_server(dataclasses.replace(RT, name="rt-principal", url="https://nuevo.sentinel.mx/witsml"),
                 previous_name="rt")
    assert c.source("Equipo").destinations[0].server == "rt-principal"


def test_deleting_a_server_in_use_names_its_destinations(world):
    w = world
    c = w["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L")]))
    with pytest.raises(ValueError, match="Equipo › R"):
        c.delete_server("rt")
    c.save_source(dataclasses.replace(c.source("Equipo"), destinations=[]))
    c.delete_server("rt")
    assert c.servers == []


def test_transmission_channels_limit_what_is_sent(world):
    w = world
    c = w["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L")]))
    profile = c.profile("Depth_RN")
    first = profile.active()[0].mnemonic
    c.set_channels("Equipo", [first])
    assert c.source("Equipo").channels == [first]
    c.start("Equipo")
    spin(w["app"], c, w["wmls"])
    feeder = c._pipelines["Equipo"].senders[0].feeder
    assert feeder.profile.mnemonics() == [profile.index_mnemonic, first]


def test_profile_is_locked_only_while_sending_and_channels_save_while_running(world):
    # Decisión del usuario (2026-12-17): los cambios de perfil se bloquean durante la transmisión.
    # (2026-12-18) Recibir primero: una fuente que solo recibe y graba sí puede tomar su perfil.
    w = world
    c = w["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP))
    c.start("Equipo")
    spin(w["app"], c, w["wmls"])
    c.set_profile("Equipo", "Depth_RN")
    assert c.source("Equipo").profile_name == "Depth_RN"
    c.set_destinations("Equipo", [Destination("Principal", well="W", wellbore="B", log="L", log_name="RT")])
    w["wmls"].connect_to("https://panel", "u", "p")
    spin(w["app"], c, w["wmls"])
    assert c.transmit("Equipo")
    with pytest.raises(ValueError, match="Detén"):
        c.set_profile("Equipo", "")
    assert c.set_channels("Equipo", ["ROPA"]) is True  # True: aplica al reiniciar la fuente
