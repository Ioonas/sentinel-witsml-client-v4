"""
Controlador de fuentes WITS0 y perfiles de mapeo. Mantiene la configuración,
arranca y detiene las fuentes y envía a cada destino (la conexión del panel
Servidor WMLS u otro servidor) con su propio emisor en paralelo. No crea widgets.
"""
import time
from datetime import datetime, timezone
from dataclasses import asdict, replace
from typing import Callable, Dict, List, Optional

import logging
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from types import SimpleNamespace

from features.channel_mapping.domain.routing import ChannelRoute, clean_routes, route_problems, routed
from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import MappingProfile
from features.channel_mapping.domain.mapping import WITS_NULL_TEXT, for_destination, review_profile
from features.wits0_ingestion.adapters import serial_tools
from features.wits0_ingestion.presentation.console_format import status_notice
from features.wits0_ingestion.adapters.transports import make_transport
from features.wits0_ingestion.domain.link_check import LinkReport, link_report
from features.transmission_queue.adapters.sqlite_spool import SpoolStore
from features.transmission_queue.application.spool_buffer import SpoolBuffer
from features.transmission_queue.domain.volume import NORMAL, QueueLimits, VolumeReport, assess, describe
from features.wits0_ingestion.application.fanout import READY as SENDER_READY, DestinationSender
from features.wits0_ingestion.application.pipeline import Pipeline
from features.wits0_recording.adapters.recording_store import RecordingStore, RecordingSummary
from features.wits0_recording.application.recorder import Recorder
from features.wits0_ingestion.domain.not_sent import not_sent, not_sent_text
from features.wits0_ingestion.application.shared_transport import SharedTransports, endpoint_key
from features.transmission.domain.health import (
    AUTH,
    NO_PASSWORD,
    OFFLINE,
    ONLINE,
    UNKNOWN,
    ServerHealth,
    classify,
)
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig, effective_channels
from shared.timefmt import local_offset
from features.audit.domain.entry import AuditEntry
from features.wits0_ingestion.domain.sources import TRANSPORT_LABELS, SourceConfig, TransportKind
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.presentation.witsml_controller import WitsmlController, describe_error
from shared.config_store import ConfigStore, link_servers
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.application.well_service import WellService, read_well_offset
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import object_ids
from shared.licensing import AllowAllGate, LicenseDenied, LicenseGate, Module

VOLUME_EVERY_S = 10  # cada cuánto se mide la cola contra el disco
HEALTH_EVERY_S = 30  # cada cuánto se comprueba que los servidores de destino responden (GetVersion)
_QUEUE_OPS = {"normal": "QueueNormal", "aviso": "QueueWarning", "alto": "QueueHigh", "critico": "QueueCritical"}
from shared.secret_store import MemorySecretStore, SecretStore

PUMP_INTERVAL_MS = 1000
PRUNE_EVERY_S = 3600  # retención de la grabación WITS0 y filas no enviadas: cada hora
MAX_SEND_THREADS = 8  # un envío a la vez por destino; varios destinos en paralelo


class PanelDisconnected(ConnectionError):
    """El destino usa la conexión del panel y el panel no está conectado: se reintenta."""


class _PanelPort:
    """Puerto que usa la conexión abierta en el panel Servidor WMLS en el momento de cada llamada."""

    def __init__(self, wmls: WitsmlController) -> None:
        self._wmls = wmls

    def __getattr__(self, name: str):
        port = self._wmls._port
        if port is None:
            raise PanelDisconnected("Sin conexión en el panel Servidor WMLS; se reintenta al conectar.")
        return getattr(port, name)


class _ServerPort:
    """Puerto a otro servidor; se abre al usarse y se vuelve a abrir si cambia la contraseña."""

    def __init__(self, factory, destination: Destination, password: Callable[[], Optional[str]]) -> None:
        self._factory, self._dest, self._password = factory, destination, password
        self._port, self._opened_with = None, None

    def reset(self) -> None:
        close = getattr(self._port, "close", None)
        if close:
            close()
        self._port, self._opened_with = None, None

    def __getattr__(self, name: str):
        pwd = self._password()
        if self._port is None or pwd != self._opened_with:
            self.reset()
            self._port, self._opened_with = self._factory(self._dest.url, self._dest.user, pwd or ""), pwd
        return getattr(self._port, name)


class _Job(QRunnable):
    def __init__(self, fn: Callable[[], None]) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        self._fn()


_NO_SOURCE = SimpleNamespace(channels=[], routes=[])  # sin configuración de fuente: selección por defecto

