"""
Casos de uso de lectura y escritura sobre el Store WMLS 1.4.1.1.

Cubre las siete funciones del Store API, las consultas estándar SQ-001 a SQ-018
y la lectura por tramos cuando el servidor responde +2 (§6.6.4).
"""
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

from features.witsml_transmission.application.errors import WmlsError
from features.witsml_transmission.domain import objects as obj
from features.witsml_transmission.domain import readers
from features.witsml_transmission.domain.capabilities import ServerCapabilities, parse_capabilities
from features.witsml_transmission.domain.models import (
    GROWING_TYPES,
    READ_ONLY_TYPES,
    WMLS_SCHEMA_VERSION,
    Function,
    ObjectType,
    WmlsResponse,
)
from features.witsml_transmission.domain.options import build_options
from features.witsml_transmission.ports.wmls_port import WmlsPort

# Tope de tramos por lectura: evita un ciclo infinito si el servidor no avanza.
MAX_CHUNKS = 10_000


class UnsupportedError(ValueError):
    """La función u objeto no está declarado en GetCap del servidor."""


class UnsafeOperationError(RuntimeError):
    """El servidor conectado tiene un defecto conocido que hace destructiva la operación."""


# Defectos verificados en servidores concretos (docs/verificacion-api-datastore.md).
# Clave: (nombre, versión) de capServer.
KNOWN_DEFECTS = {
    ("Sentinel RT&WS WITSML DataStore", "1.0.3"): {
        "trajectory_station_delete": (
            "Sentinel DataStore 1.0.3 borra la trayectoria completa al eliminar una sola "
            "estación. Operación bloqueada hasta que el servidor lo corrija."),
    },
}


class NoProgressError(RuntimeError):
    """El servidor respondió +2 pero el tramo siguiente no avanzó."""


@dataclass(frozen=True)
class ReadResult:
    chunks: int
    partial_responses: int


