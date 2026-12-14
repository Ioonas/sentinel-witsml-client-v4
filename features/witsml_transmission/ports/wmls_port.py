"""Puerto de salida: operaciones WMLS 1.4.1.1 que el dominio necesita."""
from typing import Protocol, Tuple

from features.witsml_transmission.domain.models import ObjectType, WmlsResult


class WmlsPort(Protocol):
    def get_from_store(self, object_type: ObjectType, query_xml: str) -> Tuple[WmlsResult, str]:
        """Devuelve el resultado y el XMLout (vacío si no hay coincidencias)."""
        ...

    def add_to_store(self, object_type: ObjectType, xml: str) -> WmlsResult: ...

    def update_in_store(self, object_type: ObjectType, xml: str) -> WmlsResult: ...

    def delete_from_store(self, object_type: ObjectType, query_xml: str) -> WmlsResult: ...
