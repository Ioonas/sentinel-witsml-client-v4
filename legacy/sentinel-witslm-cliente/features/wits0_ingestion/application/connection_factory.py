"""
features/wits0_ingestion/application/connection_factory.py
Normaliza datos de formulario o de SQLite hacia la entidad de dominio ConnectionConfig.
Evita duplicar la interpretación de tipos heredados, puertos COM y paridad.
"""
from typing import Any, Dict, Optional

from features.wits0_ingestion.domain.models import ConnectionConfig, TransportType


def safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_transport_type(raw_type: Any) -> TransportType:
    text = str(raw_type or "").strip().lower()
    if any(token in text for token in ("serial", "rs-232", "rs232", "com")):
        return TransportType.SERIAL
    if "servidor" in text or "server" in text:
        return TransportType.TCP_SERVER
    if "udp" in text or "datagram" in text:
        return TransportType.UDP
    if "cliente" in text or "client" in text or "tcp" in text:
        return TransportType.TCP_CLIENT
    try:
        return TransportType(str(raw_type))
    except (ValueError, TypeError):
        return TransportType.TCP_CLIENT


def normalize_parity(raw_parity: Any) -> str:
    parity = str(raw_parity or "N").strip().upper()
    labels = {"NONE": "N", "EVEN": "E", "ODD": "O", "MARK": "M", "SPACE": "S"}
    parity = labels.get(parity, parity)
    return parity if parity in {"N", "E", "O", "M", "S"} else "N"


def normalize_bytesize(raw_bytesize: Any) -> int:
    """Normaliza los bits de datos; el formulario expone 8 y 7."""
    value = safe_int(raw_bytesize, 8)
    return value if value in (5, 6, 7, 8) else 8


def normalize_stopbits(raw_stopbits: Any) -> int:
    """Normaliza los bits de parada; el formulario expone 1 y 2."""
    value = safe_int(raw_stopbits, 1)
    return value if value in (1, 2) else 1


def build_connection_config(data: Dict[str, Any]) -> ConnectionConfig:
    """Construye ConnectionConfig desde una fila SQLite o el payload del formulario."""
    transport_type = normalize_transport_type(data.get("type") or data.get("protocol"))
    raw_port = data.get("port")
    serial_port = str(data.get("serial_port") or "").strip()

    # Compatibilidad con filas antiguas que guardaron 'COM3' en `port`.
    if not serial_port:
        try:
            int(raw_port)
        except (TypeError, ValueError):
            if raw_port is not None and str(raw_port).strip():
                serial_port = str(raw_port).strip()

    host = str(data.get("host") or "127.0.0.1").strip()
    bind_host = str(data.get("bind_host") or "").strip()
    if transport_type in (TransportType.TCP_SERVER, TransportType.UDP) and not bind_host:
        bind_host = host

    raw_id: Optional[int]
    try:
        raw_id = int(data["id"]) if data.get("id") is not None else None
    except (TypeError, ValueError):
        raw_id = None

    return ConnectionConfig(
        id=raw_id,
        name=str(data.get("name") or ""),
        transport_type=transport_type,
        host=host,
        port=safe_int(raw_port, 1153),
        bind_host=bind_host or "0.0.0.0",
        serial_port=serial_port or "COM1",
        baudrate=safe_int(data.get("baudrate"), 9600),
        parity=normalize_parity(data.get("parity")),
        bytesize=normalize_bytesize(data.get("bytesize")),
        stopbits=normalize_stopbits(data.get("stopbits")),
        is_active=bool(data.get("is_active", 0)),
    )
