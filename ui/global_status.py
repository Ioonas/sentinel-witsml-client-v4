"""Estado global visible en la barra inferior: semáforos WITS0 y WMLS, tramas por segundo, último dato
y backpressure. La lógica es pura (sin Qt) para probarla sin ventana; `StatusIndicators` solo la muestra.
"""
import socket
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

SILENT_S = 10.0       # sin tramas durante más de esto: «Sin datos»
ACCUMULATING_S = 10.0  # la cola crece durante esta ventana: «Acumulando»
WITSML_VERSION = "1.4.1.1"
PAUSED_STATES = frozenset({"waiting", "auth", "data_error"})  # destinos en espera por error


def wits0_state(running: int, last_age: Optional[float], recent_error: bool) -> str:
    if recent_error:
        return "Error"
    if running == 0:
        return "Detenida"
    if last_age is None or last_age > SILENT_S:
        return "Sin datos"
    return "Recibiendo"


def wmls_state(connected: bool, error: bool) -> str:
    if error:
        return "Error"
    return "Conectado" if connected else "Sin conexión"


def frames_per_second(metrics: Iterable[Optional[dict]]) -> float:
    return round(sum(m.get("fps", 0.0) for m in metrics if m), 1)


def last_text(age: Optional[float]) -> str:
    if age is None:
        return "sin datos"
    return f"último hace {age:.1f} s".replace(".", ",")


def backpressure(states: Sequence[str], history: List[Tuple[float, int]], now: float) -> str:
    """Pausado por error gana a Acumulando. Acumulando: la cola no baja durante la ventana completa y
    termina por encima de donde empezó; hace falta una muestra anterior a la ventana para compararla."""
    if any(s in PAUSED_STATES for s in states):
        return "Pausado por error"
    start = now - ACCUMULATING_S
    base = [rows for t, rows in history if t <= start]
    window = [rows for t, rows in history if t >= start]
    if base and window and window[-1] > base[-1] and all(a <= b for a, b in zip(window, window[1:])):
        return "Acumulando"
    return "Normal"


def local_ip() -> str:
    """IP de salida hacia la red local. Un UDP «conectado» no envía nada; sin red se muestra «sin red»."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "sin red"


_LEVEL = {"Recibiendo": "Success", "Conectado": "Success", "Normal": "Muted",
          "Sin datos": "Warning", "Acumulando": "Warning", "Pausado por error": "Error",
          "Error": "Error", "Detenida": "Muted", "Sin conexión": "Muted"}


@dataclass(frozen=True)
class Snapshot:
    wits0: str
    wmls: str
    rate: str
    last: str
    pressure: str


class StatusIndicators(QWidget):
    """Indicadores de estado para la barra inferior. Se actualiza con `show_state` desde el temporizador."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.wits0 = QLabel()
        self.wmls = QLabel()
        self.rate = QLabel()
        self.pressure = QLabel()
        for label in (self.wits0, self.wmls, self.rate, self.pressure):
            row.addWidget(label)
        self.theme = QLabel()
        self.ip = QLabel(local_ip())
        self.xsd = QLabel(f"WITSML {WITSML_VERSION}")
        row.addStretch(1)
        for label in (self.theme, self.ip, self.xsd):
            label.setObjectName("Muted")
            row.addWidget(label)

    def show_state(self, snap: Snapshot, theme: str) -> None:
        self._paint(self.wits0, f"● WITS0 {snap.wits0}", snap.wits0)
        self._paint(self.wmls, f"● WMLS {snap.wmls}", snap.wmls)
        self.rate.setText(f"{snap.rate} tramas/s · {snap.last}")
        self._paint(self.pressure, snap.pressure, snap.pressure)
        self.theme.setText("Tema claro" if theme == "light" else "Tema oscuro")

    def _paint(self, label: QLabel, text: str, key: str) -> None:
        label.setText(text)
        label.setObjectName(_LEVEL.get(key, "Muted"))
        label.style().unpolish(label)
        label.style().polish(label)
