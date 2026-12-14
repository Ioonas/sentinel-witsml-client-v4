from typing import Dict, List, Tuple

from features.witsml_transmission.domain.models import ObjectType, WmlsResult


class FakeWmls:
    """Doble de WmlsPort en memoria. Registra llamadas y simula el DataStore."""

    def __init__(self) -> None:
        self.objects: Dict[ObjectType, Dict[str, str]] = {t: {} for t in ObjectType}
        self.calls: List[Tuple[str, ObjectType]] = []
        self.fail_next: Dict[str, WmlsResult] = {}

    def _maybe_fail(self, op: str) -> WmlsResult | None:
        return self.fail_next.pop(op, None)

    def get_from_store(self, object_type, query_xml):
        self.calls.append(("get", object_type))
        from xml.etree import ElementTree
        q = ElementTree.fromstring(query_xml.encode())
        el = next(e for e in q.iter() if e.tag.rsplit("}", 1)[-1] == object_type.value)
        uid = el.get("uid")
        matches = [
            f'<{object_type.value} uid="{k}"/>' for k in self.objects[object_type]
            if uid is None or uid == k
        ]
        if uid is not None and uid not in self.objects[object_type]:
            matches = []
        return WmlsResult(1), "".join(matches)

    def add_to_store(self, object_type, xml):
        self.calls.append(("add", object_type))
        if (f := self._maybe_fail("add")):
            return f
        from xml.etree import ElementTree
        el = next(e for e in ElementTree.fromstring(xml.encode()).iter()
                  if e.tag.rsplit("}", 1)[-1] == object_type.value)
        uid = el.get("uid")
        if uid in self.objects[object_type]:
            return WmlsResult(-402, "ya existe")
        self.objects[object_type][uid] = xml
        return WmlsResult(1)

    def update_in_store(self, object_type, xml):
        self.calls.append(("update", object_type))
        if (f := self._maybe_fail("update")):
            return f
        from xml.etree import ElementTree
        el = next(e for e in ElementTree.fromstring(xml.encode()).iter()
                  if e.tag.rsplit("}", 1)[-1] == object_type.value)
        uid = el.get("uid")
        if uid not in self.objects[object_type]:
            return WmlsResult(-404, "objeto no existe")
        self.objects[object_type][uid] = xml
        return WmlsResult(1)

    def delete_from_store(self, object_type, query_xml):
        self.calls.append(("delete", object_type))
        if (f := self._maybe_fail("delete")):
            return f
        from xml.etree import ElementTree
        el = next(e for e in ElementTree.fromstring(query_xml.encode()).iter()
                  if e.tag.rsplit("}", 1)[-1] == object_type.value)
        uid = el.get("uid")
        self.objects[object_type].pop(uid, None)
        return WmlsResult(1)
