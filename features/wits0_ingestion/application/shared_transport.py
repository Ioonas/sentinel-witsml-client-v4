"""
Una sola conexión por equipo aunque varias transmisiones lo lean.

Duplicar una transmisión (otro perfil, otro destino) no abre otra conexión TCP ni otro puerto: muchos
equipos aceptan un solo cliente, y un puerto UDP o serie no se puede abrir dos veces. Las transmisiones
con el mismo punto de conexión comparten el transporte real; cada una recibe los mismos bytes y ensambla
sus propias tramas. La conexión se cierra cuando se detiene la última.
"""
import threading
from typing import Callable, Dict, List, Tuple

from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind


def endpoint_key(cfg: SourceConfig) -> Tuple:
    if cfg.kind == TransportKind.SERIAL:
        return (cfg.kind.value, cfg.serial_port.upper())
    if cfg.kind == TransportKind.TCP_CLIENT:
        return (cfg.kind.value, cfg.host.strip().lower(), cfg.port)
    return (cfg.kind.value, cfg.bind_host.strip().lower(), cfg.port)  # escucha UDP o TCP


class _Hub:
    def __init__(self, transport) -> None:
        self.transport = transport
        self.listeners: List["SharedTransport"] = []
        self.status = ("", "")

    def on_bytes(self, chunk: bytes) -> None:
        for s in list(self.listeners):
            s._on_bytes(chunk)

    def on_status(self, state: str, detail: str) -> None:
        self.status = (state, detail)
        for s in list(self.listeners):
            s._on_status(state, detail)


class SharedTransport:
    """Transporte de una transmisión; por dentro usa la conexión compartida de su punto de conexión."""

    def __init__(self, owner: "SharedTransports", cfg: SourceConfig) -> None:
        self._owner, self._cfg = owner, cfg
        self._on_bytes: Callable[[bytes], None] = lambda b: None
        self._on_status: Callable[[str, str], None] = lambda s, d: None
        self._running = False

    def start(self, on_bytes, on_status) -> None:
        self._on_bytes, self._on_status, self._running = on_bytes, on_status, True
        self._owner._attach(self)

    def stop(self) -> None:
        if self._running:
            self._running = False
            self._owner._detach(self)

    @property
    def is_running(self) -> bool:
        return self._running


class SharedTransports:
    def __init__(self, factory: Callable[[SourceConfig], object]) -> None:
        self._factory = factory
        self._hubs: Dict[Tuple, _Hub] = {}
        self._lock = threading.Lock()

    def transport(self, cfg: SourceConfig) -> SharedTransport:
        return SharedTransport(self, cfg)

    def sharing(self, cfg: SourceConfig) -> int:
        """Transmisiones que hoy usan la conexión de ese punto."""
        hub = self._hubs.get(endpoint_key(cfg))
        return len(hub.listeners) if hub else 0

    def _attach(self, s: SharedTransport) -> None:
        key = endpoint_key(s._cfg)
        with self._lock:
            hub = self._hubs.get(key)
            first = hub is None
            if first:
                hub = self._hubs[key] = _Hub(self._factory(s._cfg))
            hub.listeners.append(s)
        if first:
            hub.transport.start(hub.on_bytes, hub.on_status)
        elif hub.status[0]:
            s._on_status(*hub.status)  # el que se une ve el estado actual de la conexión

    def _detach(self, s: SharedTransport) -> None:
        key = endpoint_key(s._cfg)
        with self._lock:
            hub = self._hubs.get(key)
            if hub is None or s not in hub.listeners:
                return
            hub.listeners.remove(s)
            last = not hub.listeners
            if last:
                del self._hubs[key]
        if last:
            hub.transport.stop()
