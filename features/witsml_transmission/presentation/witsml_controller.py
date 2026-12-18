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
from features.witsml_transmission.application.growing_service import AlreadyExistsError, GrowingService
from features.witsml_transmission.application.store_client import StoreClient, UnsupportedError
from features.witsml_transmission.application.well_service import WellService
from features.witsml_transmission.domain import objects as obj
from features.witsml_transmission.domain.survey import SurveyRow
from features.witsml_transmission.domain.capabilities import DataObjectCap, ServerCapabilities
from features.witsml_transmission.domain.explorer import FolderRow, folder_query, parse_folder
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import ObjectId, trajectory_vs_azimuth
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
    """Mensaje para personas: qué pasó y qué hacer."""
    from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError
    if isinstance(exc, WmlsHttpError):
        if exc.status in (401, 403):
            return (f"El servidor rechazó el usuario o la contraseña (HTTP {exc.status}). "
                    "Revísalos e intenta de nuevo.")
        return f"El servidor respondió HTTP {exc.status}. Revisa la URL; si persiste, avisa al administrador."
    text = str(exc)
    if "CERTIFICATE_VERIFY_FAILED" in text or "certificate" in text.lower():
        return ("No se pudo verificar el certificado TLS del servidor. Revisa la URL o pide al administrador "
                "que instale un certificado válido.")
    if "Name or service not known" in text or "getaddrinfo" in text or "nodename nor servname" in text:
        return "No se encontró el servidor. Revisa la URL y la conexión a la red."
    if isinstance(exc, WmlsError):
        detail = f" — {exc.supp_msg}" if exc.supp_msg else ""
        return f"{exc.operation}: código {exc.code}{detail}"
    if isinstance(exc, (HasDependentsError, ParentMissingError, UnsupportedError, AlreadyExistsError,
                        ValueError)):
        return str(exc)
    name = type(exc).__name__
    if "Timeout" in name:
        return "El servidor no respondió a tiempo (timeout)."
    if "Connect" in name:
        return "No se pudo conectar con el servidor. Revisa la URL y la red."
    return f"{name}: {exc}"


def _tie_in(stations) -> tuple:
    """Última estación (mayor MD) con MD, inclinación y azimut, como punto de enlace del survey."""
    def num(v):
        try:
            return float(v) if v not in (None, "") else None
        except ValueError:
            return None
    usable = [s for s in stations if s.md is not None and num(s.values.get("incl")) is not None
              and num(s.values.get("azi")) is not None]
    if not usable:
        unit = next((s.values.get("md_uom") for s in stations if s.values.get("md_uom")), "")
        return None, unit
    last = max(usable, key=lambda s: s.md)
    v = last.values
    return SurveyRow(last.md, num(v["incl"]), num(v["azi"]), tvd=num(v.get("tvd")), ns=num(v.get("dispNs")),
                     ew=num(v.get("dispEw")), uid=last.uid), v.get("md_uom", "")


