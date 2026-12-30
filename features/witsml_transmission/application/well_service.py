"""Casos de uso de pozo y wellbore: crear/actualizar con verificación previa y borrado de abajo hacia arriba."""
from typing import Callable, List, Optional, Tuple

from features.witsml_transmission.application.errors import (
    HasDependentsError,
    ParentMissingError,
    WmlsError,
)
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse
from features.witsml_transmission.domain.objects import query_xml, well_xml, wellbore_xml
from features.witsml_transmission.domain.readers import object_ids, well_time_zone
from features.witsml_transmission.ports.wmls_port import WmlsPort
from shared.timefmt import parse_offset_minutes

# Objetos que dependen de un wellbore; deben borrarse antes que él.
_WELLBORE_DEPENDENTS = (ObjectType.LOG, ObjectType.MUDLOG, ObjectType.TRAJECTORY)
_ID_ONLY = "returnElements=id-only"
_ZONE_ONLY = "returnElements=all"  # el pozo completo: trae timeZone


def read_well_offset(read: Callable[[], Optional[str]]) -> Tuple[Optional[int], Optional[Exception]]:
    """
    Desfase del pozo en minutos a partir de su zona (`read` devuelve el texto de timeZone).
    Devuelve (None, None) si el pozo no tiene zona, y (None, error) si la lectura falla:
    en ambos casos se usa la zona del equipo; el error permite avisar al operador.
    """
    try:
        text = read()
        offset = parse_offset_minutes(text)
    except Exception as exc:  # lectura de apoyo: nunca debe detener la transmisión
        return None, exc
    if text and offset is None:  # zona presente pero que no cumple el esquema: avisar, no ignorar
        return None, ValueError(f"zona no válida en el servidor: {text!r}")
    return offset, None


class WellService:
    def __init__(self, port: WmlsPort) -> None:
        self._port = port

    @staticmethod
    def _check(operation: str, response: WmlsResponse) -> WmlsResponse:
        if not response.result.ok:
            raise WmlsError(operation, response.result.code, response.result.supp_msg)
        return response

    def _uids(self, object_type: ObjectType, query: str) -> List[str]:
        response = self._check(f"WMLS_GetFromStore({object_type.value})",
                               self._port.get_from_store(object_type, query, _ID_ONLY))
        return [o.uid for o in object_ids(response.xml_out, object_type.value)]

    # ---- consultas -------------------------------------------------------

    def list_wellbores(self, well_uid: str) -> List[str]:
        return self._uids(ObjectType.WELLBORE, query_xml(ObjectType.WELLBORE, well_uid=well_uid))

    def well_time_zone(self, well_uid: str) -> Optional[str]:
        """Zona horaria del pozo en el servidor, o None si no tiene una configurada."""
        response = self._check("WMLS_GetFromStore(well)", self._port.get_from_store(
            ObjectType.WELL, query_xml(ObjectType.WELL, uid=well_uid), _ZONE_ONLY))
        return well_time_zone(response.xml_out)

    def well_exists(self, well_uid: str) -> bool:
        return well_uid in self._uids(ObjectType.WELL, query_xml(ObjectType.WELL, uid=well_uid))

    def wellbore_exists(self, well_uid: str, wellbore_uid: str) -> bool:
        return wellbore_uid in self._uids(
            ObjectType.WELLBORE, query_xml(ObjectType.WELLBORE, well_uid=well_uid, uid=wellbore_uid))

    def _dependents_of(self, well_uid: str, wellbore_uid: str) -> List[str]:
        found: List[str] = []
        for object_type in _WELLBORE_DEPENDENTS:
            uids = self._uids(object_type, query_xml(object_type, well_uid, wellbore_uid))
            found += [f"{object_type.value}:{u}" for u in uids]
        return found

    # ---- escritura -------------------------------------------------------

    def save_well(self, uid: str, name: str, *, time_zone: str = "") -> str:
        """Crea el pozo si no existe; si existe, lo actualiza. Devuelve 'created' o 'updated'."""
        xml = well_xml(uid, name, time_zone=time_zone)
        if self.well_exists(uid):
            self._check("WMLS_UpdateInStore(well)", self._port.update_in_store(ObjectType.WELL, xml))
            return "updated"
        self._check("WMLS_AddToStore(well)", self._port.add_to_store(ObjectType.WELL, xml))
        return "created"

    def save_wellbore(self, well_uid: str, uid: str, name: str, *, name_well: str = "") -> str:
        if not self.well_exists(well_uid):
            raise ParentMissingError(f"El pozo {well_uid} no existe; créalo antes de su wellbore.")
        xml = wellbore_xml(well_uid, uid, name, name_well=name_well)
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
