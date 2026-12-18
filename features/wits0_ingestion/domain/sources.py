"""Configuración de una fuente WITS0. Dominio puro."""
from dataclasses import dataclass, field
from enum import Enum
from typing import List

from features.channel_mapping.domain.routing import ChannelRoute
from features.wits0_ingestion.domain.destinations import Destination

BAUD_RATES = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)


class TransportKind(str, Enum):
    TCP_CLIENT = "tcp_client"   # el cliente se conecta al equipo que transmite
    TCP_SERVER = "tcp_server"   # el equipo se conecta al cliente
    UDP = "udp"
    SERIAL = "serial"


TRANSPORT_LABELS = {
    TransportKind.TCP_CLIENT: "TCP (conectarse al equipo)",
    TransportKind.TCP_SERVER: "TCP (esperar al equipo)",
    TransportKind.UDP: "UDP",
    TransportKind.SERIAL: "Serie (RS-232/USB)",
}


@dataclass
class SourceConfig:
    name: str
    kind: TransportKind
    host: str = "127.0.0.1"
    port: int = 1153
    bind_host: str = "0.0.0.0"
    serial_port: str = ""
    baudrate: int = 9600
    auto_baud: bool = False  # detectar velocidad y formato al iniciar (se recuerda lo último detectado)
    parity: str = "N"
    bytesize: int = 8
    stopbits: int = 1
    # Destino: perfil de mapeo y log del DataStore que recibe los datos.
    profile_name: str = ""
    target_well: str = ""
    target_wellbore: str = ""
    target_log: str = ""
    target_log_name: str = ""
    # Envíos: uno o varios logs, cada uno con su servidor. Reemplaza a target_* (se migra al cargar).
    destinations: List[Destination] = field(default_factory=list)
    # Canales que transmite la fuente (módulo Transmisión); vacía: todos los del perfil.
    channels: List[str] = field(default_factory=list)
    # Re-enrutamiento físico: canales del perfil que este equipo manda por otro código.
    routes: List[ChannelRoute] = field(default_factory=list)
    # Reanudar: si estaba transmitiendo al cerrar la app (no detenida a mano), arranca sola al abrir.
    resume_on_open: bool = True
    was_running: bool = False

    def physical(self, code: str) -> str:
        """Código de la trama del que se lee el código del perfil (el mismo si no está re-enrutado)."""
        return next((r.physical for r in self.routes if r.code == code), code)

    def __post_init__(self) -> None:
        if not self.destinations and self.target_log:
            # Configuración anterior a los varios destinos: un solo log con la conexión del panel.
            self.destinations = [Destination("Principal", True, well=self.target_well, wellbore=self.target_wellbore,
                                             log=self.target_log, log_name=self.target_log_name)]

    def errors(self) -> List[str]:
        errors = []
        if not self.name.strip():
            errors.append("La fuente necesita un nombre.")
        if self.kind == TransportKind.SERIAL:
            if not self.serial_port.strip():
                errors.append("Indica el puerto serie (por ejemplo COM3).")
            if self.baudrate not in BAUD_RATES:
                errors.append(f"Velocidad {self.baudrate} no admitida ({', '.join(map(str, BAUD_RATES))}).")
            if self.parity not in ("N", "E", "O") or self.bytesize not in (7, 8) or self.stopbits not in (1, 2):
                errors.append("Paridad N/E/O, 7 u 8 bits de datos y 1 o 2 bits de parada.")
        else:
            if not 1 <= int(self.port) <= 65535:
                errors.append("El puerto debe estar entre 1 y 65535.")
            if self.kind == TransportKind.TCP_CLIENT and not self.host.strip():
                errors.append("Indica la dirección del equipo que transmite.")
        return errors
