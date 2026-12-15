"""
Volumen de la cola frente al espacio disponible en su disco. Dominio puro.

porcentaje = cola / (cola + libre): qué parte del espacio que la cola podría
ocupar ya ocupa. La reserva protege el disco del sistema: al alcanzarla la cola
deja de aceptar filas nuevas y conserva las más viejas.
"""
from dataclasses import dataclass

NORMAL, WARN, HIGH, CRITICAL = "normal", "aviso", "alto", "critico"
LEVEL_TEXT = {NORMAL: "Cola normal", WARN: "Cola en aviso", HIGH: "Cola alta", CRITICAL: "Cola crítica"}


@dataclass(frozen=True)
class QueueLimits:
    warn_pct: float = 50
    high_pct: float = 75
    critical_pct: float = 90
    reserve_bytes: int = 2 * 1024 ** 3


@dataclass(frozen=True)
class VolumeReport:
    level: str
    percent: float
    queue_bytes: int
    free_bytes: int
    accepting: bool


def assess(queue_bytes: int, free_bytes: int, limits: QueueLimits) -> VolumeReport:
    total = queue_bytes + free_bytes
    percent = round(100.0 * queue_bytes / total, 1) if total else 100.0
    accepting = free_bytes >= limits.reserve_bytes
    if not accepting or percent >= limits.critical_pct:
        level = CRITICAL
    elif percent >= limits.high_pct:
        level = HIGH
    elif percent >= limits.warn_pct:
        level = WARN
    else:
        level = NORMAL
    return VolumeReport(level, percent, queue_bytes, free_bytes, accepting)


def human(n: float) -> str:
    for unit, size in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= size:
            value = n / size
            return f"{value:.1f} {unit}" if value < 10 and unit == "GB" else f"{value:.0f} {unit}"
    return f"{int(n)} B"


def describe(r: VolumeReport) -> str:
    text = f"Cola: {human(r.queue_bytes)} · {r.percent:.0f} % del espacio disponible ({human(r.free_bytes)} libres)"
    return text if r.accepting else text + " · sin espacio de reserva: no se guardan filas nuevas"
