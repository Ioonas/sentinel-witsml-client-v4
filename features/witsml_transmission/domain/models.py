"""Modelos y reglas puras de WMLS 1.4.1.1. Sin red ni interfaz gráfica."""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, List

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


# Hijos antes que padres. El DataStore rechaza (-432) borrar un padre con
# dependientes, aunque GetCap declare cascadedDelete=true.
DELETE_ORDER = (
    ObjectType.LOG,
    ObjectType.MUDLOG,
    ObjectType.TRAJECTORY,
    ObjectType.WELLBORE,
    ObjectType.WELL,
)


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
