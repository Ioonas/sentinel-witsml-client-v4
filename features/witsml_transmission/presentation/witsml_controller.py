"""
Controlador del panel WITSML. Ejecuta los casos de uso fuera del hilo de la
interfaz y publica resultados por señales Qt. No crea widgets.
"""
from dataclasses import dataclass
from typing import Any, Callable, List, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from features.witsml_transmission.application.errors import (
    HasDependentsError,
    ParentMissingError,
    WmlsError,
)
from features.witsml_transmission.application.store_client import StoreClient, UnsupportedError
from features.witsml_transmission.application.well_service import WellService
from features.witsml_transmission.domain import objects as obj
from features.witsml_transmission.domain.capabilities import ServerCapabilities
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import ObjectId
from features.witsml_transmission.ports.wmls_port import WmlsPort

PortFactory = Callable[[str, str, str], WmlsPort]


@dataclass(frozen=True)
class ServerInfo:
    url: str
    versions: List[str]
    capabilities: ServerCapabilities


class _TaskSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn: Callable[[], Any], on_done: Callable[[Any], None],
                 on_error: Callable[[str], None]) -> None:
        super().__init__()
        self.signals = _TaskSignals()
        self.signals.done.connect(on_done)
        self.signals.failed.connect(on_error)
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:  # se reporta a la interfaz, nunca se pierde
            self.signals.failed.emit(describe_error(exc))
            return
        self.signals.done.emit(result)


def describe_error(exc: Exception) -> str:
    if isinstance(exc, WmlsError):
        detail = f" — {exc.supp_msg}" if exc.supp_msg else ""
        return f"{exc.operation}: código {exc.code}{detail}"
    if isinstance(exc, (HasDependentsError, ParentMissingError, UnsupportedError, ValueError)):
        return str(exc)
    name = type(exc).__name__
    if "Timeout" in name:
        return "El servidor no respondió a tiempo (timeout)."
    if "Connect" in name:
        return "No se pudo conectar con el servidor. Revisa la URL y la red."
    return f"{name}: {exc}"


class WitsmlController(QObject):
    busy_changed = Signal(bool)
    connected = Signal(object)          # ServerInfo
    disconnected = Signal()
    children_loaded = Signal(object, object)  # clave del nodo padre, List[ObjectId]
    details_loaded = Signal(object, str)      # ObjectId, XML
    saved = Signal(str)                       # mensaje
    deleted = Signal(object)                  # ObjectId
    error = Signal(str)

    def __init__(self, port_factory: PortFactory, pool: Optional[QThreadPool] = None) -> None:
        super().__init__()
        self._factory = port_factory
        # Un solo hilo: las llamadas WMLS se serializan y conservan su orden.
        self._pool = pool or QThreadPool()
        self._pool.setMaxThreadCount(1)
        self._port: Optional[WmlsPort] = None
        self.store: Optional[StoreClient] = None
        self.wells: Optional[WellService] = None
        self._pending = 0

    # ---- ejecución -------------------------------------------------------

    def _run(self, fn: Callable[[], Any], on_done: Callable[[Any], None]) -> None:
        self._pending += 1
        if self._pending == 1:
            self.busy_changed.emit(True)

        def finish() -> None:
            self._pending -= 1
            if self._pending == 0:
                self.busy_changed.emit(False)

        def ok(result: Any) -> None:
            finish()
            on_done(result)

        def fail(message: str) -> None:
            finish()
            self.error.emit(message)

        task = _Task(fn, ok, fail)
        self._tasks = getattr(self, "_tasks", set())
        self._tasks.add(task)  # evita que el recolector libere las señales antes de tiempo
        task.signals.done.connect(lambda *_: self._tasks.discard(task))
        task.signals.failed.connect(lambda *_: self._tasks.discard(task))
        self._pool.start(task)

    def wait(self, msecs: int = 30000) -> bool:
        return self._pool.waitForDone(msecs)

    @property
    def is_connected(self) -> bool:
        return self.store is not None

    # ---- conexión --------------------------------------------------------

    def connect_to(self, url: str, user: str, password: str) -> None:
        def work() -> ServerInfo:
            port = self._factory(url, user, password)
            store = StoreClient(port)
            versions = store.version()
            caps = store.load_capabilities()
            self._port, self.store, self.wells = port, store, WellService(port)
            return ServerInfo(url, versions, caps)

        self._run(work, self.connected.emit)

    def disconnect(self) -> None:
        close = getattr(self._port, "close", None)
        if close:
            close()
        self._port = self.store = self.wells = None
        self.disconnected.emit()

    # ---- explorador ------------------------------------------------------

    def load_children(self, key: tuple) -> None:
        """key: ('root',) | ('well', uidWell) | ('group', tipo, uidWell, uidWellbore)."""
        store = self._require()

        def work() -> List[ObjectId]:
            if key[0] == "root":
                return store.list_ids(ObjectType.WELL)
            if key[0] == "well":
                return store.list_ids(ObjectType.WELLBORE, key[1])
            return store.list_ids(ObjectType(key[1]), key[2], key[3])

        self._run(work, lambda items: self.children_loaded.emit(key, items))

    def load_details(self, item: ObjectId) -> None:
        store = self._require()
        object_type = ObjectType(item.object_type)

        def work() -> str:
            if object_type in (ObjectType.WELL, ObjectType.WELLBORE):
                return store.get_details(object_type, item.uid_well, item.uid_wellbore, item.uid).xml_out
            return store.get_header(object_type, item.uid_well, item.uid_wellbore, item.uid).xml_out

        self._run(work, lambda xml: self.details_loaded.emit(item, xml))

    # ---- escritura -------------------------------------------------------

    def save_well(self, uid: str, name: str, time_zone: str) -> None:
        wells = self._require_wells()
        self._run(lambda: wells.save_well(uid, name, time_zone=time_zone),
                  lambda r: self.saved.emit(f"Pozo {uid} {'creado' if r == 'created' else 'actualizado'}."))

    def save_wellbore(self, well_uid: str, uid: str, name: str, name_well: str) -> None:
        wells = self._require_wells()
        self._run(lambda: wells.save_wellbore(well_uid, uid, name, name_well=name_well),
                  lambda r: self.saved.emit(
                      f"Wellbore {uid} {'creado' if r == 'created' else 'actualizado'}."))

    def delete(self, item: ObjectId) -> None:
        """Borrado de un objeto; well y wellbore verifican dependientes antes (de abajo hacia arriba)."""
        store, wells = self._require(), self._require_wells()
        object_type = ObjectType(item.object_type)

        def work() -> ObjectId:
            if object_type == ObjectType.WELL:
                wells.delete_well(item.uid)
            elif object_type == ObjectType.WELLBORE:
                wells.delete_wellbore(item.uid_well, item.uid)
            else:
                store.delete(object_type, obj.query_xml(object_type, item.uid_well, item.uid_wellbore, item.uid))
            return item

        self._run(work, self.deleted.emit)

    # ---- utilidades ------------------------------------------------------

    def _require(self) -> StoreClient:
        if self.store is None:
            raise RuntimeError("Sin conexión con el servidor")
        return self.store

    def _require_wells(self) -> WellService:
        if self.wells is None:
            raise RuntimeError("Sin conexión con el servidor")
        return self.wells
