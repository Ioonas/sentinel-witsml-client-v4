from dataclasses import dataclass
from enum import Enum
from typing import Optional, Dict


class TransportType(str, Enum):
    TCP_CLIENT = "TCP/IP Cliente"
    TCP_SERVER = "TCP/IP Servidor"
    UDP = "UDP Datagrama"
    SERIAL = "Serial RS-232"


@dataclass(frozen=True)
class ConnectionConfig:
    id: Optional[int]
    name: str
    transport_type: TransportType
    host: str = "127.0.0.1"
    port: int = 1153
    bind_host: str = "0.0.0.0"
    serial_port: str = "COM1"
    baudrate: int = 9600
    parity: str = "N"
    bytesize: int = 8
    stopbits: int = 1
    timeout: float = 5.0
    is_active: bool = False


@dataclass(frozen=True)
class Wits0Frame:
    connection_id: int
    raw_text: str
    parsed_channels: Dict[str, str]
    timestamp_epoch: int