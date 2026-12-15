"""
Puertos serie: listar los disponibles y detectar velocidad y formato de una fuente WITS0.

La detección abre el puerto con cada combinación común, lee un momento y se queda con
la primera que produce tramas &&…!!. La apertura y la lectura son inyectables para
probar sin hardware; por omisión usan pyserial (dependencia opcional).
"""
import time
from dataclasses import dataclass
from typing import Callable, List, Optional

from features.wits0_ingestion.domain.link_check import LinkReport, link_report

# (velocidad, bits de datos, paridad, bits de parada): primero lo más habitual en equipos WITS.
CANDIDATES = [(9600, 8, "N", 1), (19200, 8, "N", 1), (4800, 8, "N", 1), (38400, 8, "N", 1),
              (9600, 7, "E", 1), (2400, 8, "N", 1), (57600, 8, "N", 1), (115200, 8, "N", 1)]


class SerialUnavailable(RuntimeError):
    """Falta pyserial: no se pueden listar ni abrir puertos serie."""


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str = ""


@dataclass(frozen=True)
class SerialGuess:
    baudrate: int
    bytesize: int
    parity: str
    stopbits: int
    report: LinkReport


def _default_lister():
    from serial.tools import list_ports  # type: ignore
    return list_ports.comports()


def serial_ports(lister: Optional[Callable[[], list]] = None) -> List[PortInfo]:
    try:
        found = (lister or _default_lister)()
    except ImportError as exc:
        raise SerialUnavailable("Falta el paquete pyserial para usar puertos serie (pip install pyserial).") from exc
    return sorted((PortInfo(p.device, getattr(p, "description", "") or "") for p in found),
                  key=lambda p: p.device)


def _default_opener(port: str, baudrate: int, bytesize: int, parity: str, stopbits: int):
    try:
        import serial  # type: ignore
    except ImportError as exc:
        raise SerialUnavailable("Falta el paquete pyserial para usar puertos serie (pip install pyserial).") from exc
    return serial.Serial(port, baudrate, bytesize=bytesize, parity=parity, stopbits=stopbits, timeout=0.2)


def detect_serial(port: str, opener: Optional[Callable] = None, seconds_per_try: float = 1.5,
                  candidates=CANDIDATES) -> Optional[SerialGuess]:
    """Primera combinación que produce tramas WITS0, o None. Cierra el puerto en cada intento."""
    opener = opener or _default_opener
    for baud, bits, parity, stop in candidates:
        handle = opener(port, baud, bits, parity, stop)
        chunks: List[bytes] = []
        try:
            deadline = time.monotonic() + seconds_per_try
            while time.monotonic() < deadline:
                data = handle.read(4096)
                if data:
                    chunks.append(data)
                else:
                    time.sleep(0.01)
                if b"!!" in b"".join(chunks[-3:]) and link_report(chunks, seconds_per_try).frames >= 2:
                    break
        finally:
            handle.close()
        report = link_report(chunks, seconds_per_try)
        if report.frames:
            return SerialGuess(baud, bits, parity, stop, report)
    return None
