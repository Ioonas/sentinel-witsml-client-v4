from pathlib import Path
from typing import Dict, List, Optional, Tuple
from xml.etree import ElementTree

from features.witsml_transmission.domain.models import ObjectType, WmlsResponse, WmlsResult
from features.witsml_transmission.domain.objects import plural

_NS = "http://www.witsml.org/schemas/1series"
_FIXTURE = Path(__file__).parent.parent / "fixtures" / "getcap_datastore_1_0_3.xml"


def _first(xml: str, tag: str) -> ElementTree.Element:
    return next(e for e in ElementTree.fromstring(xml.encode()).iter() if e.tag.rsplit("}", 1)[-1] == tag)


class FakeWmls:
    """Doble de WmlsPort en memoria. Registra llamadas y simula el DataStore."""

    def __init__(self) -> None:
        # (uidWell, uidWellbore) por uid
        self.objects: Dict[ObjectType, Dict[str, Tuple[str, str]]] = {t: {} for t in ObjectType}
        self.calls: List[Tuple[str, ObjectType, str]] = []
        self.fail_next: Dict[str, WmlsResult] = {}
        self.scripted: List[WmlsResponse] = []  # respuestas forzadas para GetFromStore
        self.names: Dict[str, str] = {}
        self.log_xml: Dict[str, str] = {}  # XML con que se creó cada log: sus curvas al consultarlo de nuevo

    def _fail(self, op: str) -> Optional[WmlsResponse]:
        r = self.fail_next.pop(op, None)
        return WmlsResponse(r) if r else None

    def get_version(self):
        return WmlsResponse(WmlsResult(1), text_result="1.4.1.1")

    def get_cap(self, options_in):
        self.calls.append(("cap", ObjectType.WELL, options_in))
        return WmlsResponse(WmlsResult(1), capabilities_out=_FIXTURE.read_text(encoding="utf-8"))

    def get_base_msg(self, code):
        return WmlsResponse(WmlsResult(1), text_result=f"mensaje {code}")

    def get_from_store(self, object_type, query_xml, options_in=""):
        self.calls.append(("get", object_type, options_in))
        if self.scripted:
            return self.scripted.pop(0)
        el = _first(query_xml, object_type.value)
        uid, w, b = el.get("uid"), el.get("uidWell"), el.get("uidWellbore")
        out = []
        for k, (pw, pb) in self.objects[object_type].items():
            if (uid and k != uid) or (w and pw != w) or (b and pb != b):
                continue
            out.append(f'<{object_type.value} uidWell="{pw}" uidWellbore="{pb}" uid="{k}">'
                       f'<name>{self.names.get(k, k)}</name></{object_type.value}>')
        if object_type == ObjectType.LOG and options_in == "returnElements=header-only" and uid in self.log_xml:
            return WmlsResponse(WmlsResult(1), self.log_xml[uid])  # un log existente conserva sus curvas
        tag = plural(object_type)
        return WmlsResponse(WmlsResult(1), f'<{tag} xmlns="{_NS}" version="1.4.1.1">{"".join(out)}</{tag}>')

    def _write(self, op, object_type, xml):
        self.calls.append((op, object_type, ""))
        if (f := self._fail(op)):
            return f
        el = _first(xml, object_type.value)
        uid = el.get("uid")
        exists = uid in self.objects[object_type]
        if op == "add" and exists:
            return WmlsResponse(WmlsResult(-405, "ya existe"))
        if op == "update" and not exists:
            return WmlsResponse(WmlsResult(-433, "objeto no existe"))
        self.objects[object_type][uid] = (el.get("uidWell", ""), el.get("uidWellbore", ""))
        if op == "add" and object_type == ObjectType.LOG:
            self.log_xml[uid] = xml
        name = next((c.text for c in el if c.tag.rsplit("}", 1)[-1] == "name"), None)
        if name:
            self.names[uid] = name
        return WmlsResponse(WmlsResult(1))

    def add_to_store(self, object_type, xml, options_in=""):
        return self._write("add", object_type, xml)

    def update_in_store(self, object_type, xml, options_in=""):
        return self._write("update", object_type, xml)

    def delete_from_store(self, object_type, query_xml, options_in=""):
        self.calls.append(("delete", object_type, options_in))
        if (f := self._fail("delete")):
            return f
        self.objects[object_type].pop(_first(query_xml, object_type.value).get("uid"), None)
        return WmlsResponse(WmlsResult(1))
