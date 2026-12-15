"""Entrada de auditoría y resumen del XML enviado. Dominio puro."""
from dataclasses import dataclass
from xml.etree import ElementTree

from features.witsml_transmission.domain.models import ObjectType


@dataclass(frozen=True)
class AuditEntry:
    time: str            # ISO 8601 con desplazamiento local del equipo
    operation: str       # AddToStore | UpdateInStore | DeleteFromStore
    object_type: str
    uid_well: str
    uid_wellbore: str
    uid: str
    code: int            # resultado WMLS; 0 si no hubo respuesta (red, timeout)
    message: str
    detail: str          # filas, estaciones, curva borrada…
    duration_ms: int
    server: str

    @property
    def ok(self) -> bool:
        return self.code > 0


@dataclass(frozen=True)
class XmlSummary:
    uid_well: str = ""
    uid_wellbore: str = ""
    uid: str = ""
    detail: str = ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def summarize_xml(object_type: ObjectType, xml: str) -> XmlSummary:
    """UIDs del primer objeto y qué contiene (filas, estaciones, intervalos o la parte borrada)."""
    try:
        root = ElementTree.fromstring(xml.encode("utf-8"))
    except ElementTree.ParseError:
        return XmlSummary(detail="XML no legible")
    obj = next((e for e in root if _local(e.tag) == object_type.value), None)
    if obj is None:
        return XmlSummary()
    tags = [_local(e.tag) for e in obj.iter()]
    detail = ""
    if "data" in tags:
        detail = _count(tags.count("data"), "fila", "filas")
    elif "trajectoryStation" in tags:
        detail = _count(tags.count("trajectoryStation"), "estación", "estaciones")
    elif "geologyInterval" in tags:
        detail = _count(tags.count("geologyInterval"), "intervalo", "intervalos")
    elif "logCurveInfo" in tags and object_type == ObjectType.LOG and "indexType" not in tags:
        curve = next(e for e in obj.iter() if _local(e.tag) == "logCurveInfo")
        detail = f"curva {curve.get('uid', '')}"
    return XmlSummary(obj.get("uidWell", ""), obj.get("uidWellbore", ""), obj.get("uid", ""), detail)
