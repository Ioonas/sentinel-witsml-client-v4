"""
Controlador de fuentes WITS0 y perfiles de mapeo. Mantiene la configuración,
arranca y detiene las fuentes y envía a cada destino (la conexión del panel
Servidor WMLS u otro servidor) con su propio emisor en paralelo. No crea widgets.
"""
import time
from datetime import datetime
from dataclasses import asdict
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import MappingProfile
from features.wits0_ingestion.adapters import serial_tools
from features.wits0_ingestion.adapters.transports import make_transport
from features.wits0_ingestion.domain.frames import FrameAssembler
from features.wits0_ingestion.domain.link_check import LinkReport, link_report
from features.wits0_ingestion.application.fanout import DestinationSender
from features.wits0_ingestion.application.pipeline import Pipeline
from features.wits0_ingestion.domain.destinations import Destination
from features.audit.domain.entry import AuditEntry
from features.wits0_ingestion.domain.sources import TRANSPORT_LABELS, SourceConfig, TransportKind
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.presentation.witsml_controller import WitsmlController, describe_error
from shared.config_store import ConfigStore
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import object_ids
from shared.licensing import AllowAllGate, LicenseDenied, LicenseGate, Module
from shared.secret_store import MemorySecretStore, SecretStore

PUMP_INTERVAL_MS = 1000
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


