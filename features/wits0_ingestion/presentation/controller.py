"""
Controlador de fuentes WITS0 y perfiles de mapeo. Mantiene la configuración,
arranca y detiene las fuentes y envía al DataStore con la conexión del panel
Servidor WMLS. No crea widgets.
"""
from dataclasses import asdict
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import MappingProfile
from features.wits0_ingestion.adapters.transports import make_transport
from features.wits0_ingestion.application.pipeline import Pipeline
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.presentation.witsml_controller import WitsmlController, describe_error
from shared.config_store import ConfigStore
from shared.licensing import AllowAllGate, LicenseDenied, LicenseGate, Module

PUMP_INTERVAL_MS = 1000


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
    _prepared = Signal(str, object)   # interno: el log destino está listo (vuelve al hilo de la interfaz)

    def __init__(self, store: ConfigStore, wmls: WitsmlController, *,
                 transport_factory=None) -> None:
        super().__init__()
        self.store, self.wmls = store, wmls
        self.config = store.load()
        self._factory = transport_factory or (
            lambda cfg: make_transport(cfg, reconnect_seconds=self.config.settings.reconnect_s))
        self._pipelines: Dict[str, Pipeline] = {}
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(1)  # envíos en orden, uno a la vez
        self._timer = QTimer(self)
        self._timer.setInterval(self.config.settings.send_interval_ms or PUMP_INTERVAL_MS)
        self._timer.timeout.connect(self.pump_all)
        self._prepared.connect(self._on_prepared)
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

    def start(self, name: str) -> None:
        cfg = self.source(name)
        if cfg is None or self.is_running(name):
            return
        problems = cfg.errors()
        if cfg.kind == TransportKind.SERIAL and not self.gate.allows(Module.SERIAL):
            problems = [str(LicenseDenied(Module.SERIAL))]
        if problems:
            self.error.emit(name, " ".join(problems))
            return
        profile = self.profile(cfg.profile_name)
        feeder = self._make_feeder(cfg, profile)
        if feeder is None:
            self._launch(cfg, profile, None)
            return

        def prepare() -> None:
            try:
                feeder.prepare()
            except Exception as exc:
                self.error.emit(name, f"No se pudo preparar el log destino: {describe_error(exc)}")
                return
            self._prepared.emit(name, feeder)

        self._pool.start(_Job(prepare))

    def _on_prepared(self, name: str, feeder: LogFeeder) -> None:
        cfg = self.source(name)
        if cfg is not None and not self.is_running(name):
            self._launch(cfg, feeder.profile, feeder)

    def _make_feeder(self, cfg: SourceConfig, profile: Optional[MappingProfile]) -> Optional[LogFeeder]:
        port, store = self.wmls._port, self.wmls.store
        if port is None or store is None or profile is None or not cfg.target_log:
            return None
        caps = store.capabilities
        limits = caps.limits("WMLS_UpdateInStore", "log") if caps else None
        target = FeederTarget(cfg.target_well, cfg.target_wellbore, cfg.target_log,
                              cfg.target_log_name or cfg.target_log)
        return LogFeeder(port, profile, target, limits or DataObjectCap())

    def _launch(self, cfg: SourceConfig, profile: Optional[MappingProfile], feeder: Optional[LogFeeder]) -> None:
        name = cfg.name
        pipeline = Pipeline(
            self._factory(cfg), feeder,
            on_raw=lambda b: self.raw.emit(name, b.decode("latin-1")),
            on_frame=lambda f: self.frame.emit(name, f),
            on_status=lambda s, d: self.status.emit(name, s, d))
        self._pipelines[name] = pipeline
        pipeline.start()
        self.running_changed.emit(name, True)
        self._emit_state(name)
        if feeder is not None and not self._timer.isActive():
            self._timer.start()

    def stop(self, name: str) -> None:
        pipeline = self._pipelines.pop(name, None)
        if pipeline is None:
            return
        pipeline.stop()
        if pipeline.feeder is not None:
            # Lo que quedó en cola se envía antes de soltar la fuente.
            self._pool.start(_Job(lambda: (pipeline.pump(), self._emit_state(name, pipeline))))
        self.running_changed.emit(name, False)
        if not any(p.feeder for p in self._pipelines.values()):
            self._timer.stop()

    def stop_all(self) -> None:
        for name in list(self._pipelines):
            self.stop(name)

    def pump_all(self) -> None:
        for name, pipeline in list(self._pipelines.items()):
            if pipeline.feeder is None:
                continue

            def work(n=name, p=pipeline) -> None:
                try:
                    p.pump()
                except Exception as exc:  # red caída, timeout: se reintenta en el siguiente pulso
                    p.feeder.stats.last_error = describe_error(exc)
                self._emit_state(n, p)

            self._pool.start(_Job(work))

    def _emit_state(self, name: str, pipeline: Optional[Pipeline] = None) -> None:
        pipeline = pipeline or self._pipelines.get(name)
        if pipeline is None:
            return
        feeder = pipeline.feeder
        state = {"mode": "send" if feeder else "monitor", "queued": pipeline.queued,
                 "frames": pipeline.assembler.stats.frames,
                 "discarded_bytes": pipeline.assembler.stats.discarded_bytes}
        if feeder:
            state.update(asdict(feeder.stats), pending=feeder.pending, log=feeder.target.log_uid)
        self.send_state.emit(name, state)

    def wait(self, msecs: int = 30000) -> bool:
        return self._pool.waitForDone(msecs)
