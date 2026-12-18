"""Dos transmisiones del mismo equipo comparten una sola conexión."""
from features.wits0_ingestion.application.shared_transport import SharedTransports, endpoint_key
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
from tests.unit.test_pipeline import FakeTransport


def tcp(name, port=5000):
    return SourceConfig(name, TransportKind.TCP_CLIENT, host="10.20.0.12", port=port)


def test_same_endpoint_opens_one_connection_and_both_receive():
    made = []
    hub = SharedTransports(lambda cfg: (made.append(FakeTransport()), made[-1])[1])
    a, b = hub.transport(tcp("Equipo 12")), hub.transport(tcp("Equipo 12 · Lodos"))
    got_a, got_b, status_b = [], [], []
    a.start(got_a.append, lambda s, d: None)
    b.start(got_b.append, lambda s, d: status_b.append(s))
    assert len(made) == 1 and status_b == ["connected"]   # el segundo hereda el estado actual
    made[0].on_bytes(b"&&")
    assert got_a == got_b == [b"&&"]
    assert hub.sharing(tcp("x")) == 2


def test_connection_closes_when_the_last_one_stops():
    made = []
    hub = SharedTransports(lambda cfg: (made.append(FakeTransport()), made[-1])[1])
    a, b = hub.transport(tcp("A")), hub.transport(tcp("B"))
    a.start(lambda c: None, lambda s, d: None)
    b.start(lambda c: None, lambda s, d: None)
    a.stop()
    assert not made[0].stopped and a.is_running is False and b.is_running
    b.stop()
    assert made[0].stopped
    c = hub.transport(tcp("C"))
    c.start(lambda c: None, lambda s, d: None)
    assert len(made) == 2                                 # nueva conexión


def test_different_endpoints_do_not_share():
    made = []
    hub = SharedTransports(lambda cfg: (made.append(FakeTransport()), made[-1])[1])
    for cfg in (tcp("A", 5000), tcp("B", 5001), SourceConfig("C", TransportKind.UDP, port=5000)):
        hub.transport(cfg).start(lambda c: None, lambda s, d: None)
    assert len(made) == 3
    assert endpoint_key(tcp("A")) != endpoint_key(SourceConfig("C", TransportKind.UDP, port=5000))
