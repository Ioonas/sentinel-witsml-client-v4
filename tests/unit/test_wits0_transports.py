"""Transportes WITS0 con sockets reales en localhost."""
import socket
import threading
import time

import pytest

from features.wits0_ingestion.adapters.transports import TcpClientTransport, TcpServerTransport, UdpTransport, make_transport
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

FRAME = b"&&\r\n0110 100\r\n0113 5\r\n!!\r\n"


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class Sink:
    def __init__(self):
        self.data = b""
        self.statuses = []

    def on_bytes(self, chunk):
        self.data += chunk

    def on_status(self, state, detail):
        self.statuses.append(state)


def test_tcp_client_receives_and_reconnects():
    port = free_port()
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(1)
    sink = Sink()
    t = TcpClientTransport("127.0.0.1", port, reconnect_seconds=0.1)
    t.start(sink.on_bytes, sink.on_status)
    conn, _ = server.accept()
    conn.sendall(FRAME)
    assert wait_for(lambda: sink.data == FRAME)
    conn.close()  # el equipo de origen se cae
    conn2, _ = server.accept()  # el cliente se reconecta solo
    conn2.sendall(b"&&\r\n0110 101\r\n!!\r\n")
    assert wait_for(lambda: b"0110 101" in sink.data)
    t.stop()
    conn2.close()
    server.close()
    assert "connected" in sink.statuses and "reconnecting" in sink.statuses and sink.statuses[-1] == "stopped"


def test_tcp_server_accepts_a_sender():
    port = free_port()
    sink = Sink()
    t = TcpServerTransport("127.0.0.1", port)
    t.start(sink.on_bytes, sink.on_status)
    assert wait_for(lambda: "listening" in sink.statuses)
    with socket.create_connection(("127.0.0.1", port)) as c:
        c.sendall(FRAME)
        assert wait_for(lambda: sink.data == FRAME)
    t.stop()
    assert not t.is_running


def test_udp_receives_datagrams():
    port = free_port(socket.SOCK_DGRAM)
    sink = Sink()
    t = UdpTransport("127.0.0.1", port)
    t.start(sink.on_bytes, sink.on_status)
    assert wait_for(lambda: "listening" in sink.statuses)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
        u.sendto(FRAME, ("127.0.0.1", port))
    assert wait_for(lambda: sink.data == FRAME)
    t.stop()


def test_tcp_client_reports_refused_connection_and_keeps_trying():
    sink = Sink()
    t = TcpClientTransport("127.0.0.1", free_port(), reconnect_seconds=0.05)
    t.start(sink.on_bytes, sink.on_status)
    assert wait_for(lambda: sink.statuses.count("reconnecting") >= 2)
    t.stop()


def test_source_config_validation_and_factory():
    ok = SourceConfig("Equipo 1", TransportKind.TCP_CLIENT, host="10.0.0.5", port=1153)
    assert ok.errors() == [] and isinstance(make_transport(ok), TcpClientTransport)
    assert SourceConfig("", TransportKind.TCP_CLIENT, host="", port=0).errors()
    assert SourceConfig("S", TransportKind.SERIAL, serial_port="", baudrate=1234).errors()
    assert SourceConfig("S", TransportKind.SERIAL, serial_port="COM3", baudrate=9600).errors() == []


class _FakeSerialPort:
    """Puerto serie simulado: lee de un guion; una excepción OSError simula que se desconectó."""

    def __init__(self, script):
        self.script = list(script)
        self.closed = False

    def read(self, n):
        if not self.script:
            time.sleep(0.01)
            return b""
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self):
        self.closed = True


@pytest.fixture
def fake_serial(monkeypatch):
    """Módulo `serial` falso: cada apertura toma el siguiente guion de `ports`."""
    import sys
    import types
    ports = []
    module = types.ModuleType("serial")

    def Serial(port, baud, bytesize=8, parity="N", stopbits=1, timeout=None):
        if not ports:
            raise OSError("no hay más puertos simulados")
        return ports.pop(0)

    module.Serial = Serial
    monkeypatch.setitem(sys.modules, "serial", module)
    return ports


def _serial_config():
    return SourceConfig("Ser", TransportKind.SERIAL, serial_port="COM3", baudrate=9600, bytesize=8,
                        parity="N", stopbits=1)


def test_serial_receives_bytes(fake_serial):
    fake_serial.append(_FakeSerialPort([FRAME]))
    from features.wits0_ingestion.adapters.transports import SerialTransport
    sink = Sink()
    t = SerialTransport(_serial_config(), reconnect_seconds=0.05)
    t.start(sink.on_bytes, sink.on_status)
    assert wait_for(lambda: sink.data == FRAME)
    assert "connected" in sink.statuses
    t.stop()


def test_serial_reconnects_after_the_port_is_unplugged(fake_serial):
    fake_serial.append(_FakeSerialPort([FRAME, OSError("puerto desconectado")]))
    fake_serial.append(_FakeSerialPort([FRAME]))
    from features.wits0_ingestion.adapters.transports import SerialTransport
    sink = Sink()
    t = SerialTransport(_serial_config(), reconnect_seconds=0.05)
    t.start(sink.on_bytes, sink.on_status)
    assert wait_for(lambda: sink.data == FRAME + FRAME)
    assert sink.statuses.count("connected") == 2 and "reconnecting" in sink.statuses
    t.stop()


def test_serial_keeps_trying_while_the_port_is_missing(fake_serial):
    from features.wits0_ingestion.adapters.transports import SerialTransport
    sink = Sink()
    t = SerialTransport(_serial_config(), reconnect_seconds=0.05)
    t.start(sink.on_bytes, sink.on_status)
    assert wait_for(lambda: sink.statuses.count("reconnecting") >= 2)
    fake_serial.append(_FakeSerialPort([FRAME]))
    assert wait_for(lambda: sink.data == FRAME)
    t.stop()