class Wits0Controller(QObject):
    profiles_changed = Signal()
    sources_changed = Signal()
    servers_changed = Signal()            # catálogo de servidores (Configuración › Servidores)
    passwords_changed = Signal(str)       # clave (url|usuario) cuya contraseña se guardó o cambió
    raw = Signal(str, str)            # fuente, texto recibido
    frame = Signal(str, object)       # fuente, {código: valor}
    status = Signal(str, str, str)    # fuente, estado del transporte, detalle
    running_changed = Signal(str, bool)
    send_state = Signal(str, object)  # fuente, dict con contadores y modo
    error = Signal(str, str)          # fuente, mensaje
    warning = Signal(str, str)        # fuente, aviso de datos (no detiene la fuente)
    _tested = Signal(object, bool, str)  # interno: (callback, ok, mensaje) de vuelta al hilo de la interfaz
    _done = Signal(object, object)        # interno: (callback, resultado) de vuelta al hilo de la interfaz
    metrics = Signal(str, object)         # fuente, métricas en vivo (StreamMetrics.snapshot)
    volume = Signal(object)               # VolumeReport de la cola en disco (cada 10 s)
    health = Signal(object)               # {servidor: ServerHealth}; "" es la conexión del panel
    remote_changed = Signal(str, object)  # URL, clave del nodo del árbol que cambió (pozo, wellbore o log creado)

    def __init__(self, store: ConfigStore, wmls: WitsmlController, *,
                 transport_factory=None, port_factory=None, secrets: Optional[SecretStore] = None,
                 audit=None, spool: Optional[SpoolStore] = None, disk_usage=shutil.disk_usage,
                 clock=time.monotonic, recording: Optional[RecordingStore] = None) -> None:
        super().__init__()
        # Grabación WITS0: lo que llega se guarda sin mapear para enviarlo después (None: no se graba).
        self.recording = recording
        self.recorder: Optional[Recorder] = Recorder(recording) if recording is not None else None
        self._recording_alerted = False
        self._pruned_at: Optional[float] = None
        self._backfills: Dict[str, str] = {}  # fuente → detalle del envío de lo grabado en curso
        self._not_sent_at: Optional[float] = None
        self._not_sent_seen: Dict[str, int] = {}  # «fuente › destino» → filas no enviadas ya auditadas
        self.spool = spool            # cola en disco; None: en memoria (pruebas y monitoreo)
        self.status.connect(self._record_status)  # los mensajes del sistema quedan en la grabación
        self.warning.connect(self._record_warning)
        self._disk_usage, self._clock = disk_usage, clock
        self._volume_level: Optional[str] = None
        self._volume_at: Optional[float] = None
        self._accepting = True
        self.last_volume: Optional[VolumeReport] = None
        self.store, self.wmls = store, wmls
        self.config = store.load()
        self._factory = transport_factory or (
            lambda cfg: make_transport(cfg, reconnect_seconds=self.config.settings.reconnect_s))
        # Una conexión por equipo aunque varias transmisiones lo lean (ver shared_transport).
        self._shared = SharedTransports(lambda cfg: self._factory(cfg))
        self._pipelines: Dict[str, Pipeline] = {}
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(MAX_SEND_THREADS)
        self._port_factory = port_factory or getattr(wmls, "_factory", None)
        self.secrets: SecretStore = secrets or MemorySecretStore()
        self._session_passwords: Dict[str, str] = {}  # escritas sin «guardar»: solo esta sesión
        self._busy: set = set()  # emisores con un envío en curso
        self.audit = audit       # AuditLog (o algo con append(AuditEntry)); None: sin auditoría de fuentes
        self._silent: set = set()  # fuentes avisadas como calladas (se audita solo el cambio)
        self._tested.connect(lambda done, ok, msg: done(ok, msg))
        self._done.connect(lambda done, result: done(result))
        self._timer = QTimer(self)
        self._timer.setInterval(self.config.settings.send_interval_ms or PUMP_INTERVAL_MS)
        self._timer.timeout.connect(self.pump_all)
        self._last_frames: Dict[str, Dict[str, str]] = {}
        self.gate: LicenseGate = AllowAllGate()  # la reemplaza el SLA en la fase de licencias
        self.frame.connect(self._remember_frame)
        self._health: Dict[str, ServerHealth] = {}
        self._auth_blocked: Dict[str, str] = {}  # servidor → clave de la contraseña rechazada (no se insiste)
        self._health_busy = False
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(HEALTH_EVERY_S * 1000)
        self._health_timer.timeout.connect(self.check_servers)
        self._health_timer.start()
        for store, op, what in ((spool, "QueueRecovered", "La cola en disco"),
                                (recording, "RecordingRecovered", "La grabación WITS0")):
            aside = getattr(store, "recovered_from", None)
            if aside is not None:  # archivo dañado (p. ej. corte de luz): se apartó y se empezó otro
                self._audit_queue(op, f"{what} estaba dañada; se apartó como {aside.name} y se empezó una nueva. "
                                  "Lo que tenía no se pudo leer.", "WITS0", -1)
        if spool is not None:  # el volumen se vigila aunque no haya fuentes recibiendo
            self._volume_timer = QTimer(self)
            self._volume_timer.setInterval(VOLUME_EVERY_S * 1000)
            self._volume_timer.timeout.connect(self.check_volume)
            self._volume_timer.start()

    # ---- últimas tramas (para el asistente de mapeo) ---------------------------

    def _remember_frame(self, name: str, frame: object) -> None:
        self._last_frames.setdefault(name, {}).update(frame)

    def last_frame(self, name: str) -> Dict[str, str]:
        """Último valor recibido de cada código de la fuente (acumula tramas parciales); si no está
        recibiendo, lo último que se grabó."""
        live = self._last_frames.get(name)
        if live:
            return dict(live)
        if self.recording is not None:
            try:
                return self.recording.last_frame(name)
            except Exception:  # grabación dañada o bloqueada: el asistente sigue sin ella
                return {}
        return {}

    def frame_sources(self) -> List[str]:
        names = set(self._last_frames)
        if self.recording is not None:
            try:
                names |= {s for s in self.recording.sources() if self.source(s) is not None}
            except Exception:
                pass
        return sorted(names)

    # ---- preferencias -------------------------------------------------------

    def save_settings(self, settings, server_url: str, server_user: str) -> None:
        problems = settings.errors()
        if problems:
            raise ValueError(" ".join(problems))
        self.config.settings = settings
        self.config.server_url, self.config.server_user = server_url, server_user
        self._save_config()
        self._timer.setInterval(settings.send_interval_ms)

    def remember_server(self, url: str, user: str) -> None:
        """Recuerda la última URL y cuenta usadas (nunca el secreto)."""
        if (url, user) != (self.config.server_url, self.config.server_user):
            self.config.server_url, self.config.server_user = url, user
            self._save_config()

    # ---- perfiles -----------------------------------------------------------

    @property
    def profiles(self) -> List[MappingProfile]:
        return self.config.profiles

    def profile(self, name: str) -> Optional[MappingProfile]:
        return next((p for p in self.config.profiles if p.name == name), None)

    def profile_locked_by(self, name: str) -> List[str]:
        """Transmisiones enviando que usan el perfil: mientras haya alguna, el perfil no se cambia
        (una fuente que solo recibe y graba no lo bloquea)."""
        return [s.name for s in self.config.sources if s.profile_name == name and name and self.is_sending(s.name)]

    def _check_unlocked(self, *names: str) -> None:
        users = sorted({u for n in names for u in self.profile_locked_by(n)})
        if users:
            raise ValueError(f"El perfil se usa en {', '.join(users)}, que está transmitiendo. "
                             "Detén la transmisión para cambiarlo.")

    def put_profile(self, profile: MappingProfile, previous_name: str = "") -> None:
        """Agrega o reemplaza un perfil en memoria (sin guardar)."""
        key = previous_name or profile.name
        self._check_unlocked(key, profile.name)
        self.config.profiles = [p for p in self.config.profiles if p.name not in (key, profile.name)] + [profile]
        self.profiles_changed.emit()

    def import_items(self, profiles: List[MappingProfile], sources: List[SourceConfig]) -> None:
        """Agrega perfiles y fuentes ya renombrados (plan de importación) y guarda una sola vez."""
        self.config.profiles = [*self.config.profiles, *profiles]
        self.config.sources = [*self.config.sources, *sources]
        self._save_config()
        self.profiles_changed.emit()
        self.sources_changed.emit()

    def save_profile_by_name(self, name: str) -> None:
        if self.profile(name) is None:
            raise ValueError(f"No existe el perfil {name}.")
        self._save_config()

    def delete_profile(self, name: str) -> None:
        self._check_unlocked(name)
        self.config.profiles = [p for p in self.config.profiles if p.name != name]
        self._save_config()
        self.profiles_changed.emit()

    # ---- fuentes ------------------------------------------------------------

    @property
    def sources(self) -> List[SourceConfig]:
        return self.config.sources

    def source(self, name: str) -> Optional[SourceConfig]:
        return next((s for s in self.config.sources if s.name == name), None)

    def save_source(self, cfg: SourceConfig, previous_name: str = "") -> None:
        key = previous_name or cfg.name
        if self.is_running(key):
            raise ValueError("Detén la fuente antes de modificarla.")
        if previous_name and previous_name != cfg.name and self.recording is not None:
            self.recording.rename(previous_name, cfg.name)  # lo grabado sigue a la fuente
        self.config.sources = [s for s in self.config.sources if s.name not in (key, cfg.name)] + [cfg]
        self._save_config()
        self.sources_changed.emit()

    def delete_source(self, name: str) -> None:
        if self.is_running(name):
            raise ValueError("Detén la fuente antes de eliminarla.")
        self.config.sources = [s for s in self.config.sources if s.name != name]
        self._save_config()
        self.sources_changed.emit()

    # ---- ejecución ----------------------------------------------------------

    def running_names(self) -> List[str]:
        return list(self._pipelines)

    def sending_names(self) -> List[str]:
        return [n for n, p in self._pipelines.items() if p.feeder is not None]

    def is_sending(self, name: str) -> bool:
        p = self._pipelines.get(name)
        return p is not None and p.feeder is not None

    def is_running(self, name: str) -> bool:
        return name in self._pipelines

    def _save_config(self) -> None:
        link_servers(self.config)  # todo destino con URL propia queda en el catálogo de servidores
        self.store.save(self.config)

    # ---- transmisión: perfil y canales de una fuente ------------------------------

    def _update_source(self, name: str, **changes) -> bool:
        """Guarda cambios de la transmisión aun con la fuente recibiendo. True: aplican al reiniciarla
        (solo si está transmitiendo; si solo recibe, aplican al pulsar Transmitir)."""
        for i, s in enumerate(self.config.sources):
            if s.name == name:
                self.config.sources[i] = replace(s, **changes)
                self._save_config()
                self.sources_changed.emit()
                return self.is_sending(name)
        raise ValueError(f"No existe la fuente «{name}».")

    def suggest_copy_name(self, source: str) -> str:
        names = {s.name for s in self.config.sources}
        name, n = f"{source} (copia)", 2
        while name in names:
            name, n = f"{source} (copia {n})", n + 1
        return name

    def duplicate_source(self, source: str, new_name: str) -> SourceConfig:
        """Copia conexión, perfil, canales y destinos. Los destinos quedan sin log: dos fuentes no deben
        escribir en el mismo log (se elige uno nuevo para cada destino)."""
        cfg = self.source(source)
        if cfg is None:
            raise ValueError(f"No existe la fuente «{source}».")
        new_name = new_name.strip()
        if not new_name or self.source(new_name):
            raise ValueError(f"Ya hay una fuente llamada «{new_name}»." if new_name else "Escribe un nombre.")
        copy = replace(cfg, name=new_name, channels=list(cfg.channels),
                       destinations=[replace(d, log="", log_name="", channels=list(d.channels))
                                     for d in cfg.destinations])
        self.config.sources.append(copy)
        self._save_config()
        self.sources_changed.emit()
        return copy

    def set_profile(self, source: str, profile: str) -> bool:
        cfg = self.source(source)
        if cfg is not None and cfg.profile_name != profile and self.is_sending(source):
            raise ValueError("Detén la transmisión para cambiar su perfil de mapeo.")
        return self._update_source(source, profile_name=profile)

    def set_channels(self, source: str, channels: List[str]) -> bool:
        return self._update_source(source, channels=list(channels))

    def set_routes(self, source: str, routes: List[ChannelRoute]) -> str:
        """
        Guarda el re-enrutamiento físico de la fuente. Lanza ValueError si hay errores; devuelve el
        mensaje para el usuario, con los avisos que conviene revisar.
        """
        cfg = self.source(source)
        profile = self.profile(cfg.profile_name) if cfg else None
        if cfg is None or profile is None:
            raise ValueError("La transmisión necesita un perfil de mapeo para re-enrutar canales.")
        routes = clean_routes(routes)
        errors, warnings = route_problems(profile, routes, previous=cfg.routes, gate=self.gate,
                                          frame=self.last_frame(source) or None)
        if errors:
            raise ValueError(" ".join(errors))
        self._update_source(source, routes=routes)
        if routes:
            text = "Re-enrutamiento guardado: " + ", ".join(f"{r.code} → {r.physical}" for r in routes) + "."
        else:
            text = "Sin re-enrutamiento: cada canal se lee de su código del perfil."
        if self.is_running(source):
            text += " Se aplica al reiniciar la transmisión."
        if warnings:
            text += " Atención: " + " ".join(warnings)
        return text

    def set_destinations(self, source: str, destinations: List[Destination]) -> bool:
        return self._update_source(source, destinations=list(destinations))

    # ---- catálogo de servidores ---------------------------------------------------

    @property
    def servers(self) -> List[ServerConfig]:
        return list(self.config.servers)

    def server(self, name: str) -> Optional[ServerConfig]:
        return next((s for s in self.config.servers if s.name == name), None)

    def put_server(self, server: ServerConfig, previous_name: str = "") -> None:
        problems = server.errors()
        old = previous_name or server.name
        if any(s.name == server.name and s.name != old for s in self.config.servers):
            problems.append(f"Ya hay un servidor llamado «{server.name}».")
        if problems:
            raise ValueError(" ".join(problems))
        self.config.servers = [s for s in self.config.servers if s.name != old] + [server]
        for src in self.config.sources:  # los destinos que lo usan siguen al servidor
            for d in src.destinations:
                if not d.use_panel_connection and d.server == old:
                    d.server, d.url, d.user = server.name, server.url, server.user
        self._save_config()
        self.servers_changed.emit()
        self.sources_changed.emit()

    def server_users(self, name: str) -> List[str]:
        return [f"{src.name} › {d.name}" for src in self.config.sources for d in src.destinations
                if not d.use_panel_connection and d.server == name]

    def delete_server(self, name: str) -> None:
        users = self.server_users(name)
        if users:
            raise ValueError(f"No se puede quitar «{name}»: lo usan {', '.join(users)}.")
        self.config.servers = [s for s in self.config.servers if s.name != name]
        self._save_config()
        self.servers_changed.emit()

    def _browse_port(self, server: str):
        if not server:
            if self.wmls._port is None:
                raise PanelDisconnected("El panel Servidor WMLS no está conectado: conéctalo o elige un servidor "
                                        "del catálogo.")
            return self.wmls._port
        entry = self.server(server)
        if entry is None:
            raise ValueError(f"El servidor «{server}» no está en el catálogo.")
        return self._port_factory(entry.url, entry.user, self.password_for(entry) or "")

    def _background(self, work: Callable[[], object], done: Callable[[object], None]) -> None:
        """Ejecuta en el pool; done recibe el resultado o el texto del error, en el hilo de la interfaz."""
        def job() -> None:
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001 - se muestra al usuario
                result = describe_error(exc)
            self._done.emit(done, result)
        self._pool.start(_Job(job))

    def browse(self, server: str, kind: str, parents: tuple, done: Callable[[object], None]) -> None:
        """Lista (uid, nombre) de pozos, wellbores o logs del servidor; done recibe la lista o un error."""
        def work():
            ids = StoreClient(self._browse_port(server)).list_ids(ObjectType(kind), *parents)
            return [(i.uid, i.name) for i in ids]
        self._background(work, done)

    # ---- servidores en línea --------------------------------------------------------

    def servers_in_use(self) -> List[str]:
        """Servidores que usa algún destino: nombres del catálogo y "" para la conexión del panel."""
        names = []
        for src in self.config.sources:
            for d in src.destinations:
                key = "" if d.use_panel_connection else d.server
                if key not in names:
                    names.append(key)
        return names

    def health_of(self, server: str) -> ServerHealth:
        return self._health.get(server, ServerHealth(UNKNOWN))

    def check_servers(self, force: bool = False) -> None:
        """GetVersion a cada servidor en uso, en segundo plano. Tras un 401/403 no se insiste hasta que la
        contraseña cambie: 5 fallos seguidos bloquean la cuenta 15 minutos (spec §8.1)."""
        if self._health_busy and not force:
            return
        names = self.servers_in_use()
        if not names:
            return
        self._health_busy = True
        panel_port = self.wmls._port
        plan = []
        for name in names:
            if not name:
                plan.append((name, None, None))
                continue
            entry = self.server(name)
            password = self.password_for(entry) if entry else None
            plan.append((name, entry, password))

        def work():
            stamp = datetime.now().strftime("%H:%M:%S")
            out = {}
            for name, entry, password in plan:
                if not name:
                    port = panel_port
                    if port is None:
                        out[name] = ServerHealth(OFFLINE, None, "El panel Servidor WMLS no está conectado.", stamp)
                        continue
                elif entry is None:
                    out[name] = ServerHealth(OFFLINE, None, "El servidor ya no está en el catálogo.", stamp)
                    continue
                elif not password:
                    out[name] = ServerHealth(NO_PASSWORD, None, "Escribe la contraseña con «Contraseña…».", stamp)
                    continue
                elif self._auth_blocked.get(name) == f"{entry.secret_key}|{hash(password)}":
                    out[name] = ServerHealth(AUTH, None, "El servidor rechazó la contraseña; no se vuelve a probar "
                                             "hasta que la cambies (evita bloquear la cuenta).", stamp)
                    continue
                started = time.perf_counter()
                if name:
                    port = None
                try:
                    if name:
                        port = self._port_factory(entry.url, entry.user, password)
                    port.get_version()
                    out[name] = ServerHealth(ONLINE, int((time.perf_counter() - started) * 1000), "", stamp)
                except Exception as exc:  # noqa: BLE001 - se informa como estado
                    state = classify(exc)
                    if state == AUTH and name:
                        self._auth_blocked[name] = f"{entry.secret_key}|{hash(password)}"
                    out[name] = ServerHealth(state, None, describe_error(exc), stamp)
                finally:
                    close = getattr(port, "close", None) if name else None
                    if close:
                        close()
            return out

        def done(result) -> None:
            self._health_busy = False
            if isinstance(result, str):  # fallo inesperado de la comprobación misma: no rompe la interfaz
                logging.getLogger(__name__).warning("No se pudo comprobar los servidores: %s", result)
            if isinstance(result, dict):
                self._health.update(result)
                self.health.emit(dict(self._health))
        self._background(work, done)

    def create_log(self, server: str, well: str, wellbore: str, uid: str, name: str, profile_name: str,
                   done: Callable[[object], None], name_well: str = "", name_wellbore: str = "") -> None:
        """Crea el log al momento con todas las curvas del perfil (así cambiar los canales después no exige
        curvas nuevas en el log)."""
        profile = self.profile(profile_name)

        def work():
            if profile is None:
                raise ValueError("Elige un perfil de mapeo antes de crear el log.")
            curves = [o.Curve(profile.index_mnemonic, profile.index_unit, "date time" if profile.is_time else "double"),
                      *[o.Curve(c.mnemonic, c.unit) for c in profile.channels]]
            xml = o.log_xml(well, wellbore, uid, name or uid, (profile.index_mnemonic, profile.index_unit), curves, [],
                            index_type=o.TIME_INDEX if profile.is_time else o.DEPTH_INDEX,
                            name_well=name_well, name_wellbore=name_wellbore, null_value=WITS_NULL_TEXT)
            StoreClient(self._browse_port(server)).add(ObjectType.LOG, xml)
            return True
        self._background(work, self._announce(server, ("group", "log", well, wellbore), done))

    def _server_url(self, server: str) -> str:
        entry = self.server(server) if server else None
        return entry.url if entry else self.wmls.url

    def _announce(self, server: str, key: tuple, done: Callable[[object], None]) -> Callable[[object], None]:
        """Tras crear algo en el servidor, avisa a los árboles y listas que muestran ese nodo."""
        url = self._server_url(server)

        def wrapped(result) -> None:
            if result is True:
                self.remote_changed.emit(url, key)
            done(result)
        return wrapped

    def create_well(self, server: str, uid: str, name: str, done: Callable[[object], None]) -> None:
        def work():
            StoreClient(self._browse_port(server)).add(ObjectType.WELL, o.well_xml(uid, name,
                                                                                  time_zone=local_offset()))
            return True
        self._background(work, self._announce(server, ("root",), done))

    def create_wellbore(self, server: str, well: str, uid: str, name: str, name_well: str,
                        done: Callable[[object], None]) -> None:
        def work():
            StoreClient(self._browse_port(server)).add(ObjectType.WELLBORE,
                                                       o.wellbore_xml(well, uid, name, name_well=name_well))
            return True
        self._background(work, self._announce(server, ("well", well), done))

    # ---- contraseñas de otros servidores -------------------------------------

    def password_for(self, dest: Destination) -> Optional[str]:
        return self._session_passwords.get(dest.secret_key) or self.secrets.get(dest.secret_key)

    def set_password(self, dest: Destination, password: str, remember: bool) -> None:
        """remember: cifrada en este equipo (DPAPI); si no, solo durante esta sesión."""
        self._session_passwords[dest.secret_key] = password
        if remember:
            self.secrets.put(dest.secret_key, password)
        else:
            self.secrets.delete(dest.secret_key)
        self.passwords_changed.emit(dest.secret_key)
        QTimer.singleShot(0, lambda: self.check_servers(force=True))  # el estado en línea se ve al momento

    def test_destination(self, dest: Destination, password: Optional[str],
                         done: Callable[[bool, str], None]) -> None:
        """Prueba en segundo plano: conexión, cuenta, pozo, wellbore y si el log existe."""
        def work() -> None:
            try:
                if dest.use_panel_connection:
                    if self.wmls._port is None:
                        raise PanelDisconnected("El panel Servidor WMLS no está conectado.")
                    port = self.wmls._port
                else:
                    pwd = password or self.password_for(dest) or ""
                    port = self._port_factory(dest.url, dest.user, pwd)
                store = StoreClient(port)
                store.version()
                found = []
                for kind, query in ((ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=dest.well)),
                                    (ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, dest.well, uid=dest.wellbore)),
                                    (ObjectType.LOG, o.query_xml(ObjectType.LOG, dest.well, dest.wellbore, dest.log))):
                    r = port.get_from_store(kind, query, "returnElements=id-only")
                    found.append(r.result.ok and bool(object_ids(r.xml_out, kind.value)))
                if not found[0]:
                    raise ValueError(f"El pozo {dest.well} no existe en ese servidor.")
                if not found[1]:
                    raise ValueError(f"El wellbore {dest.wellbore} no existe en el pozo {dest.well}.")
                log = ("existe: se continuará después de su último índice" if found[2]
                       else "no existe: se creará con las curvas del perfil al iniciar")
                self._tested.emit(done, True, f"Conexión y cuenta correctas. El log {dest.log} {log}.")
            except Exception as exc:  # noqa: BLE001 - se muestra al usuario
                self._tested.emit(done, False, describe_error(exc))

        self._pool.start(_Job(work))

    # ---- herramientas de enlace -----------------------------------------------

    def _port_in_use(self, cfg: SourceConfig) -> Optional[str]:
        """Nombre de la fuente en marcha que ya usa el mismo puerto (serie o de escucha)."""
        for name in self._pipelines:
            other = self.source(name)
            if other is None or other.name == cfg.name:
                continue
            if cfg.kind == TransportKind.SERIAL and other.kind == TransportKind.SERIAL \
                    and other.serial_port.lower() == cfg.serial_port.lower():
                return name
            listening = (TransportKind.UDP, TransportKind.TCP_SERVER)
            if cfg.kind in listening and other.kind in listening and other.port == cfg.port:
                return name
        return None

    def test_link(self, cfg: SourceConfig, done: Callable[[LinkReport], None], seconds: float = 5.0) -> None:
        """Abre el transporte unos segundos sin enviar nada al servidor y resume lo que llegó."""
        busy = self._port_in_use(cfg)
        if busy:
            what = cfg.serial_port if cfg.kind == TransportKind.SERIAL else f"el puerto {cfg.port}"
            self._done.emit(done, LinkReport("busy", 0, 0, message=(
                f"La fuente «{busy}» ya usa {what}. Detenla para probar este enlace.")))
            return

        def work() -> None:
            chunks, statuses = [], []
            transport = self._factory(cfg)
            try:
                transport.start(chunks.append, lambda s, d: statuses.append((s, d)))
                time.sleep(seconds)
            finally:
                transport.stop()
            report = link_report(chunks, seconds)
            errors = [d for s, d in statuses if s == "error" and d]
            if report.verdict == "no_data" and errors:
                report.message = f"{errors[-1]} {report.message}"
            self._done.emit(done, report)

        self._pool.start(_Job(work))

    def detect_serial(self, port: str, done: Callable[[object], None]) -> None:
        """Prueba velocidades y formatos en segundo plano; done(SerialGuess | str con el motivo)."""
        busy = self._port_in_use(SourceConfig("", TransportKind.SERIAL, serial_port=port))
        if busy:
            self._done.emit(done, f"La fuente «{busy}» ya usa {port}. Detenla para detectar la velocidad.")
            return

        def work() -> None:
            try:
                guess = serial_tools.detect_serial(port)
            except Exception as exc:  # noqa: BLE001 - puerto ocupado, sin pyserial, permisos…
                guess = describe_error(exc)
            self._done.emit(done, guess if guess is not None else
                            f"No se encontraron tramas WITS0 en {port} con las velocidades comunes.")

        self._pool.start(_Job(work))

    # ---- arranque -------------------------------------------------------------

    def _start_problems(self, cfg: SourceConfig, profile: Optional[MappingProfile]) -> List[str]:
        problems = cfg.errors()
        if cfg.kind == TransportKind.SERIAL and not self.gate.allows(Module.SERIAL):
            problems.append(str(LicenseDenied(Module.SERIAL)))
        if profile is None:
            return problems
        dests = cfg.destinations
        if len(dests) > 1 and not self.gate.allows(Module.MULTI_SERVER):
            problems.append(f"Enviar a varios servidores: {LicenseDenied(Module.MULTI_SERVER)}")
        for d in dests:
            problems += [f"Destino «{d.name or '(sin nombre)'}»: {e}" for e in d.errors(profile)]
            if not d.use_panel_connection and not self.password_for(d):
                problems.append(f"Falta la contraseña de {d.server_label()} (destino «{d.name}»).")
        return problems

    @staticmethod
    def queue_key(source: str, dest: Destination) -> str:
        return f"{source}|{dest.name}|{dest.server_label()}|{dest.log}"

    def _sender(self, dest: Destination, profile: MappingProfile, source: str = "") -> DestinationSender:
        if dest.use_panel_connection:
            port = _PanelPort(self.wmls)
        else:
            port = _ServerPort(self._port_factory, dest, lambda d=dest: self.password_for(d))
        target = FeederTarget(dest.well, dest.wellbore, dest.log, dest.log_name or dest.log)
        buffer = None
        if self.spool is not None:
            buffer = SpoolBuffer(self.spool, self.queue_key(source, dest), time_index=profile.is_time)
            buffer.accepting = self._accepting
        cfg = self.source(source)
        channels = effective_channels(cfg or _NO_SOURCE, dest, profile)
        effective = routed(profile.only(channels), cfg.routes if cfg else [])
        effective = for_destination(effective, dest.units)  # unidades propias del destino
        feeder = LogFeeder(port, effective, target, DataObjectCap(),
                           index_offset=dest.depth_offset, buffer=buffer, definition=profile)
        review = None
        rp = review_profile(effective, dest.depth_offset) if dest.review_log else None
        if rp is not None:
            rbuffer = None
            if self.spool is not None:
                rbuffer = SpoolBuffer(self.spool, self.queue_key(source, dest) + "|repaso", time_index=True)
                rbuffer.accepting = self._accepting
            review = LogFeeder(port, rp, FeederTarget(dest.well, dest.wellbore, dest.review_uid,
                                                      f"{dest.log_name or dest.log} (repaso)"),
                               DataObjectCap(), buffer=rbuffer)

        def load_limits() -> None:  # límites de envío del servidor de este destino (GetCap)
            if dest.use_panel_connection and self.wmls.store is not None and self.wmls.store.capabilities:
                caps = self.wmls.store.capabilities
            else:
                caps = StoreClient(port).load_capabilities()
            feeder.limits = caps.limits("WMLS_UpdateInStore", "log") or DataObjectCap()
            if review is not None:
                review.limits = feeder.limits

        def load_zone() -> None:  # zona del pozo en el servidor; sin zona o si falla, la del equipo
            offset, problem = read_well_offset(lambda: WellService(port).well_time_zone(dest.well))
            if problem is not None:
                self.warning.emit(source, f"No se pudo leer la zona del pozo {dest.well}; "
                                          f"se usa la zona del equipo ({problem})")
            feeder.utc_offset_minutes = offset
            if review is not None:
                review.utc_offset_minutes = offset

        def before_prepare() -> None:
            load_limits()
            load_zone()

        return DestinationSender(dest, feeder, before_prepare=before_prepare, review=review)

    def start(self, name: str) -> None:
        cfg = self.source(name)
        if cfg is None or self.is_running(name):
            return
        profile = self.profile(cfg.profile_name)
        problems = self._start_problems(cfg, profile)
        if problems:
            self.error.emit(name, " ".join(problems))
            return
        if cfg.kind == TransportKind.SERIAL and cfg.auto_baud:
            self._start_with_detection(cfg, profile)
            return
        self._start_now(cfg, profile)

    def resume_on_open(self) -> List[str]:
        """
        Al abrir la app: arranca las transmisiones que estaban en marcha al cerrarla (no las detenidas
        a mano) y que tienen «Reanudar al abrir». Devuelve las que arrancaron.
        """
        resumed = []
        for cfg in list(self.config.sources):
            if not (cfg.resume_on_open and cfg.was_running) or self.is_running(cfg.name):
                continue
            problems = self._start_problems(cfg, self.profile(cfg.profile_name))
            if problems:
                text = " ".join(problems)
                self._audit_queue("TransmissionNotResumed", f"No se pudo reanudar al abrir: {text}", cfg.name, -1)
                self.error.emit(cfg.name, f"No se pudo reanudar al abrir: {text}")
                continue
            self.start(cfg.name)
            if self.is_running(cfg.name) or (cfg.kind == TransportKind.SERIAL and cfg.auto_baud):
                resumed.append(cfg.name)
                mode = "transmitiendo" if self.is_sending(cfg.name) else "recibiendo"
                self._audit_queue("TransmissionResumed", f"Reanudada al abrir la aplicación ({mode}).", cfg.name, 0)
        return resumed

    def _set_was_running(self, name: str, value: bool) -> None:
        cfg = self.source(name)
        if cfg is not None and cfg.was_running != value:
            cfg.was_running = value
            self._save_config()

    def _start_with_detection(self, cfg: SourceConfig, profile: Optional[MappingProfile]) -> None:
        """Velocidad automática: detecta velocidad y formato, los guarda y arranca con ellos."""
        self.status.emit(cfg.name, "connecting", f"Detectando velocidad en {cfg.serial_port}…")

        def detected(guess) -> None:
            if isinstance(guess, str) or guess is None:
                self.error.emit(cfg.name, guess or f"No se encontraron tramas WITS0 en {cfg.serial_port}.")
                return
            current = self.source(cfg.name)
            if current is None or self.is_running(cfg.name):
                return
            current.baudrate, current.bytesize = guess.baudrate, guess.bytesize
            current.parity, current.stopbits = guess.parity, guess.stopbits
            self._save_config()
            self.status.emit(cfg.name, "connecting", f"{cfg.serial_port}: {guess.baudrate} "
                                                     f"{guess.bytesize}{guess.parity}{guess.stopbits}")
            self._start_now(current, profile)

        self.detect_serial(cfg.serial_port, detected)

    def _start_now(self, cfg: SourceConfig, profile: Optional[MappingProfile]) -> None:
        senders: List[DestinationSender] = []
        if profile is not None and cfg.destinations:
            only_panel = all(d.use_panel_connection for d in cfg.destinations)
            if not (only_panel and self.wmls._port is None):  # sin conexión y sin otro servidor: monitoreo
                try:
                    senders = [self._sender(d, profile, cfg.name) for d in cfg.destinations]
                except Exception as exc:  # noqa: BLE001 - se recibe y graba; el envío se avisa
                    logging.getLogger(__name__).exception("No se pudo preparar el envío de %s", cfg.name)
                    self.error.emit(cfg.name, f"Se recibe y graba, pero no se pudo preparar el envío: {exc}")
                    senders = []
        self._launch(cfg, senders)

    def _launch(self, cfg: SourceConfig, senders: List[DestinationSender]) -> None:
        name = cfg.name
        pipeline = Pipeline(
            self._shared.transport(cfg), senders,
            on_raw=lambda b: self.raw.emit(name, b.decode("latin-1")),
            on_frame=lambda f: self.frame.emit(name, f),
            on_status=lambda s, d: self.status.emit(name, s, d),
            on_received=self._record_hook(name),
            on_warning=lambda m: self.warning.emit(name, m))
        self._pipelines[name] = pipeline
        self._set_was_running(name, True)
        pipeline.start()
        self.running_changed.emit(name, True)
        self._emit_state(name)
        if not self._timer.isActive():  # también en monitoreo: el pulso publica las métricas
            self._timer.start()

    def stop(self, name: str, manual: bool = True) -> None:
        """Detiene la fuente. `manual=False` al cerrar la app: así se reanuda al volver a abrirla."""
        pipeline = self._pipelines.pop(name, None)
        if pipeline is None:
            return
        if manual:
            self._set_was_running(name, False)
        self._end_backfill(name, pipeline, cancelled=True)
        pipeline.stop()
        pipeline.dispatch()
        for sender in pipeline.senders:  # lo que llegó y no se envió, una entrada por destino
            snap = sender.snapshot()
            if not_sent(snap) or snap.get("out_of_range"):
                self._audit_queue("RowsNotSent", not_sent_text(snap), f"{name} › {sender.destination.name}", -1)
        if pipeline.senders:
            # Lo que quedó en cola se intenta enviar antes de soltar la fuente.
            pipeline.dispatch()
            for sender in pipeline.senders:
                if sender.due() and id(sender) not in self._busy:
                    self._schedule(name, pipeline, sender)
        self.running_changed.emit(name, False)
        if not self._pipelines:
            self._timer.stop()
            self.flush_recording()

    def shared_with(self, name: str) -> List[str]:
        """Otras transmisiones recibiendo por la misma conexión que esta (mismo equipo y puerto)."""
        cfg = self.source(name)
        if cfg is None:
            return []
        key = endpoint_key(cfg)
        return [n for n in self._pipelines if n != name and self.source(n) and endpoint_key(self.source(n)) == key]

    def stop_all(self) -> None:
        """Al cerrar la app: detiene todo sin marcarlo como detenido a mano (se reanuda al abrir)."""
        for name in list(self._pipelines):
            self.stop(name, manual=False)

    # ---- envío ------------------------------------------------------------------

    def _schedule(self, name: str, pipeline: Pipeline, sender: DestinationSender, job=None) -> None:
        key = id(sender)
        self._busy.add(key)
        job = job or sender.send_once

        def work() -> None:
            try:
                job()
            finally:
                self._busy.discard(key)
                self._audit_auth(name, sender)
                self._emit_state(name, pipeline)

        self._pool.start(_Job(work))

    def pump_all(self) -> None:
        """Pulso del temporizador: graba, reparte tramas y lanza un envío por cada destino listo."""
        self.flush_recording()
        self._prune_recording()
        self._audit_not_sent_hourly()
        for name, pipeline in list(self._pipelines.items()):
            snapshot = pipeline.metrics.snapshot()
            self._audit_silence(name, snapshot)
            self.metrics.emit(name, snapshot)
            if not pipeline.senders:
                continue
            pipeline.dispatch()
            if name in self._backfills and pipeline.backfill_done:
                self._end_backfill(name, pipeline)
            for sender in pipeline.senders:
                if id(sender) in self._busy:
                    continue
                if sender.due():
                    self._schedule(name, pipeline, sender)
                elif self.spool is not None:  # esperando o detenido: lo recibido igual se guarda en disco
                    self._schedule(name, pipeline, sender, sender.persist)
            self._emit_state(name, pipeline)
        self.check_volume()

    # ---- grabación WITS0 ---------------------------------------------------------

    def _record_hook(self, name: str):
        recorder = self.recorder
        if recorder is None:
            return lambda f, t, r: None
        def hook(frame, received, raw) -> None:
            recorder.add(name, received, frame, raw)  # la grabación es siempre activa
        return hook

    def flush_recording(self) -> int:
        """Guarda en disco lo recibido desde el último pulso. Un fallo se avisa una vez y no detiene nada."""
        rec = self.recorder
        if rec is None:
            return 0
        saved = rec.flush()
        if rec.failed and not self._recording_alerted:
            self._recording_alerted = True
            self._audit_queue("RecordingFailed", f"No se pudo grabar lo recibido por WITS0: {rec.failed}. "
                              "La recepción y el envío siguen; lo nuevo no queda grabado.", "WITS0", -1)
            for name in self._pipelines:
                self.error.emit(name, f"No se pudo grabar lo recibido: {rec.failed}. La recepción sigue.")
        return saved

    def _prune_recording(self, force: bool = False) -> int:
        if self.recording is None:
            return 0
        now = self._clock()
        if not force and self._pruned_at is not None and now - self._pruned_at < PRUNE_EVERY_S:
            return 0
        self._pruned_at = now
        st = self.config.settings
        try:
            return self.recording.prune(datetime.now(timezone.utc), st.recording_days, st.recording_max_mb * 1024 * 1024)
        except Exception as exc:
            logging.getLogger(__name__).warning("No se pudo depurar la grabación WITS0: %s", exc)
            return 0

    def _audit_not_sent_hourly(self) -> None:
        """Cada hora, por destino transmitiendo: lo que no se envió, solo si cambió desde la última entrada."""
        now = self._clock()
        if self._not_sent_at is None:
            self._not_sent_at = now
            return
        if now - self._not_sent_at < PRUNE_EVERY_S:
            return
        self._not_sent_at = now
        for name, pipeline in self._pipelines.items():
            for sender in pipeline.senders:
                snap = sender.snapshot()
                key = f"{name} › {sender.destination.name}"
                total = not_sent(snap) + int(snap.get("out_of_range") or 0)
                if total and total != self._not_sent_seen.get(key):
                    self._not_sent_seen[key] = total
                    self._audit_queue("RowsNotSent", not_sent_text(snap) + " (resumen horario)", key, -1)

    def recording_summary(self, name: str) -> RecordingSummary:
        if self.recording is None:
            return RecordingSummary(0, None, None, 0)
        self.flush_recording()
        return self.recording.summary(name)

    def backfill_count(self, name: str, since: datetime) -> int:
        if self.recording is None:
            return 0
        self.flush_recording()
        return self.recording.count(name, since, datetime.now(timezone.utc))

    def _record_warning(self, name: str, text: str) -> None:
        if self.recording is not None:
            self.recording.add_event(name, datetime.now(timezone.utc), "warning", text)

    def _record_status(self, name: str, state: str, detail: str) -> None:
        notice = status_notice(state, detail)
        if notice and self.recording is not None:
            self.recording.add_event(name, datetime.now(timezone.utc), notice[0], notice[1])

    def export_session(self, name: str, path, header: str = "") -> int:
        """Todo lo recibido de la fuente, incluido lo que no se mostró en la consola durante una pausa."""
        self.flush_recording()
        return self.recording.export_full(name, Path(path), header) if self.recording is not None else 0

    def export_recording(self, name: str, path) -> int:
        self.flush_recording()
        return self.recording.export_raw(name, Path(path)) if self.recording is not None else 0

    def delete_recording(self, name: str) -> int:
        if self.recording is None:
            return 0
        self.flush_recording()
        n = self.recording.delete(name)
        self._audit_queue("RecordingDeleted", f"{n} tramas grabadas borradas.", name, -1)
        return n

    # ---- transmitir sin cortar la recepción --------------------------------------

    def can_transmit(self, name: str) -> List[str]:
        """Lo que falta para transmitir la fuente (vacío: se puede)."""
        cfg = self.source(name)
        if cfg is None:
            return [f"No existe la fuente «{name}»."]
        profile = self.profile(cfg.profile_name)
        problems = []
        if profile is None:
            problems.append("Elige un perfil de mapeo.")
        if not cfg.destinations:
            problems.append("Agrega un destino (servidor, pozo, wellbore y log).")
        if profile is not None and cfg.destinations:
            if all(d.use_panel_connection for d in cfg.destinations) and self.wmls._port is None:
                problems.append("Conéctate al servidor en el panel o usa un servidor del catálogo.")
            problems += [p for p in self._start_problems(cfg, profile) if p not in problems]
        return problems

    def transmit(self, name: str, since: Optional[datetime] = None) -> bool:
        """
        Empieza a enviar la fuente. Si ya recibe (monitoreo), no corta la recepción. Con `since`,
        primero envía lo grabado desde esa hora hasta este momento y después lo que va llegando.
        """
        problems = self.can_transmit(name)
        if problems:
            self.error.emit(name, " ".join(problems))
            return False
        cfg, pipeline = self.source(name), self._pipelines.get(name)
        if pipeline is not None and pipeline.senders:
            return True
        profile = self.profile(cfg.profile_name)
        if pipeline is None:
            self.start(name)
            pipeline = self._pipelines.get(name)
            if pipeline is None or not pipeline.senders:
                return False
            cut = datetime.now(timezone.utc)
        else:
            try:
                senders = [self._sender(d, profile, name) for d in cfg.destinations]
            except Exception as exc:  # noqa: BLE001 - un fallo al preparar no debe tumbar la interfaz
                logging.getLogger(__name__).exception("No se pudo preparar la transmisión de %s", name)
                self.error.emit(name, f"No se pudo empezar a transmitir: {exc}")
                return False
            cut = pipeline.add_senders(senders)
            self._set_was_running(name, True)
            if not self._timer.isActive():
                self._timer.start()
        if since is not None and self.recording is not None:
            self.flush_recording()
            total = self.recording.count(name, since, cut)
            if total:
                pipeline.backfill(self.recording.frames(name, since, cut), total)
                detail = (f"{total} tramas grabadas desde {since.astimezone().strftime('%d/%m %H:%M:%S')} "
                          f"hasta {cut.astimezone().strftime('%H:%M:%S')}")
                self._backfills[name] = detail
                self._audit_queue("BackfillStarted", f"Envío de lo grabado: {detail}.", name, 0)
        self._emit_state(name, pipeline)
        self.running_changed.emit(name, True)  # la interfaz pasa de «monitoreando» a «transmitiendo»
        return True

    def _end_backfill(self, name: str, pipeline: Pipeline, cancelled: bool = False) -> None:
        detail = self._backfills.pop(name, None)
        if detail is None:
            return
        if cancelled and not pipeline.backfill_done:
            left = pipeline.cancel_backfill()
            self._audit_queue("BackfillCancelled", f"Se detuvo el envío de lo grabado ({detail}); "
                              f"faltaron {left} tramas. Siguen grabadas.", name, -1)
        else:
            self._audit_queue("BackfillDone", f"Lo grabado se pasó a los destinos ({detail}).", name, 0)

    def stop_sending(self, name: str) -> None:
        """Deja de transmitir y sigue recibiendo y grabando. Lo que estaba en cola sigue en la cola."""
        pipeline = self._pipelines.get(name)
        if pipeline is None or not pipeline.senders:
            return
        self._end_backfill(name, pipeline, cancelled=True)
        pipeline.dispatch()
        senders = pipeline.remove_senders()
        for sender in senders:
            snap = sender.snapshot()
            if not_sent(snap) or snap.get("out_of_range"):
                self._audit_queue("RowsNotSent", not_sent_text(snap), f"{name} › {sender.destination.name}", -1)
            if id(sender) not in self._busy:  # lo pendiente pasa a disco o se intenta enviar
                self._schedule(name, pipeline, sender, sender.persist if self.spool is not None else sender.send_once)
        self._emit_state(name, pipeline)
        self.running_changed.emit(name, True)

    def _audit_silence(self, name: str, m: dict) -> None:
        """Auditoría de la fuente que deja de enviar tramas y de cuando vuelve (solo los cambios)."""
        silent = bool(m.get("silent"))
        if silent == (name in self._silent):
            return
        if silent:
            self._silent.add(name)
            message = (f"Sin tramas desde hace {m['last_age_s']:g} s (cadencia habitual "
                       f"{m['typical_s']:g} s).")
            operation, code = "SourceSilent", -1
        else:
            self._silent.discard(name)
            message, operation, code = "Volvieron a llegar tramas.", "SourceResumed", 1
        if self.audit is None:
            return
        cfg = self.source(name)
        self.audit.append(AuditEntry(
            time=datetime.now().astimezone().isoformat(timespec="seconds"), operation=operation,
            object_type="fuente WITS0", uid_well="", uid_wellbore="", uid=name, code=code, message=message,
            detail=TRANSPORT_LABELS[cfg.kind] if cfg else "", duration_ms=0, server=""))

    # ---- cola en disco ----------------------------------------------------------

    def _queue_dir(self) -> Path:
        return Path(self.spool.path).parent

    def check_volume(self, force: bool = False) -> Optional[VolumeReport]:
        """Mide la cola contra el espacio del disco (cada 10 s) y audita solo los cambios de nivel."""
        if self.spool is None:
            return None
        now = self._clock()
        if not force and self._volume_at is not None and now - self._volume_at < VOLUME_EVERY_S:
            return self.last_volume
        self._volume_at = now
        s = self.config.settings
        limits = QueueLimits(s.queue_warn_pct, s.queue_high_pct, s.queue_critical_pct,
                             int(s.queue_reserve_gb * 1024 ** 3))
        try:
            free = self._disk_usage(str(self._queue_dir())).free
        except OSError:
            return self.last_volume
        report = assess(self.spool.size_bytes(), free, limits)
        self.last_volume = report
        if report.accepting != self._accepting:
            self._accepting = report.accepting
            for pipeline in self._pipelines.values():
                for sender in pipeline.senders:
                    if hasattr(sender.feeder.buffer, "accepting"):
                        sender.feeder.buffer.accepting = report.accepting
        if report.level != self._volume_level:
            first, self._volume_level = self._volume_level is None, report.level
            if first and report.level == NORMAL:  # al abrir la app, una cola normal no es noticia
                self.volume.emit(report)
                return report
            op = _QUEUE_OPS[report.level]
            self._audit_queue(op, describe(report), "", 1 if report.level == NORMAL else -1)
        self.volume.emit(report)
        return report

    def _audit_auth(self, source: str, sender: DestinationSender) -> None:
        """Contraseña rechazada (401/403) y su recuperación: una entrada por cambio, no por reintento."""
        d = sender.destination
        key = (source, d.name)
        rejected = sender.state == AUTH
        audited = self.__dict__.setdefault("_auth_rejected", set())
        if rejected == (key in audited) or self.audit is None or (not rejected and sender.state != SENDER_READY):
            return
        (audited.add if rejected else audited.discard)(key)
        who = f"{d.user} @ {d.url}" if not d.use_panel_connection else "conexión del panel"
        self.audit.append(AuditEntry(
            time=datetime.now().astimezone().isoformat(timespec="seconds"),
            operation="AuthRejected" if rejected else "AuthAccepted", object_type="conexión", uid_well="",
            uid_wellbore="", uid=f"{source} › {d.name}", code=-1 if rejected else 1,
            message=sender.message if rejected else "", duration_ms=0, server=d.url,
            detail=(f"{who}: no se reintenta hasta cambiar la contraseña; lo recibido espera en la cola"
                    if rejected else f"{who}: contraseña aceptada, se reanuda el envío"),
            http_status=401 if rejected else 0))

    def _audit_queue(self, operation: str, detail: str, uid: str, code: int, message: str = "") -> None:
        if self.audit is None:
            return
        self.audit.append(AuditEntry(
            time=datetime.now().astimezone().isoformat(timespec="seconds"), operation=operation,
            object_type="cola", uid_well="", uid_wellbore="", uid=uid, code=code, message=message,
            detail=detail, duration_ms=0, server=""))

    def _keys(self, source: str, dest: Optional[str] = None) -> List[str]:
        cfg = self.source(source)
        return [self.queue_key(source, d) for d in (cfg.destinations if cfg else []) if dest in (None, d.name)]

    def queued(self, source: str, dest: Optional[str] = None) -> int:
        """Filas pendientes en disco de la fuente (o de un destino), esté o no recibiendo."""
        if self.spool is None:
            return 0
        return sum(self.spool.summary(k).rows for k in self._keys(source, dest))

    def discard_queue(self, source: str, dest: Optional[str] = None) -> int:
        if self.spool is None:
            return 0
        n = sum(self.spool.discard(k) for k in self._keys(source, dest))
        if n:
            self._audit_queue("QueueDiscarded", f"{n} filas descartadas de la cola", source, -1,
                              f"Destino «{dest}»" if dest else "Todos los destinos")
        self.spool.vacuum_if_empty()
        return n

    def _sender_of(self, source: str, dest: str) -> Optional[DestinationSender]:
        pipeline = self._pipelines.get(source)
        return next((s for s in (pipeline.senders if pipeline else []) if s.destination.name == dest), None)

    def set_aside(self, source: str, dest: str) -> int:
        sender = self._sender_of(source, dest)
        if sender is None:
            return 0
        error = sender.message
        n = sender.set_aside()
        self._audit_queue("QueueSetAside", f"{n} filas apartadas a cuarentena", f"{source} › {dest}", -1, error)
        self.pump_all()
        return n

    def discard_next(self, source: str, dest: str) -> int:
        sender = self._sender_of(source, dest)
        if sender is None:
            return 0
        error = sender.message
        n = sender.discard_next()
        self._audit_queue("QueueDiscarded", f"{n} filas del lote rechazado descartadas", f"{source} › {dest}", -1,
                          error)
        self.pump_all()
        return n

    def retry_destination(self, source: str, destination: str) -> None:
        pipeline = self._pipelines.get(source)
        for sender in pipeline.senders if pipeline else []:
            if sender.destination.name == destination:
                sender.retry()
        self.pump_all()

    def _emit_state(self, name: str, pipeline: Optional[Pipeline] = None) -> None:
        pipeline = pipeline or self._pipelines.get(name)
        if pipeline is None:
            return
        state = {"mode": "send" if pipeline.senders else "monitor", "queued": pipeline.queued,
                 "backfill_left": pipeline.backfill_left, "backfill_total": pipeline.backfill_total,
                 "frames": pipeline.assembler.stats.frames,
                 "discarded_bytes": pipeline.assembler.stats.discarded_bytes,
                 "destinations": [s.snapshot() for s in pipeline.senders]}
        if pipeline.senders:  # resumen del primer destino (texto de estado del panel)
            first = pipeline.senders[0]
            state.update(asdict(first.feeder.stats), pending=first.snapshot()["pending"],
                         log=first.feeder.target.log_uid)
        self.send_state.emit(name, state)

    def wait(self, msecs: int = 30000) -> bool:
        return self._pool.waitForDone(msecs)
