import httpx
import pytest

pytest.importorskip("PySide6")
from features.transmission.presentation.transmission_panel import DEST_COLUMNS, TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError  # noqa: E402
from tests.ui.test_target_picker import settle  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def with_source(c):
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L"),
        Destination("P", well="W", wellbore="B", log="L2")]))


def check(w):
    reports = []
    w["ctrl"].health.connect(reports.append)
    w["ctrl"].check_servers(force=True)
    settle(w, lambda: reports)
    return reports[-1]


def test_catalog_server_online_with_latency_and_panel_offline(world):
    w = world
    with_source(w["ctrl"])
    report = check(w)
    assert report["rt"].state == "online" and report["rt"].latency_ms is not None
    assert report[""].state == "offline" and "panel" in report[""].message.lower()


def test_network_error_is_offline(world):
    w = world
    with_source(w["ctrl"])
    w["ctrl"]._port_factory = lambda *a: (_ for _ in ()).throw(httpx.ConnectError("sin red"))
    assert check(w)["rt"].state == "offline"


def test_auth_failure_stops_polling_until_password_changes(world):
    w = world
    with_source(w["ctrl"])
    calls = []

    def refuse(*a):
        calls.append(a)
        raise WmlsHttpError(401, "credenciales rechazadas")
    w["ctrl"]._port_factory = refuse
    assert check(w)["rt"].state == "auth"
    check(w)
    assert len(calls) == 1  # no se insiste: 5 fallos seguidos bloquean la cuenta 15 min
    w["ctrl"].set_password(RT, "nueva", remember=False)
    check(w)
    assert len(calls) == 2


def test_missing_password_does_not_call(world):
    w = world
    c = w["ctrl"]
    c.put_server(ServerConfig("otro", "https://otro/witsml", "svc"))
    c.save_source(SourceConfig("E2", TransportKind.UDP, profile_name="Depth_RN", destinations=[
        Destination("O", use_panel_connection=False, url="https://otro/witsml", user="svc", server="otro",
                    well="W", wellbore="B", log="L")]))
    assert check(w)["otro"].state == "no_password"


def test_transmission_shows_online_state(world):
    w = world
    with_source(w["ctrl"])
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    check(w)
    col = DEST_COLUMNS.index("Servidor")
    assert panel.dest_table.item(0, col).text().startswith("● rt")
    assert "En línea" in panel.dest_table.item(0, col).toolTip()
    assert "1 en línea" in panel.cards["destinos"].detail.text()
    assert "1 sin conexión" in panel.cards["destinos"].detail.text()
