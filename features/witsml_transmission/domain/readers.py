"""Lectura de XMLout WITSML 1.4.1.1 a estructuras simples. Dominio puro."""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from xml.etree import ElementTree


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _root(xml_out: str) -> Optional[ElementTree.Element]:
    if not xml_out or not xml_out.strip():
        return None
    return ElementTree.fromstring(xml_out.encode("utf-8"))


def _child_text(el: ElementTree.Element, tag: str) -> str:
    for c in el:
        if _local(c.tag) == tag:
            return (c.text or "").strip()
    return ""


@dataclass(frozen=True)
class ObjectId:
    object_type: str
    uid: str
    name: str = ""
    uid_well: str = ""
    uid_wellbore: str = ""


def object_ids(xml_out: str, object_type: str) -> List[ObjectId]:
    """Identificadores de los objetos devueltos (SQ-001, SQ-004, SQ-005, SQ-008)."""
    root = _root(xml_out)
    if root is None:
        return []
    return [
        ObjectId(object_type, el.get("uid", ""), _child_text(el, "name"),
                 el.get("uidWell", ""), el.get("uidWellbore", ""))
        for el in root if _local(el.tag) == object_type
    ]


@dataclass
class LogData:
    mnemonics: List[str] = field(default_factory=list)
    units: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)
    direction: str = "increasing"


def log_data(xml_out: str) -> LogData:
    """Filas de logData del primer log devuelto (SQ-014/SQ-015)."""
    root = _root(xml_out)
    out = LogData()
    if root is None:
        return out
    log = next((e for e in root if _local(e.tag) == "log"), None)
    if log is None:
        return out
    out.direction = _child_text(log, "direction") or "increasing"
    for el in log.iter():
        tag = _local(el.tag)
        if tag == "mnemonicList" and not out.mnemonics:
            out.mnemonics = [m.strip() for m in (el.text or "").split(",")]
        elif tag == "unitList" and not out.units:
            out.units = [u.strip() for u in (el.text or "").split(",")]
        elif tag == "data":
            out.rows.append([v.strip() for v in (el.text or "").split(",")])
    return out


@dataclass(frozen=True)
class LogRange:
    start: str = ""
    end: str = ""
    uom: str = ""
    direction: str = "increasing"


def log_range(xml_out: str) -> LogRange:
    """Rango de índice del encabezado de un log (startIndex/endIndex o sus versiones de tiempo)."""
    root = _root(xml_out)
    log = next((e for e in root if _local(e.tag) == "log"), None) if root is not None else None
    if log is None:
        return LogRange()
    start = end = uom = ""
    for c in log:
        tag = _local(c.tag)
        if tag in ("startIndex", "startDateTimeIndex"):
            start, uom = (c.text or "").strip(), c.get("uom", uom)
        elif tag in ("endIndex", "endDateTimeIndex"):
            end = (c.text or "").strip()
    return LogRange(start, end, uom, _child_text(log, "direction") or "increasing")


@dataclass(frozen=True)
class Station:
    uid: str
    md: Optional[float]
    values: Dict[str, str]


def trajectory_stations(xml_out: str) -> List[Station]:
    root = _root(xml_out)
    if root is None:
        return []
    stations = []
    for el in root.iter():
        if _local(el.tag) == "trajectoryStation":
            values = {_local(c.tag): (c.text or "").strip() for c in el}
            values["md_uom"] = next((c.get("uom", "") for c in el if _local(c.tag) == "md"), "")
            md = values.get("md")
            stations.append(Station(el.get("uid", ""), float(md) if md else None, values))
    return stations


def geology_intervals(xml_out: str) -> List[Station]:
    """Intervalos de geología de un mudLog; md es mdTop."""
    root = _root(xml_out)
    if root is None:
        return []
    out = []
    for el in root.iter():
        if _local(el.tag) == "geologyInterval":
            values = {_local(c.tag): (c.text or "").strip() for c in el}
            values["md_uom"] = next((c.get("uom", "") for c in el if _local(c.tag) == "mdTop"), "")
            # Litologías anidadas: tipo, porcentaje y descripción separados por \x1f, una por \x1e.
            values["lithologies"] = "\x1e".join(
                "\x1f".join((_child_text(c, "type"), _child_text(c, "lithPc"), _child_text(c, "description")))
                for c in el if _local(c.tag) == "lithology")
            top = values.get("mdTop")
            out.append(Station(el.get("uid", ""), float(top) if top else None, values))
    return out


@dataclass(frozen=True)
class ChangeEntry:
    object_type: str
    uid_object: str
    uid_well: str
    uid_wellbore: str
    last_change_type: str
    d_tim_last_change: str


def change_entries(xml_out: str) -> List[ChangeEntry]:
    root = _root(xml_out)
    if root is None:
        return []
    out = []
    for el in root:
        if _local(el.tag) != "changeLog":
            continue
        common = next((c for c in el if _local(c.tag) == "commonData"), None)
        out.append(ChangeEntry(
            _child_text(el, "objectType"), el.get("uidObject", ""), el.get("uidWell", ""),
            el.get("uidWellbore", ""), _child_text(el, "lastChangeType"),
            _child_text(common, "dTimLastChange") if common is not None else "",
        ))
    return out


def log_curves(xml_out: str) -> List[tuple]:
    """(mnemónico, unidad) de cada logCurveInfo del primer log, en orden."""
    root = _root(xml_out)
    log = next((e for e in root if _local(e.tag) == "log"), None) if root is not None else None
    if log is None:
        return []
    return [(_child_text(c, "mnemonic"), _child_text(c, "unit"))
            for c in log if _local(c.tag) == "logCurveInfo"]


def log_is_time_indexed(xml_out: str) -> bool:
    root = _root(xml_out)
    log = next((e for e in root if _local(e.tag) == "log"), None) if root is not None else None
    return log is not None and _child_text(log, "indexType") in ("date time", "elapsed time")


def log_curve_infos(xml_out: str) -> List[tuple]:
    """(mnemónico, unidad, uid) de cada logCurveInfo; el uid se usa para borrar una curva."""
    root = _root(xml_out)
    log = next((e for e in root if _local(e.tag) == "log"), None) if root is not None else None
    if log is None:
        return []
    return [(_child_text(c, "mnemonic"), _child_text(c, "unit"), c.get("uid", ""))
            for c in log if _local(c.tag) == "logCurveInfo"]


def trajectory_vs_azimuth(xml_out: str) -> Optional[float]:
    """aziVertSect del encabezado de una trayectoria (en grados), o None."""
    root = _root(xml_out)
    if root is None:
        return None
    for el in root.iter():
        if _local(el.tag) == "aziVertSect" and (el.text or "").strip():
            try:
                value = float(el.text)
            except ValueError:
                return None
            return math.degrees(value) if el.get("uom") == "rad" else value
    return None


def well_time_zone(xml_out: str) -> Optional[str]:
    """Zona horaria configurada en el pozo ("-06:00", "Z"...), o None si no tiene una."""
    root = _root(xml_out)
    if root is None:
        return None
    for el in root:
        if _local(el.tag) == "well":
            return _child_text(el, "timeZone") or None
    return None
