"""
Transportes WITS0: TCP cliente, TCP servidor, UDP y serie. Cada uno corre en un
hilo propio y entrega bytes crudos; el ensamblado de tramas es del dominio.

Estados que publican: connecting, connected, listening, reconnecting, error, stopped.
"""
import socket
import threading
from typing import Callable, Optional

from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

OnBytes = Callable[[bytes], None]
OnStatus = Callable[[str, str], None]
_POLL = 0.5  # segundos: cada cuánto se revisa la orden de detenerse


class _Transport:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._on_bytes: OnBytes = lambda b: None
        self._on_status: OnStatus = lambda s, d: None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, on_bytes: OnBytes, on_status: OnStatus) -> None:
        if self.is_running:
            return
        self._on_bytes, self._on_status = on_bytes, on_status
        self._stop.clear()
        self._thread = threading.Thread(target=self._guarded, daemon=True, name=type(self).__name__)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._close()
        if self._thread:
            self._thread.join(timeout)

    def _guarded(self) -> None:
        try:
            self._run()
        except Exception as exc:  # un fallo inesperado se informa, no mata la app
            self._on_status("error", str(exc))
        finally:
            self._close()
            self._on_status("stopped", "")

    def _run(self) -> None:  # pragma: no cover - lo definen las subclases
        raise NotImplementedError

    def _close(self) -> None:
        pass

    def _pump(self, sock: socket.socket) -> None:
        """Lee hasta que se cierre la conexión o se pida detener."""
        sock.settimeout(_POLL)
        while not self._stop.is_set():
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            self._on_bytes(data)


class TcpClientTransport(_Transport):
    """Se conecta al equipo y reconecta solo si la conexión se cae o es rechazada."""

    def __init__(self, host: str, port: int, reconnect_seconds: float = 3.0) -> None:
        super().__init__()
        self.host, self.port, self.reconnect = host, port, reconnect_seconds
        self._sock: Optional[socket.socket] = None

    def _run(self) -> None:
        while not self._stop.is_set():
            self._on_status("connecting", f"{self.host}:{self.port}")
            try:
                self._sock = socket.create_connection((self.host, self.port), timeout=5)
            except OSError as exc:
                self._on_status("reconnecting", str(exc))
                self._stop.wait(self.reconnect)
                continue
            self._on_status("connected", f"{self.host}:{self.port}")
            self._pump(self._sock)
            self._close()
            if not self._stop.is_set():
                self._on_status("reconnecting", "el equipo cerró la conexión")
                self._stop.wait(self.reconnect)

    def _close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


class TcpServerTransport(_Transport):
    """Espera a que el equipo se conecte; atiende un emisor a la vez."""

    def __init__(self, bind_host: str, port: int) -> None:
        super().__init__()
        self.bind_host, self.port = bind_host, port
        self._server: Optional[socket.socket] = None
        self._conn: Optional[socket.socket] = None

    def _run(self) -> None:
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind((self.bind_host, self.port))
        self._server.listen(1)
        self._server.settimeout(_POLL)
        self._on_status("listening", f"{self.bind_host}:{self.port}")
        while not self._stop.is_set():
            try:
                self._conn, addr = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self._on_status("connected", f"{addr[0]}:{addr[1]}")
            self._pump(self._conn)
            self._conn.close()
            self._conn = None
            if not self._stop.is_set():
                self._on_status("listening", "el equipo se desconectó; esperando de nuevo")

    def _close(self) -> None:
        for s in (self._conn, self._server):
            if s:
                try:
                    s.close()
                except OSError:
                    pass
        self._conn = self._server = None


class UdpTransport(_Transport):
    def __init__(self, bind_host: str, port: int) -> None:
        super().__init__()
        self.bind_host, self.port = bind_host, port
        self._sock: Optional[socket.socket] = None

    def _run(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((self.bind_host, self.port))
        self._sock.settimeout(_POLL)
        self._on_status("listening", f"{self.bind_host}:{self.port}")
        while not self._stop.is_set():
            try:
                data, _ = self._sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            self._on_bytes(data)

    def _close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


class SerialTransport(_Transport):
    """Puerto serie con pyserial (dependencia opcional). Si el puerto no abre o se desconecta, reintenta."""

    def __init__(self, config: SourceConfig, reconnect_seconds: float = 3.0) -> None:
        super().__init__()
        self.config, self.reconnect = config, reconnect_seconds
        self._port = None

    def _run(self) -> None:
        try:
            import serial  # type: ignore
        except ImportError:
            self._on_status("error", "Falta el paquete pyserial para usar puertos serie.")
            return
        c = self.config
        label = f"{c.serial_port} {c.baudrate} {c.bytesize}{c.parity}{c.stopbits}"
        while not self._stop.is_set():
            self._on_status("connecting", c.serial_port)
            try:
                self._port = serial.Serial(c.serial_port, c.baudrate, bytesize=c.bytesize, parity=c.parity,
                                           stopbits=c.stopbits, timeout=_POLL)
            except OSError as exc:  # pyserial: SerialException es un OSError
                self._on_status("reconnecting", str(exc))
                self._stop.wait(self.reconnect)
                continue
            self._on_status("connected", label)
            try:
                while not self._stop.is_set():
                    data = self._port.read(4096)
                    if data:
                        self._on_bytes(data)
            except OSError as exc:
                self._on_status("reconnecting", f"el puerto se cerró: {exc}")
            finally:
                self._close()
            if not self._stop.is_set():
                self._stop.wait(self.reconnect)

    def _close(self) -> None:
        if self._port:
            try:
                self._port.close()
            except Exception:
                pass
            self._port = None


def make_transport(config: SourceConfig, reconnect_seconds: float = 3.0) -> _Transport:
    if config.kind == TransportKind.TCP_CLIENT:
        return TcpClientTransport(config.host, config.port, reconnect_seconds=reconnect_seconds)
    if config.kind == TransportKind.TCP_SERVER:
        return TcpServerTransport(config.bind_host, config.port)
    if config.kind == TransportKind.UDP:
        return UdpTransport(config.bind_host, config.port)
    return SerialTransport(config, reconnect_seconds=reconnect_seconds)