class Wits0Controller(QObject):
    profiles_changed = Signal()
    sources_changed = Signal()
    raw = Signal(str, str)            # fuente, texto recibido
    frame = Signal(str, object)       # fuente, {código: valor}
    status = Signal(str, str, str)    # fuente, estado del transporte, detalle
    running_changed = Signal(str, bool)
    send_state = Signal(str, object)  # fuente, dict con contadores y modo
    error = Signal(str, str)          # fuente, mensaje
    _tested = Signal(object, bool, str)  # interno: (callback, ok, mensaje) de vuelta al hilo de la interfaz
    _done = Signal(object, object)        # interno: (callback, resultado) de vuelta al hilo de la interfaz
    metrics = Signal(str, object)         # fuente, métricas en vivo (StreamMetrics.snapshot)

    def __init__(self, store: ConfigStore, wmls: WitsmlController, *,
                 transport_factory=None, port_factory=None, secrets: Optional[SecretStore] = None,
                 audit=None) -> None:
        super().__init__()
        self.store, self.wmls = store, wmls
        self.config = store.load()
        self._factory = transport_factory or (
            lambda cfg: make_transport(cfg, reconnect_seconds=self.config.settings.reconnect_s))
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

    # ---- últimas tramas (para el asistente de mapeo) ---------------------------

    def _remember_frame(self, name: str, frame: object) -> None:
        self._last_frames.setdefault(name, {}).update(frame)

    def last_frame(self, name: str) -> Dict[str, str]:
        """Último valor recibido de cada código de la fuente (acumula tramas parciales)."""
        return dict(self._last_frames.get(name, {}))

    def frame_sources(self) -> List[str]:
        return sorted(self._last_frames)

    # ---- preferencias -------------------------------------------------------

    def save_settings(self, settings, server_url: str, server_user: str) -> None:
        problems = settings.errors()
        if problems:
            raise ValueError(" ".join(problems))
        self.config.settings = settings
        self.config.server_url, self.config.server_user = server_url, server_user
        self.store.save(self.config)
        self._timer.setInterval(settings.send_interval_ms)

    def remember_server(self, url: str, user: str) -> None:
        """Recuerda la última URL y cuenta usadas (nunca el secreto)."""
        if (url, user) != (self.config.server_url, self.config.server_user):
            self.config.server_url, self.config.server_user = url, user
            self.store.save(self.config)

    # ---- perfiles -----------------------------------------------------------

    @property
    def profiles(self) -> List[MappingProfile]:
        return self.config.profiles

    def profile(self, name: str) -> Optional[MappingProfile]:
        return next((p for p in self.config.profiles if p.name == name), None)

    def put_profile(self, profile: MappingProfile, previous_name: str = "") -> None:
        """Agrega o reemplaza un perfil en memoria (sin guardar)."""
        key = previous_name or profile.name
        self.config.profiles = [p for p in self.config.profiles if p.name not in (key, profile.name)] + [profile]
        self.profiles_changed.emit()

    def import_items(self, profiles: List[MappingProfile], sources: List[SourceConfig]) -> None:
        """Agrega perfiles y fuentes ya renombrados (plan de importación) y guarda una sola vez."""
        self.config.profiles = [*self.config.profiles, *profiles]
        self.config.sources = [*self.config.sources, *sources]
        self.store.save(self.config)
        self.profiles_changed.emit()
        self.sources_changed.emit()

    def save_profile_by_name(self, name: str) -> None:
        if self.profile(name) is None:
            raise ValueError(f"No existe el perfil {name}.")
        self.store.save(self.config)

    def delete_profile(self, name: str) -> None:
        self.config.profiles = [p for p in self.config.profiles if p.name != name]
        self.store.save(self.config)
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
        self.config.sources = [s for s in self.config.sources if s.name not in (key, cfg.name)] + [cfg]
        self.store.save(self.config)
        self.sources_changed.emit()

    def delete_source(self, name: str) -> None:
        if self.is_running(name):
            raise ValueError("Detén la fuente antes de eliminarla.")
        self.config.sources = [s for s in self.config.sources if s.name != name]
        self.store.save(self.config)
        self.sources_changed.emit()

    # ---- ejecución ----------------------------------------------------------

    def running_names(self) -> List[str]:
        return list(self._pipelines)

    def sending_names(self) -> List[str]:
        return [n for n, p in self._pipelines.items() if p.feeder is not None]

    def is_running(self, name: str) -> bool:
        return name in self._pipelines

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

    def inject_test_frame(self, name: str) -> None:
        """Trama de prueba en la consola y la tabla de la fuente; nunca se envía al servidor."""
        codes = self._last_frames.get(name) or {"0108": "1250.00", "0110": "1250.00", "0113": "15.4",
                                                "0116": "8.5", "0121": "4200"}
        data = ("&&\r\n" + "".join(f"{c}{v}\r\n" for c, v in sorted(codes.items())) + "!!\r\n").encode()
        pipeline = self._pipelines.get(name)
        if pipeline is not None:
            pipeline.inject(data)
            return
        self.raw.emit(name, "[prueba] " + data.decode())
        for frame in FrameAssembler().feed(data):
            self.frame.emit(name, frame)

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

    def _sender(self, dest: Destination, profile: MappingProfile) -> DestinationSender:
        if dest.use_panel_connection:
            port = _PanelPort(self.wmls)
        else:
            port = _ServerPort(self._port_factory, dest, lambda d=dest: self.password_for(d))
        target = FeederTarget(dest.well, dest.wellbore, dest.log, dest.log_name or dest.log)
        feeder = LogFeeder(port, profile.subset(dest.channels), target, DataObjectCap(),
                           index_offset=dest.depth_offset)

        def load_limits() -> None:  # límites de envío del servidor de este destino (GetCap)
            if dest.use_panel_connection and self.wmls.store is not None and self.wmls.store.capabilities:
                caps = self.wmls.store.capabilities
            else:
                caps = StoreClient(port).load_capabilities()
            feeder.limits = caps.limits("WMLS_UpdateInStore", "log") or DataObjectCap()

        return DestinationSender(dest, feeder, before_prepare=load_limits)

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
            self.store.save(self.config)
            self.status.emit(cfg.name, "connecting", f"{cfg.serial_port}: {guess.baudrate} "
                                                     f"{guess.bytesize}{guess.parity}{guess.stopbits}")
            self._start_now(current, profile)

        self.detect_serial(cfg.serial_port, detected)

    def _start_now(self, cfg: SourceConfig, profile: Optional[MappingProfile]) -> None:
        senders: List[DestinationSender] = []
        if profile is not None and cfg.destinations:
            only_panel = all(d.use_panel_connection for d in cfg.destinations)
            if not (only_panel and self.wmls._port is None):  # sin conexión y sin otro servidor: monitoreo
                senders = [self._sender(d, profile) for d in cfg.destinations]
        self._launch(cfg, senders)

    def _launch(self, cfg: SourceConfig, senders: List[DestinationSender]) -> None:
        name = cfg.name
        pipeline = Pipeline(
            self._factory(cfg), senders,
            on_raw=lambda b: self.raw.emit(name, b.decode("latin-1")),
            on_frame=lambda f: self.frame.emit(name, f),
            on_status=lambda s, d: self.status.emit(name, s, d))
        self._pipelines[name] = pipeline
        pipeline.start()
        self.running_changed.emit(name, True)
        self._emit_state(name)
        if not self._timer.isActive():  # también en monitoreo: el pulso publica las métricas
            self._timer.start()

    def stop(self, name: str) -> None:
        pipeline = self._pipelines.pop(name, None)
        if pipeline is None:
            return
        pipeline.stop()
        if pipeline.senders:
            # Lo que quedó en cola se intenta enviar antes de soltar la fuente.
            pipeline.dispatch()
            for sender in pipeline.senders:
                if sender.due() and id(sender) not in self._busy:
                    self._schedule(name, pipeline, sender)
        self.running_changed.emit(name, False)
        if not self._pipelines:
            self._timer.stop()

    def stop_all(self) -> None:
        for name in list(self._pipelines):
            self.stop(name)

    # ---- envío ------------------------------------------------------------------

    def _schedule(self, name: str, pipeline: Pipeline, sender: DestinationSender) -> None:
        key = id(sender)
        self._busy.add(key)

        def work() -> None:
            try:
                sender.send_once()
            finally:
                self._busy.discard(key)
                self._emit_state(name, pipeline)

        self._pool.start(_Job(work))

    def pump_all(self) -> None:
        """Pulso del temporizador: reparte tramas y lanza un envío por cada destino listo."""
        for name, pipeline in list(self._pipelines.items()):
            snapshot = pipeline.metrics.snapshot()
            self._audit_silence(name, snapshot)
            self.metrics.emit(name, snapshot)
            if not pipeline.senders:
                continue
            pipeline.dispatch()
            for sender in pipeline.senders:
                if id(sender) not in self._busy and sender.due():
                    self._schedule(name, pipeline, sender)
            self._emit_state(name, pipeline)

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
