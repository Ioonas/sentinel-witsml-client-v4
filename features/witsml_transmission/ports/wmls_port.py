"""Puerto de salida: las siete funciones WMLS 1.4.1.1 (Store API §6.2 a §6.8)."""
from typing import Protocol

from features.witsml_transmission.domain.models import ObjectType, WmlsResponse


class WmlsPort(Protocol):
    def get_version(self) -> WmlsResponse: ...

    def get_cap(self, options_in: str) -> WmlsResponse: ...

    def get_base_msg(self, return_value: int) -> WmlsResponse: ...

    def get_from_store(self, object_type: ObjectType, query_xml: str,
                       options_in: str = "") -> WmlsResponse: ...

    def add_to_store(self, object_type: ObjectType, xml: str,
                     options_in: str = "") -> WmlsResponse: ...

    def update_in_store(self, object_type: ObjectType, xml: str,
                        options_in: str = "") -> WmlsResponse: ...

    def delete_from_store(self, object_type: ObjectType, query_xml: str,
                          options_in: str = "") -> WmlsResponse: ...
