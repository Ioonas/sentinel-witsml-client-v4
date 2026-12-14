"""Casos de uso de pozo y wellbore: crear/actualizar con verificación previa y borrado de abajo hacia arriba."""
from typing import List
from xml.etree import ElementTree

from features.witsml_transmission.application.errors import (
    HasDependentsError,
    ParentMissingError,
    WmlsError,
)
from features.witsml_transmission.domain.models import ObjectType, WmlsResult
from features.witsml_transmission.domain.soap import query_xml, well_xml, wellbore_xml
from features.witsml_transmission.ports.wmls_port import WmlsPort

# Objetos que dependen de un wellbore; deben borrarse antes que él.
_WELLBORE_DEPENDENTS = (ObjectType.LOG, ObjectType.MUDLOG, ObjectType.TRAJECTORY)


def _uids_in(xml_out: str, tag: str) -> List[str]:
    """Extrae los atributos uid de los elementos `tag` (ignora namespaces)."""
    if not xml_out.strip():
        return []
    root = ElementTree.fromstring(xml_out.encode("utf-8"))
    return [el.get("uid", "") for el in root.iter() if el.tag.rsplit("}", 1)[-1] == tag]


class WellService:
    def __init__(self, port: WmlsPort) -> None:
        self._port = port

    # ---- consultas -------------------------------------------------------

    def _check(self, operation: str, result: WmlsResult) -> None:
        if not result.ok:
            raise WmlsError(operation, result.code, result.supp_msg)

    def list_wellbores(self, well_uid: str) -> List[str]:
        result, xml_out = self._port.get_from_store(
            ObjectType.WELLBORE, query_xml(ObjectType.WELLBORE, well_uid=well_uid))
        self._check("WMLS_GetFromStore(wellbore)", result)
        return _uids_in(xml_out, "wellbore")

    def well_exists(self, well_uid: str) -> bool:
        result, xml_out = self._port.get_from_store(
            ObjectType.WELL, query_xml(ObjectType.WELL, uid=well_uid))
        self._check("WMLS_GetFromStore(well)", result)
        return well_uid in _uids_in(xml_out, "well")

    def wellbore_exists(self, well_uid: str, wellbore_uid: str) -> bool:
        result, xml_out = self._port.get_from_store(
            ObjectType.WELLBORE, query_xml(ObjectType.WELLBORE, well_uid=well_uid, uid=wellbore_uid))
        self._check("WMLS_GetFromStore(wellbore)", result)
        return wellbore_uid in _uids_in(xml_out, "wellbore")

    def _dependents_of(self, well_uid: str, wellbore_uid: str) -> List[str]:
        found: List[str] = []
        for object_type in _WELLBORE_DEPENDENTS:
            result, xml_out = self._port.get_from_store(
                object_type, query_xml(object_type, well_uid=well_uid, wellbore_uid=wellbore_uid))
            self._check(f"WMLS_GetFromStore({object_type.value})", result)
            found += [f"{object_type.value}:{u}" for u in _uids_in(xml_out, object_type.value)]
        return found

    # ---- escritura -------------------------------------------------------

    def save_well(self, uid: str, name: str) -> str:
        """Crea el pozo si no existe; si existe, lo actualiza. Devuelve 'created' o 'updated'."""
        xml = well_xml(uid, name)
        if self.well_exists(uid):
            self._check("WMLS_UpdateInStore(well)", self._port.update_in_store(ObjectType.WELL, xml))
            return "updated"
        self._check("WMLS_AddToStore(well)", self._port.add_to_store(ObjectType.WELL, xml))
        return "created"

    def save_wellbore(self, well_uid: str, uid: str, name: str) -> str:
        if not self.well_exists(well_uid):
            raise ParentMissingError(f"El pozo {well_uid} no existe; créalo antes de su wellbore.")
        xml = wellbore_xml(well_uid, uid, name)
        if self.wellbore_exists(well_uid, uid):
            self._check("WMLS_UpdateInStore(wellbore)", self._port.update_in_store(ObjectType.WELLBORE, xml))
            return "updated"
        self._check("WMLS_AddToStore(wellbore)", self._port.add_to_store(ObjectType.WELLBORE, xml))
        return "created"

    def delete_wellbore(self, well_uid: str, wellbore_uid: str) -> None:
        dependents = self._dependents_of(well_uid, wellbore_uid)
        if dependents:
            raise HasDependentsError(
                f"El wellbore {wellbore_uid} tiene dependientes ({', '.join(dependents)}). "
                "Bórralos primero.")
        self._check("WMLS_DeleteFromStore(wellbore)", self._port.delete_from_store(
            ObjectType.WELLBORE, query_xml(ObjectType.WELLBORE, well_uid=well_uid, uid=wellbore_uid)))

    def delete_well(self, well_uid: str) -> None:
        wellbores = self.list_wellbores(well_uid)
        if wellbores:
            raise HasDependentsError(
                f"El pozo {well_uid} tiene wellbores ({', '.join(wellbores)}). Bórralos primero.")
        self._check("WMLS_DeleteFromStore(well)", self._port.delete_from_store(
            ObjectType.WELL, query_xml(ObjectType.WELL, uid=well_uid)))
