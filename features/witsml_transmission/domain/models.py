"""Modelos y reglas puras de WMLS 1.4.1.1. Sin red ni interfaz gráfica."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, List, Optional

WMLS_MESSAGE_NAMESPACE = "http://www.witsml.org/message/120"
WMLS_SCHEMA_NAMESPACE = "http://www.witsml.org/schemas/1series"
WMLS_SCHEMA_VERSION = "1.4.1.1"
WMLS_API_VERSION = "1.4.1"


class ObjectType(str, Enum):
    WELL = "well"
    WELLBORE = "wellbore"
    LOG = "log"
    MUDLOG = "mudLog"
    TRAJECTORY = "trajectory"
    CHANGELOG = "changeLog"  # Solo lectura: lo escribe el servidor.


GROWING_TYPES = frozenset({ObjectType.LOG, ObjectType.MUDLOG, ObjectType.TRAJECTORY})
READ_ONLY_TYPES = frozenset({ObjectType.CHANGELOG})


class Function(str, Enum):
    GET_VERSION = "WMLS_GetVersion"
    GET_CAP = "WMLS_GetCap"
    GET_BASE_MSG = "WMLS_GetBaseMsg"
    GET_FROM_STORE = "WMLS_GetFromStore"
    ADD_TO_STORE = "WMLS_AddToStore"
    UPDATE_IN_STORE = "WMLS_UpdateInStore"
    DELETE_FROM_STORE = "WMLS_DeleteFromStore"


# Hijos antes que padres. El DataStore rechaza (-432) borrar un padre con
# dependientes, aunque GetCap declare cascadedDelete=true.
DELETE_ORDER = (
    ObjectType.LOG,
    ObjectType.MUDLOG,
    ObjectType.TRAJECTORY,
    ObjectType.WELLBORE,
    ObjectType.WELL,
)

# Código WMLS de respuesta parcial: hay más datos de crecimiento por pedir.
PARTIAL_SUCCESS = 2


def bottom_up_delete_order(types: Iterable[ObjectType | str]) -> List[ObjectType]:
    """Devuelve los tipos en orden de borrado de abajo hacia arriba."""
    selected = {ObjectType(t) for t in types}
    return [t for t in DELETE_ORDER if t in selected]


@dataclass(frozen=True)
class WmlsResult:
    """Resultado de una operación WMLS. Un código positivo indica éxito."""
    code: int
    supp_msg: str = ""

    @property
    def ok(self) -> bool:
        return self.code > 0

    @property
    def partial(self) -> bool:
        return self.code == PARTIAL_SUCCESS


@dataclass(frozen=True)
class CallInfo:
    """Datos del intercambio HTTP de una llamada: para auditoría, no para la lógica WMLS."""
    correlation_id: str = ""   # cabecera x-correlation-id del DataStore
    http_status: int = 0
    bytes_out: int = 0         # sobre SOAP enviado
    bytes_in: int = 0          # respuesta ya descomprimida
    body: str = ""             # cuerpo de la respuesta tal cual


@dataclass(frozen=True)
class WmlsResponse:
    """Respuesta completa de una función WMLS."""
    result: WmlsResult
    xml_out: str = ""
    capabilities_out: str = ""
    text_result: str = ""  # GetVersion y GetBaseMsg devuelven texto en Result.
    call: Optional[CallInfo] = field(default=None, compare=False, repr=False)
