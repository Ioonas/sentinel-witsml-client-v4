"""Resumen legible del XML de un objeto para el panel de detalle. Puro, sin Qt."""
from typing import List, Tuple
from xml.etree import ElementTree

from features.witsml_transmission.domain.models import WMLS_SCHEMA_NAMESPACE
from shared.timefmt import to_local

# Conserva el namespace por defecto al reserializar (sin prefijos ns0:).
ElementTree.register_namespace("", WMLS_SCHEMA_NAMESPACE)

_LABELS = [
    ("name", "Nombre"),
    ("nameWell", "Pozo"),
    ("nameWellbore", "Wellbore"),
    ("field", "Campo"),
    ("country", "País"),
    ("operator", "Operador"),
    ("timeZone", "Zona horaria"),
    ("objectGrowing", "Creciendo"),
    ("indexType", "Tipo de índice"),
    ("indexCurve", "Curva índice"),
    ("direction", "Dirección"),
    ("startIndex", "Índice inicial"),
    ("endIndex", "Índice final"),
    ("startDateTimeIndex", "Inicio (tiempo)"),
    ("endDateTimeIndex", "Fin (tiempo)"),
    ("mdMn", "MD mínima"),
    ("mdMx", "MD máxima"),
    ("startMd", "MD inicial"),
    ("endMd", "MD final"),
    ("dTimCreation", "Creado"),
    ("dTimLastChange", "Último cambio"),
]
_TIMES = {"dTimCreation", "dTimLastChange", "startDateTimeIndex", "endDateTimeIndex"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def summarize(xml: str) -> List[Tuple[str, str]]:
    """Pares (etiqueta, valor) del primer objeto; las fechas en hora local."""
    if not xml or not xml.strip():
        return []
    root = ElementTree.fromstring(xml.encode("utf-8"))
    item = next(iter(root), None)
    if item is None:
        return []
    found = {}
    curves = 0
    for el in item.iter():
        tag = _local(el.tag)
        if tag == "logCurveInfo":
            curves += 1
        if tag in found or el is item:
            continue
        text = (el.text or "").strip()
        if text:
            uom = el.get("uom")
            found[tag] = f"{text} {uom}" if uom else text
    rows = [("UID", item.get("uid", ""))]
    for tag, label in _LABELS:
        if tag in found:
            value = to_local(found[tag]) if tag in _TIMES else found[tag]
            rows.append((label, value))
    if curves:
        rows.append(("Curvas", str(curves)))
    return rows


def pretty_xml(xml: str) -> str:
    if not xml or not xml.strip():
        return ""
    try:
        root = ElementTree.fromstring(xml.encode("utf-8"))
        ElementTree.indent(root, space="  ")
        return ElementTree.tostring(root, encoding="unicode")
    except ElementTree.ParseError:
        return xml
