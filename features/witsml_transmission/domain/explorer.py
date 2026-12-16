"""
Explorador del servidor: carpetas, consultas de listado, historial y ruta. Dominio puro.

Claves de carpeta:
  ("root",) · ("well", pozo) · ("wellbore", pozo, wellbore) · ("group", tipo, pozo, wellbore)
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from lxml import etree

from features.witsml_transmission.domain.models import ObjectType

NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'
GROUPS = [(ObjectType.LOG, "Logs"), (ObjectType.TRAJECTORY, "Trayectorias"), (ObjectType.MUDLOG, "MudLogs")]
_TYPE = {"well": "Pozo", "wellbore": "Wellbore", "trajectory": "Trayectoria", "mudLog": "MudLog"}
_COMMON = "<commonData><dTimLastChange/></commonData>"


@dataclass(frozen=True)
class FolderRow:
    kind: str          # "folder" (se entra) | "object" (se ve su detalle)
    uid: str
    name: str
    type_label: str
    range_text: str
    growing: bool
    last_change: str
    key: Optional[tuple]  # carpeta a la que lleva, o (tipo, pozo, wellbore, uid) del objeto
    parent_names: tuple = ()  # (pozo, nombre) y (wellbore, nombre) que trae el servidor, para la ruta


def folder_query(key: tuple) -> Optional[Tuple[ObjectType, str]]:
    """(tipo, plantilla) para listar la carpeta con returnElements=requested; None si es fija."""
    if key[0] == "root":
        return ObjectType.WELL, f'<wells {NS}><well uid=""><name/><timeZone/>{_COMMON}</well></wells>'
    if key[0] == "well":
        return ObjectType.WELLBORE, (f'<wellbores {NS}><wellbore uidWell="{key[1]}" uid=""><name/>{_COMMON}'
                                     '</wellbore></wellbores>')
    if key[0] == "group":
        kind, w, b = key[1], key[2], key[3]
        attrs = f'uidWell="{w}" uidWellbore="{b}" uid=""'
        if kind == "log":
            body = ('<name/><indexType/><startIndex uom=""/><endIndex uom=""/><startDateTimeIndex/>'
                    '<endDateTimeIndex/><objectGrowing/>')
        elif kind == "trajectory":
            body = '<name/><mdMn uom=""/><mdMx uom=""/><objectGrowing/>'
        else:
            body = '<name/><startMd uom=""/><endMd uom=""/><objectGrowing/>'
        plural = {"log": "logs", "trajectory": "trajectorys", "mudLog": "mudLogs"}[kind]
        return ObjectType(kind), f"<{plural} {NS}><{kind} {attrs}>{body}{_COMMON}</{kind}></{plural}>"
    return None


def _local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _child(el, name: str):
    return next((c for c in el.iter() if _local(c) == name), None)


def _text(el, name: str) -> str:
    c = _child(el, name)
    return (c.text or "").strip() if c is not None else ""


def short_time(value: str) -> str:
    """Fecha y hora local legible de un dateTime del servidor."""
    if not value:
        return ""
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return (when.astimezone() if when.tzinfo else when).strftime("%Y-%m-%d %H:%M:%S")


def _span(a: str, b: str, uom: str = "") -> str:
    if not a and not b:
        return ""
    return f"{a or '?'} → {b or '?'}" + (f" {uom}" if uom else "")


def parse_folder(key: tuple, xml_out: str) -> List[FolderRow]:
    if key[0] == "wellbore":
        return [FolderRow("folder", "", label, "Carpeta", "", False, "", ("group", t.value, key[1], key[2]))
                for t, label in GROUPS]
    try:
        root = etree.fromstring(xml_out.encode("utf-8"), etree.XMLParser(resolve_entities=False, no_network=True))
    except (etree.XMLSyntaxError, ValueError):
        return []
    rows = []
    for el in root:
        kind = _local(el)
        uid, name = el.get("uid", ""), _text(el, "name") or el.get("uid", "")
        changed = _text(el, "dTimLastChange")
        growing = _text(el, "objectGrowing") == "true"
        if kind == "well":
            tz = _text(el, "timeZone")
            rows.append(FolderRow("folder", uid, name, "Pozo", f"Zona {tz}" if tz else "", False, changed,
                                  ("well", uid)))
        elif kind == "wellbore":
            rows.append(FolderRow("folder", uid, name, "Wellbore", "", False, changed,
                                  ("wellbore", el.get("uidWell", ""), uid),
                                  ((el.get("uidWell", ""), _text(el, "nameWell")),)))
        else:
            if kind == "log":
                is_time = "time" in _text(el, "indexType")
                if is_time:
                    span = _span(short_time(_text(el, "startDateTimeIndex")), short_time(_text(el, "endDateTimeIndex")))
                else:
                    start = _child(el, "startIndex")
                    span = _span(_text(el, "startIndex"), _text(el, "endIndex"),
                                 start.get("uom", "") if start is not None else "")
                label = "Log (tiempo)" if is_time else "Log (profundidad)"
            elif kind == "trajectory":
                mn = _child(el, "mdMn")
                span, label = _span(_text(el, "mdMn"), _text(el, "mdMx"), mn.get("uom", "") if mn is not None else ""), \
                    "Trayectoria"
            else:
                sm = _child(el, "startMd")
                span, label = _span(_text(el, "startMd"), _text(el, "endMd"), sm.get("uom", "") if sm is not None else ""), \
                    _TYPE.get(kind, kind)
            rows.append(FolderRow("object", uid, name, label, span, growing, changed,
                                  (kind, el.get("uidWell", ""), el.get("uidWellbore", ""), uid),
                                  ((el.get("uidWell", ""), _text(el, "nameWell")),
                                   (el.get("uidWellbore", ""), _text(el, "nameWellbore")))))
    return sorted(rows, key=lambda r: r.name.lower())


class History:
    """Atrás / adelante / arriba, como un explorador de archivos."""

    def __init__(self, start: tuple) -> None:
        self._items: List[tuple] = [start]
        self._pos = 0

    @property
    def current(self) -> tuple:
        return self._items[self._pos]

    @property
    def can_back(self) -> bool:
        return self._pos > 0

    @property
    def can_forward(self) -> bool:
        return self._pos < len(self._items) - 1

    def go(self, key: tuple) -> tuple:
        if key != self.current:
            del self._items[self._pos + 1:]
            self._items.append(key)
            self._pos += 1
        return key

    def back(self) -> tuple:
        if self.can_back:
            self._pos -= 1
        return self.current

    def forward(self) -> tuple:
        if self.can_forward:
            self._pos += 1
        return self.current

    @staticmethod
    def parent(key: tuple) -> Optional[tuple]:
        if key[0] == "group":
            return ("wellbore", key[2], key[3])
        if key[0] == "wellbore":
            return ("well", key[1])
        if key[0] == "well":
            return ("root",)
        return None


def breadcrumb(key: tuple, names: Dict[str, str]) -> List[Tuple[str, tuple]]:
    chain = []
    k: Optional[tuple] = key
    while k is not None:
        if k[0] == "root":
            label = "Servidor"
        elif k[0] == "well":
            label = names.get(k[1], k[1])
        elif k[0] == "wellbore":
            label = names.get(k[2], k[2])
        else:
            label = dict((t.value, lbl) for t, lbl in GROUPS).get(k[1], k[1])
        chain.append((label, k))
        k = History.parent(k)
    return list(reversed(chain))
