"""Entrada de auditoría y resumen del XML enviado. Dominio puro."""
import re
from dataclasses import dataclass
from typing import Tuple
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
    # Fase 5: datos para identificar la operación sin guardar su XML.
    id: str = ""                # clave del XML guardado (solo errores)
    correlation_id: str = ""    # x-correlation-id del DataStore
    http_status: int = 0
    options_in: str = ""
    bytes_out: int = 0
    bytes_in: int = 0
    name: str = ""
    index_range: str = ""       # "inicio → fin" de lo enviado
    curves: str = ""            # mnemónicos separados por coma

    @property
    def ok(self) -> bool:
        return self.code > 0


@dataclass(frozen=True)
class XmlSummary:
    uid_well: str = ""
    uid_wellbore: str = ""
    uid: str = ""
    detail: str = ""
    name: str = ""
    index_range: str = ""
    curves: str = ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _span(first: str, last: str, uom: str = "") -> str:
    if not first:
        return ""
    return f"{first} → {last}" + (f" {uom}" if uom else "")


def _children(obj, name: str):
    return [e for e in obj.iter() if _local(e.tag) == name]


def _range(object_type: ObjectType, obj) -> Tuple[str, str]:
    """(rango, curvas) de lo que lleva el objeto; nunca los valores de las curvas."""
    if object_type == ObjectType.LOG:
        mnemonics = next((e.text or "" for e in _children(obj, "mnemonicList")), "")
        rows = [(e.text or "").split(",", 1)[0].strip() for e in _children(obj, "data")]
        return (_span(rows[0], rows[-1]) if rows else ""), mnemonics
    if object_type == ObjectType.TRAJECTORY:
        mds = [md for st in _children(obj, "trajectoryStation") for md in st if _local(md.tag) == "md"]
        return (_span(mds[0].text or "", mds[-1].text or "", mds[0].get("uom", "")) if mds else ""), ""
    if object_type == ObjectType.MUDLOG:
        tops, bottoms = _children(obj, "mdTop"), _children(obj, "mdBottom")
        if tops and bottoms:
            return _span(tops[0].text or "", bottoms[-1].text or "", tops[0].get("uom", "")), ""
    return "", ""


def summarize_xml(object_type: ObjectType, xml: str) -> XmlSummary:
    """UIDs del primer objeto, nombre, rango enviado, curvas y qué contiene."""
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
    name = next(((e.text or "").strip() for e in obj if _local(e.tag) == "name"), "")
    index_range, curves = _range(object_type, obj)
    return XmlSummary(obj.get("uidWell", ""), obj.get("uidWellbore", ""), obj.get("uid", ""), detail,
                      name, index_range, curves)


_DATA = re.compile(r"<(?:\w+:)?data>.*?</(?:\w+:)?data>", re.S)


def trim_data_rows(xml: str, keep: int = 20) -> Tuple[str, int]:
    """Para mostrar: deja las primeras y últimas `keep` filas <data> y avisa cuántas omitió."""
    rows = list(_DATA.finditer(xml))
    omitted = len(rows) - 2 * keep
    if omitted <= 0:
        return xml, 0
    cut_from, cut_to = rows[keep - 1].end(), rows[-keep].start()
    note = f"<!-- {omitted} filas omitidas en la vista; «Guardar XML…» guarda el archivo completo -->"
    return xml[:cut_from] + note + xml[cut_to:], omitted