class WitsmlController(QObject):
    busy_changed = Signal(bool)
    connected = Signal(object)          # ServerInfo
    disconnected = Signal()
    children_loaded = Signal(object, object)  # clave del nodo padre, List[ObjectId]
    details_loaded = Signal(object, str)      # ObjectId, XML
    saved = Signal(str)                       # mensaje
    deleted = Signal(object)                  # ObjectId
    append_ready = Signal(object, object)     # ObjectId, frozenset de UIDs de sub-nodos existentes
    subnodes_ready = Signal(object, object)   # ObjectId, [(uid, detalle)] de estaciones o intervalos
    error = Signal(str)
    folder_loaded = Signal(object, object)    # clave de carpeta, [FolderRow]
    view_loaded = Signal(object, object)      # ObjectId, (tipo, datos) para la pestaña Vista
    view_progress = Signal(object, int)       # ObjectId, filas leídas hasta ahora

    def __init__(self, port_factory: PortFactory, pool: Optional[QThreadPool] = None) -> None:
        super().__init__()
        self._factory = port_factory
        # Un solo hilo: las llamadas WMLS se serializan y conservan su orden.
        self._pool = pool or QThreadPool()
        self._append_context: dict = {}  # ObjectId → (punto de enlace, unidad de MD) para agregar estaciones
        self._append_vs: dict = {}       # ObjectId → aziVertSect de la trayectoria
        self._pool.setMaxThreadCount(1)
        self._port: Optional[WmlsPort] = None
        self.store: Optional[StoreClient] = None
        self.wells: Optional[WellService] = None
        self.growing: Optional[GrowingService] = None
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

    url = ""  # URL del servidor conectado (vacía sin conexión)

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
            self.url = url
            self.growing = GrowingService(port)
            return ServerInfo(url, versions, caps)

        self._run(work, self.connected.emit)

    def disconnect(self) -> None:
        close = getattr(self._port, "close", None)
        if close:
            close()
        self._port = self.store = self.wells = self.growing = None
        self.url = ""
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

    def load_folder(self, key: tuple) -> None:
        """Contenido de una carpeta con rango y último cambio (returnElements=requested); si el servidor no acepta
        esa consulta, solo nombre y UID (id-only)."""
        store = self._require()

        def work():
            query = folder_query(key)
            if query is None:
                return parse_folder(key, "")
            object_type, template = query
            try:
                r = store._port.get_from_store(object_type, template, "returnElements=requested")
                if r.result.ok:
                    return parse_folder(key, r.xml_out)
            except Exception:  # noqa: BLE001 - se intenta la consulta mínima
                pass
            if key[0] == "root":
                ids = store.list_ids(ObjectType.WELL)
            elif key[0] == "well":
                ids = store.list_ids(ObjectType.WELLBORE, key[1])
            else:
                ids = store.list_ids(ObjectType(key[1]), key[2], key[3])
            rows = []
            for i in ids:
                if i.object_type == "well":
                    rows.append(FolderRow("folder", i.uid, i.name or i.uid, "Pozo", "", False, "", ("well", i.uid)))
                elif i.object_type == "wellbore":
                    rows.append(FolderRow("folder", i.uid, i.name or i.uid, "Wellbore", "", False, "",
                                          ("wellbore", i.uid_well, i.uid)))
                else:
                    rows.append(FolderRow("object", i.uid, i.name or i.uid, i.object_type, "", False, "",
                                          (i.object_type, i.uid_well, i.uid_wellbore, i.uid)))
            return sorted(rows, key=lambda r: r.name.lower())

        self._run(work, lambda rows: self.folder_loaded.emit(key, rows))

    def download(self, item: ObjectId, path: str) -> None:
        """Datos del objeto a CSV (encabezado de mnemónicos y unidades), leídos por tramos."""
        store = self._require()

        def work() -> str:
            import csv
            kind = item.object_type
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                if kind == "log":
                    data, _ = store.read_log(item.uid_well, item.uid_wellbore, item.uid)
                    writer.writerow(data.mnemonics)
                    writer.writerow(data.units)
                    writer.writerows(data.rows)
                    n = len(data.rows)
                else:
                    reader = store.read_trajectory if kind == "trajectory" else store.read_mudlog
                    items, _ = reader(item.uid_well, item.uid_wellbore, item.uid)
                    columns = []
                    for s in items:
                        columns += [c for c in s.values if c not in columns]
                    writer.writerow(["uid", *columns])
                    def cell(s, c):  # las litologías anidadas se escriben legibles: «Sandstone 80%; Shale 20%»
                        v = s.values.get(c, "")
                        if c != "lithologies":
                            return v
                        out = []
                        for part in filter(None, v.split("\x1e")):
                            lith, pct, desc = (part.split("\x1f") + ["", "", ""])[:3]
                            out.append(" ".join(x for x in (lith, f"{pct}%" if pct else "", desc) if x))
                        return "; ".join(out)

                    for s in items:
                        writer.writerow([s.uid, *[cell(s, c) for c in columns]])
                    n = len(items)
            label = {"log": "filas", "trajectory": "estaciones"}.get(kind, "intervalos")
            return f"Descargado: {n} {label} en {path}."

        self._run(work, self.saved.emit)

    def load_view(self, item: ObjectId, curves=()) -> None:
        """Datos para dibujar el objeto: ("log", LogView), ("trajectory", (puntos, marcadas, uom)),
        ("mudLog", [Interval]) o ("message", texto)."""
        from features.object_viewer.domain.view_data import log_view, mudlog_intervals, survey_points
        from features.witsml_transmission.domain import readers

        store = self._require()
        kind = item.object_type

        def read():
            if kind == "log":
                header = store.get_header(ObjectType.LOG, item.uid_well, item.uid_wellbore, item.uid).xml_out
                seen = [0]

                def chunk(part) -> None:  # avance para la Vista: filas leídas hasta ahora
                    seen[0] += len(part.rows)
                    self.view_progress.emit(item, seen[0])

                data, _ = store.read_log(item.uid_well, item.uid_wellbore, item.uid,
                                         time_index=readers.log_is_time_indexed(header), on_chunk=chunk)
                return ("log", log_view(data, curves))
            if kind == "trajectory":
                stations, _ = store.read_trajectory(item.uid_well, item.uid_wellbore, item.uid)
                uom = next((s.values.get("md_uom") for s in stations if s.values.get("md_uom")), "m")
                points, flagged = survey_points(stations, uom)
                md = sorted((s.md for s in stations), key=lambda m: m if m is not None else 0.0)
                return ("trajectory", (points, flagged, uom, md))
            if kind == "mudLog":
                intervals, _ = store.read_mudlog(item.uid_well, item.uid_wellbore, item.uid)
                return ("mudLog", mudlog_intervals(intervals))
            return ("message", "La vista gráfica está disponible para logs, trayectorias y mudLogs.")

        def work():
            # Un fallo de lectura se muestra en la propia Vista, con Reintentar.
            try:
                return read()
            except Exception as exc:  # noqa: BLE001
                return ("error", str(exc) or exc.__class__.__name__)

        self._run(work, lambda payload: self.view_loaded.emit(item, payload))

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

    # ---- objetos crecientes ----------------------------------------------

    _CREATED = {ObjectType.LOG: "Log {} creado.", ObjectType.TRAJECTORY: "Trayectoria {} creada.",
                ObjectType.MUDLOG: "MudLog {} creado."}
    _RENAMED = {ObjectType.LOG: "Log {} renombrado.", ObjectType.TRAJECTORY: "Trayectoria {} renombrada.",
                ObjectType.MUDLOG: "MudLog {} renombrado."}

    def request_append(self, item: ObjectId) -> None:
        """Lee los UIDs de estaciones o intervalos existentes antes de abrir el diálogo de agregar."""
        store = self._require()
        object_type = ObjectType(item.object_type)

        def work() -> frozenset:
            if object_type == ObjectType.TRAJECTORY:
                # Estaciones completas: la última sirve de punto de enlace para calcular las nuevas.
                nodes, _ = store.read_trajectory(item.uid_well, item.uid_wellbore, item.uid)
                self._append_context[item] = _tie_in(nodes)
                header = self._port.get_from_store(
                    ObjectType.TRAJECTORY, obj.query_xml(ObjectType.TRAJECTORY, item.uid_well, item.uid_wellbore,
                                                         item.uid), "returnElements=header-only")
                self._append_vs[item] = trajectory_vs_azimuth(header.xml_out) if header.result.ok else None
            elif object_type == ObjectType.MUDLOG:
                nodes, _ = store.read_mudlog(item.uid_well, item.uid_wellbore, item.uid)
            else:
                return frozenset()
            return frozenset(n.uid for n in nodes)

        self._run(work, lambda uids: self.append_ready.emit(item, uids))

    def append_vs_azimuth(self, item: ObjectId) -> Optional[float]:
        """Dirección de la sección vertical (aziVertSect) de la trayectoria, si la tiene."""
        return self._append_vs.get(item)

    def append_context(self, item: ObjectId):
        """(última estación como SurveyRow o None, unidad de MD) leídos por request_append."""
        return self._append_context.get(item, (None, ""))

    def limits(self, function: str, object_type: ObjectType):
        caps = self.store.capabilities if self.store else None
        return caps.limits(function, object_type.value) if caps else DataObjectCap()

    def create_growing(self, object_type: ObjectType, well_uid: str, wellbore_uid: str, form,
                       name_well: str = "", name_wellbore: str = "") -> None:
        """form: LogForm, TrajectoryForm o MudLogForm ya validado."""
        growing = self._require_growing()
        xml = form.to_xml(well_uid, wellbore_uid, name_well=name_well, name_wellbore=name_wellbore)
        message = self._CREATED[object_type].format(form.uid)
        self._run(lambda: growing.create(object_type, well_uid, wellbore_uid, xml, form.uid),
                  lambda _: self.saved.emit(message))

    def append_log(self, item: ObjectId, mnemonics, units, rows) -> None:
        xml = obj.log_append_xml(item.uid_well, item.uid_wellbore, item.uid, mnemonics, units, rows)
        self._append(ObjectType.LOG, item, xml, f"{len(rows)} filas agregadas a {item.uid}.")

    def append_stations(self, item: ObjectId, stations) -> None:
        xml = obj.trajectory_stations_update_xml(item.uid_well, item.uid_wellbore, item.uid, stations)
        self._append(ObjectType.TRAJECTORY, item, xml, f"{len(stations)} estaciones agregadas a {item.uid}.")

    def append_intervals(self, item: ObjectId, intervals) -> None:
        xml = obj.mudlog_intervals_update_xml(item.uid_well, item.uid_wellbore, item.uid, intervals)
        self._append(ObjectType.MUDLOG, item, xml, f"{len(intervals)} intervalos agregados a {item.uid}.")

    def _append(self, object_type: ObjectType, item: ObjectId, xml: str, message: str) -> None:
        growing = self._require_growing()
        self._run(lambda: growing.append(object_type, item.uid_well, item.uid_wellbore, item.uid, xml),
                  lambda _: self.saved.emit(message))

    def rename(self, item: ObjectId, name: str) -> None:
        growing = self._require_growing()
        object_type = ObjectType(item.object_type)
        self._run(lambda: growing.rename(object_type, item.uid_well, item.uid_wellbore, item.uid, name),
                  lambda _: self.saved.emit(self._RENAMED[object_type].format(item.uid)))

    # ---- borrado de partes de un objeto ----------------------------------

    def request_subnodes(self, item: ObjectId) -> None:
        """Lee estaciones o intervalos para elegir cuáles borrar."""
        store = self._require()
        object_type = ObjectType(item.object_type)

        def work() -> list:
            if object_type == ObjectType.TRAJECTORY:
                nodes, _ = store.read_trajectory(item.uid_well, item.uid_wellbore, item.uid, location_only=True)
                return [(n.uid, f"MD {n.values.get('md', '')} {n.values.get('md_uom', '')}".strip())
                        for n in nodes]
            nodes, _ = store.read_mudlog(item.uid_well, item.uid_wellbore, item.uid)
            return [(n.uid, f"{n.values.get('mdTop', '')}–{n.values.get('mdBottom', '')} "
                            f"{n.values.get('md_uom', '')}".strip()) for n in nodes]

        self._run(work, lambda nodes: self.subnodes_ready.emit(item, nodes))

    def delete_subnodes(self, item: ObjectId, uids: List[str]) -> None:
        store = self._require()
        object_type = ObjectType(item.object_type)
        build = (obj.trajectory_station_delete_xml if object_type == ObjectType.TRAJECTORY
                 else obj.mudlog_interval_delete_xml)
        n = len(uids)
        if object_type == ObjectType.TRAJECTORY:
            label = "estación borrada" if n == 1 else "estaciones borradas"
        else:
            label = "intervalo borrado" if n == 1 else "intervalos borrados"

        def work() -> None:
            for uid in uids:  # uno por uno: un fallo deja claro cuál no se borró
                store.delete(object_type, build(item.uid_well, item.uid_wellbore, item.uid, uid))

        self._run(work, lambda _: self.saved.emit(f"{n} {label} de {item.uid}."))

    def delete_log_range(self, item: ObjectId, start: str, end: str, uom: str, time_index: bool) -> None:
        store = self._require()
        xml = obj.log_rows_delete_xml(item.uid_well, item.uid_wellbore, item.uid, start=start, end=end,
                                      uom=uom, time_index=time_index)
        self._run(lambda: store.delete(ObjectType.LOG, xml),
                  lambda _: self.saved.emit(f"Filas de {start} a {end} borradas de {item.uid}."))

    def delete_log_curve(self, item: ObjectId, curve_uid: str) -> None:
        store = self._require()
        xml = obj.log_curve_delete_xml(item.uid_well, item.uid_wellbore, item.uid, curve_uid)
        self._run(lambda: store.delete(ObjectType.LOG, xml),
                  lambda _: self.saved.emit(f"Curva {curve_uid} borrada de {item.uid}."))

    # ---- utilidades ------------------------------------------------------

    def _require(self) -> StoreClient:
        if self.store is None:
            raise RuntimeError("Sin conexión con el servidor")
        return self.store

    def _require_growing(self) -> GrowingService:
        if self.growing is None:
            raise RuntimeError("Sin conexión con el servidor")
        return self.growing

    def _require_wells(self) -> WellService:
        if self.wells is None:
            raise RuntimeError("Sin conexión con el servidor")
        return self.wells
