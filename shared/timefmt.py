"""Fechas en la zona horaria local del equipo (decisión de proyecto)."""
import re
from datetime import datetime, timezone
from typing import Optional

_OFFSET = re.compile(r"^([+-])(\d{2}):(\d{2})$")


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


def parse_offset_minutes(text: Optional[str]) -> Optional[int]:
    """Minutos respecto de UTC ("-06:00" -> -360, "Z" -> 0). None si no cumple el esquema WITSML."""
    if not text:
        return None
    text = text.strip()
    if text == "Z":
        return 0
    match = _OFFSET.match(text)
    if not match:
        return None
    sign, hours, minutes = match.group(1), int(match.group(2)), int(match.group(3))
    if hours > 23 or minutes > 59:  # el esquema WITSML (abstractTimeZone) admite 00-23 y 00-59
        return None
    total = hours * 60 + minutes
    return -total if sign == "-" else total