class StoreClient:
    def __init__(self, port: WmlsPort) -> None:
        self._port = port
        self.capabilities: Optional[ServerCapabilities] = None

    # ---- utilidades ----------------------------------------------------

    @staticmethod
    def _check(function: Function, response: WmlsResponse, object_type: str = "") -> WmlsResponse:
        if not response.result.ok:
            label = f"{function.value}({object_type})" if object_type else function.value
            raise WmlsError(label, response.result.code, response.result.supp_msg)
        return response

    def _require(self, function: Function, object_type: ObjectType) -> None:
        if object_type in READ_ONLY_TYPES and function != Function.GET_FROM_STORE:
            raise UnsupportedError(f"{object_type.value} es de solo lectura")
        caps = self.capabilities
        if caps is not None and not caps.supports(function.value, object_type.value):
            raise UnsupportedError(f"El servidor no declara {function.value} para {object_type.value}")

    def _defect(self, key: str) -> str:
        caps = self.capabilities
        if caps is None:
            return ""
        return KNOWN_DEFECTS.get((caps.name, caps.version), {}).get(key, "")

    def _get(self, object_type: ObjectType, query: str, **options) -> WmlsResponse:
        self._require(Function.GET_FROM_STORE, object_type)
        response = self._port.get_from_store(
            object_type, query, build_options(Function.GET_FROM_STORE, options))
        return self._check(Function.GET_FROM_STORE, response, object_type.value)

    # ---- descubrimiento (§6.2, §6.3, §6.8) -----------------------------

    def version(self) -> List[str]:
        response = self._check(Function.GET_VERSION, self._port.get_version())
        return [v.strip() for v in response.text_result.split(",") if v.strip()]

    def load_capabilities(self, data_version: str = WMLS_SCHEMA_VERSION) -> ServerCapabilities:
        """GetCap con dataVersion obligatorio (§6.3.2, -424)."""
        options = build_options(Function.GET_CAP, {"dataVersion": data_version})
        response = self._check(Function.GET_CAP, self._port.get_cap(options))
        self.capabilities = parse_capabilities(response.capabilities_out)
        return self.capabilities

    def base_message(self, code: int) -> str:
        return self._check(Function.GET_BASE_MSG, self._port.get_base_msg(code)).text_result

    # ---- consultas estándar --------------------------------------------

    def list_ids(self, object_type: ObjectType, well_uid: str = "",
                 wellbore_uid: str = "") -> List[readers.ObjectId]:
        """SQ-001, SQ-004, SQ-005 y SQ-008."""
        response = self._get(object_type, obj.query_xml(object_type, well_uid, wellbore_uid),
                             returnElements="id-only")
        return readers.object_ids(response.xml_out, object_type.value)

    def get_details(self, object_type: ObjectType, well_uid: str = "", wellbore_uid: str = "",
                    uid: str = "", max_return_nodes: Optional[int] = None) -> WmlsResponse:
        """SQ-003, SQ-006, SQ-007, SQ-009 y SQ-015."""
        if object_type in GROWING_TYPES and not uid:
            # Store API: con 'all', un objeto creciente se selecciona de uno en uno.
            raise ValueError("returnElements=all en objetos crecientes requiere uid")
        return self._get(object_type, obj.query_xml(object_type, well_uid, wellbore_uid, uid),
                         returnElements="all", maxReturnNodes=max_return_nodes)

    def get_header(self, object_type: ObjectType, well_uid: str, wellbore_uid: str,
                   uid: str = "") -> WmlsResponse:
        """SQ-010 y SQ-011."""
        if object_type not in GROWING_TYPES:
            raise ValueError("header-only solo aplica a objetos crecientes (-425)")
        return self._get(object_type, obj.query_xml(object_type, well_uid, wellbore_uid, uid),
                         returnElements="header-only")

    def object_selection_capability(self, object_type: ObjectType) -> str:
        """Plantilla de elementos de selección soportados (§7)."""
        return self._get(object_type, obj.query_xml(object_type),
                         requestObjectSelectionCapability="true").xml_out

    def changes_since(self, since_iso: str, *, change_type: str = "",
                      object_type: str = "") -> List[readers.ChangeEntry]:
        """SQ-016 (sin filtros), SQ-017 (change_type='add') y SQ-018 (object_type)."""
        elements = "all" if (change_type or object_type) else "latest-change-only"
        response = self._get(ObjectType.CHANGELOG,
                             obj.changelog_since_xml(since_iso, change_type=change_type,
                                                     object_type=object_type),
                             returnElements=elements)
        return readers.change_entries(response.xml_out)

    # ---- datos crecientes con continuación +2 ---------------------------

    def read_log(self, well_uid: str, wellbore_uid: str, uid: str, *,
                 start: object = None, end: object = None, uom: str = "",
                 time_index: bool = False, mnemonics: Sequence[str] = (),
                 max_return_nodes: Optional[int] = None,
                 on_chunk: Optional[Callable[[readers.LogData], None]] = None,
                 ) -> tuple[readers.LogData, ReadResult]:
        """
        SQ-014 por tramos. Si el servidor responde +2, pide de nuevo desde el
        último índice recibido (creciente) o hasta el primero (decreciente) y
        descarta las filas de frontera repetidas.
        """
        total = readers.LogData()
        chunks = partials = 0
        lo, hi = start, end
        while True:
            response = self._get(
                ObjectType.LOG,
                obj.log_query_xml(well_uid, wellbore_uid, uid, start=lo, end=hi, uom=uom,
                                  time_index=time_index, mnemonics=mnemonics),
                returnElements="data-only", maxReturnNodes=max_return_nodes)
            chunk = readers.log_data(response.xml_out)
            chunks += 1
            if not total.mnemonics:
                total.mnemonics, total.units, total.direction = chunk.mnemonics, chunk.units, chunk.direction
            new_rows = _drop_boundary(total.rows, chunk.rows)
            total.rows.extend(new_rows)
            if on_chunk:
                on_chunk(chunk)
            if not response.result.partial:
                break
            partials += 1
            if not new_rows or chunks >= MAX_CHUNKS:
                raise NoProgressError(f"log {uid}: +2 sin filas nuevas en el tramo {chunks}")
            boundary = chunk.rows[-1][0]
            decreasing = chunk.direction == "decreasing"
            if (hi if not decreasing else lo) is None:
                # Se cierra el rango con el encabezado: algunos servidores tratan un
                # rango con un solo extremo como un punto exacto (ver docs/verificacion).
                header = readers.log_range(
                    self.get_header(ObjectType.LOG, well_uid, wellbore_uid, uid).xml_out)
                uom = uom or header.uom
                if decreasing:
                    lo = header.start or None
                else:
                    hi = header.end or None
            if decreasing:
                hi = boundary
            else:
                lo = boundary
        return total, ReadResult(chunks, partials)

    def latest_values(self, well_uid: str, wellbore_uid: str, uid: str, count: int,
                      mnemonics: Sequence[str] = ()) -> readers.LogData:
        """requestLatestValues, acotado por maxRequestLatestValues de GetCap."""
        caps = self.capabilities
        if caps and caps.max_request_latest_values and count > caps.max_request_latest_values:
            raise ValueError(f"requestLatestValues supera el máximo del servidor "
                             f"({caps.max_request_latest_values})")
        response = self._get(ObjectType.LOG,
                             obj.log_query_xml(well_uid, wellbore_uid, uid, mnemonics=mnemonics),
                             returnElements="data-only", requestLatestValues=count)
        return readers.log_data(response.xml_out)

    def _read_by_uid(self, object_type: ObjectType, build_query, parse, *, elements: str,
                     max_return_nodes: Optional[int]) -> tuple[List[readers.Station], ReadResult]:
        seen: dict[str, readers.Station] = {}
        lo = None
        chunks = partials = 0
        while True:
            response = self._get(object_type, build_query(lo), returnElements=elements,
                                 maxReturnNodes=max_return_nodes)
            chunks += 1
            items = parse(response.xml_out)
            fresh = [s for s in items if s.uid not in seen]
            seen.update({s.uid: s for s in fresh})
            if not response.result.partial:
                break
            partials += 1
            if not fresh or chunks >= MAX_CHUNKS:
                raise NoProgressError(f"{object_type.value}: +2 sin nodos nuevos en el tramo {chunks}")
            lo = max(s.md for s in items if s.md is not None)
        return sorted(seen.values(), key=lambda s: (s.md is None, s.md)), ReadResult(chunks, partials)

    def read_trajectory(self, well_uid: str, wellbore_uid: str, uid: str, *,
                        md_min: Optional[float] = None, md_max: Optional[float] = None,
                        uom: str = "m", location_only: bool = False,
                        max_return_nodes: Optional[int] = None):
        """SQ-012 o SQ-013 por tramos; la frontera se deduplica por uid de estación."""
        def query(lo):
            return obj.trajectory_query_xml(well_uid, wellbore_uid, uid,
                                            md_min=lo if lo is not None else md_min,
                                            md_max=md_max, uom=uom)
        return self._read_by_uid(ObjectType.TRAJECTORY, query, readers.trajectory_stations,
                                 elements="station-location-only" if location_only else "data-only",
                                 max_return_nodes=max_return_nodes)

    def read_mudlog(self, well_uid: str, wellbore_uid: str, uid: str, *,
                    start_md: Optional[float] = None, end_md: Optional[float] = None,
                    uom: str = "m", max_return_nodes: Optional[int] = None):
        def query(lo):
            return obj.mudlog_query_xml(well_uid, wellbore_uid, uid,
                                        start_md=lo if lo is not None else start_md,
                                        end_md=end_md, uom=uom)
        return self._read_by_uid(ObjectType.MUDLOG, query, readers.geology_intervals,
                                 elements="data-only", max_return_nodes=max_return_nodes)

    # ---- escritura (§6.4, §6.5, §6.7) ----------------------------------

    def add(self, object_type: ObjectType, xml: str) -> str:
        """AddToStore. Devuelve el UID generado por el servidor si lo hubo (SuppMsgOut)."""
        self._require(Function.ADD_TO_STORE, object_type)
        response = self._check(Function.ADD_TO_STORE,
                               self._port.add_to_store(object_type, xml), object_type.value)
        return response.result.supp_msg.split(" ", 1)[0] if response.result.supp_msg else ""

    def update(self, object_type: ObjectType, xml: str) -> None:
        self._require(Function.UPDATE_IN_STORE, object_type)
        self._check(Function.UPDATE_IN_STORE,
                    self._port.update_in_store(object_type, xml), object_type.value)

    def delete(self, object_type: ObjectType, query_xml: str) -> None:
        """
        DeleteFromStore sin cascada: no se envía cascadedDelete=true porque el
        DataStore exige borrar de abajo hacia arriba (-432). Sirve también para
        sub-nodos: filas de log por rango, curvas y estaciones (§6.5.4.1).
        """
        self._require(Function.DELETE_FROM_STORE, object_type)
        if object_type == ObjectType.TRAJECTORY and "<trajectoryStation" in query_xml:
            reason = self._defect("trajectory_station_delete")
            if reason:
                raise UnsafeOperationError(reason)
        self._check(Function.DELETE_FROM_STORE,
                    self._port.delete_from_store(object_type, query_xml), object_type.value)


def _drop_boundary(existing: List[List[str]], incoming: List[List[str]]) -> List[List[str]]:
    """
    El tramo siguiente empieza en el último índice recibido (§6.6.4), así que
    sus primeras filas con ese índice ya se tienen. Se descartan tantas como
    filas con ese índice haya al final de lo existente (admite índices duplicados).
    """
    if not existing or not incoming:
        return list(incoming)
    boundary = existing[-1][0]
    already = 0
    for row in reversed(existing):
        if not _same_index(row[0], boundary):
            break
        already += 1
    i = 0
    while i < len(incoming) and i < already and _same_index(incoming[i][0], boundary):
        i += 1
    return list(incoming[i:])


def _same_index(a: str, b: str) -> bool:
    """Compara índices: numéricos por valor ('2' == '2.0'); de tiempo como texto."""
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except ValueError:
        return False
