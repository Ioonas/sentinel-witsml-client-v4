"""Fechas en la zona horaria local del equipo (decisión de proyecto)."""
from datetime import datetime, timezone


def local_offset() -> str:
    """Desplazamiento local con formato WITSML de timeZone, por ejemplo '-06:00'."""
    offset = datetime.now().astimezone().utcoffset()
    minutes = int(offset.total_seconds() // 60) if offset else 0
    sign = "-" if minutes < 0 else "+"
    minutes = abs(minutes)
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def to_local(iso: str) -> str:
    """Convierte un instante ISO 8601 (p. ej. dTimLastChange) a hora local legible."""
    if not iso:
        return ""
    try:
        value = datetime.fromisoformat(iso.strip().replace("Z", "+00:00"))
    except ValueError:
        return iso
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    local = value.astimezone()
    return f"{local:%Y-%m-%d %H:%M:%S} (UTC{local_offset_of(local)})"


def local_offset_of(value: datetime) -> str:
    offset = value.utcoffset()
    minutes = int(offset.total_seconds() // 60) if offset else 0
    sign = "-" if minutes < 0 else "+"
    return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"
