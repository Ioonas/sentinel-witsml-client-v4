"""Alta, renombrado y crecimiento de log, trajectory y mudLog."""
from features.witsml_transmission.application.errors import ParentMissingError, WmlsError
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import GROWING_TYPES, ObjectType, WmlsResponse
from features.witsml_transmission.domain.readers import object_ids
from features.witsml_transmission.ports.wmls_port import WmlsPort

_ID_ONLY = "returnElements=id-only"


class AlreadyExistsError(ValueError):
    """El objeto ya existe: AddToStore lo rechazaría."""


class GrowingService:
    def __init__(self, port: WmlsPort) -> None:
        self._port = port

    @staticmethod
    def _check(op: str, response: WmlsResponse) -> None:
        if not response.result.ok:
            raise WmlsError(op, response.result.code, response.result.supp_msg)

    def _exists(self, object_type: ObjectType, well_uid: str, wellbore_uid: str, uid: str) -> bool:
        query = (o.query_xml(object_type, well_uid, uid=uid) if object_type == ObjectType.WELLBORE
                 else o.query_xml(object_type, well_uid, wellbore_uid, uid))
        response = self._port.get_from_store(object_type, query, _ID_ONLY)
        self._check(f"WMLS_GetFromStore({object_type.value})", response)
        return uid in {i.uid for i in object_ids(response.xml_out, object_type.value)}

    def create(self, object_type: ObjectType, well_uid: str, wellbore_uid: str, xml: str, uid: str) -> None:
        if object_type not in GROWING_TYPES:
            raise ValueError(f"{object_type.value} no es un objeto creciente")
        if not self._exists(ObjectType.WELLBORE, well_uid, "", wellbore_uid):
            raise ParentMissingError(f"El wellbore {wellbore_uid} no existe en el pozo {well_uid}.")
        if self._exists(object_type, well_uid, wellbore_uid, uid):
            raise AlreadyExistsError(f"Ya existe un {object_type.value} con UID {uid} en este wellbore.")
        self._check(f"WMLS_AddToStore({object_type.value})", self._port.add_to_store(object_type, xml))

    def _update_existing(self, object_type: ObjectType, well_uid: str, wellbore_uid: str, uid: str,
                         xml: str) -> None:
        # El DataStore rechaza UpdateInStore sobre objetos inexistentes; se verifica antes.
        if not self._exists(object_type, well_uid, wellbore_uid, uid):
            raise ValueError(f"No existe el {object_type.value} {uid}.")
        self._check(f"WMLS_UpdateInStore({object_type.value})", self._port.update_in_store(object_type, xml))

    def rename(self, object_type: ObjectType, well_uid: str, wellbore_uid: str, uid: str, name: str) -> None:
        self._update_existing(object_type, well_uid, wellbore_uid, uid,
                              o.rename_xml(object_type, well_uid, wellbore_uid, uid, name))

    def append(self, object_type: ObjectType, well_uid: str, wellbore_uid: str, uid: str, xml: str) -> None:
        """Agrega filas, estaciones o intervalos a un objeto existente."""
        self._update_existing(object_type, well_uid, wellbore_uid, uid, xml)
