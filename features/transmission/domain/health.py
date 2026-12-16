"""Estado en línea de un servidor de destino (resultado de un GetVersion). Dominio puro."""
from dataclasses import dataclass
from typing import Optional

ONLINE, OFFLINE, AUTH, BUSY, NO_PASSWORD, UNKNOWN = "online", "offline", "auth", "busy", "no_password", "unknown"

LABELS = {ONLINE: "En línea", OFFLINE: "Sin conexión", AUTH: "Contraseña rechazada", BUSY: "Servidor ocupado",
          NO_PASSWORD: "Falta la contraseña", UNKNOWN: "Sin comprobar"}
COLORS = {ONLINE: "success_text", OFFLINE: "danger_text", AUTH: "danger_text", BUSY: "warning_text",
          NO_PASSWORD: "warning_text", UNKNOWN: "text_secondary"}


@dataclass(frozen=True)
class ServerHealth:
    state: str
    latency_ms: Optional[int] = None
    message: str = ""
    checked_at: str = ""  # HH:MM:SS local

    def label(self) -> str:
        text = LABELS.get(self.state, self.state)
        return f"{text} · {self.latency_ms} ms" if self.state == ONLINE and self.latency_ms is not None else text


def classify(exc: Exception) -> str:
    status = getattr(exc, "status", None)
    if status in (401, 403):
        return AUTH
    if status in (429, 503):
        return BUSY
    return OFFLINE
