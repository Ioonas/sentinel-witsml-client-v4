"""
Configuración local de la aplicación en JSON: fuentes WITS0, perfiles de mapeo
y la URL y cuenta del servidor. Nunca guarda el secreto de la cuenta WMLS.
"""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse
from typing import List

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource, migrate_channel
from features.channel_mapping.domain.routing import ChannelRoute
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

VERSION = 1
THEMES = ("dark", "light")


@dataclass
class Settings:
    request_timeout_s: int = 60     # tiempo de espera de cada solicitud WMLS
    send_interval_ms: int = 1000    # cada cuánto se envían los lotes de las fuentes WITS0
    reconnect_s: int = 3            # espera antes de reconectar una fuente TCP
    theme: str = "dark"
    dls_warn_per_30m: float = 10.0  # umbral de dogleg sospechoso al revisar un survey (°/30 m)
    # Cola de transmisión (docs/cola-de-transmision.md): crece según haga falta; alertas por volumen.
    queue_dir: str = ""             # vacío: junto a config.json
    queue_warn_pct: int = 50
    queue_high_pct: int = 75
    queue_critical_pct: int = 90
    queue_reserve_gb: float = 2.0   # espacio libre que nunca usa la cola
    audit_compress_days: int = 7    # la auditoría más vieja pasa a .gz mensuales
    # Grabación WITS0 (docs/grabacion-wits0.md): siempre activa; todo lo que llega, sin mapear.
    recording_days: int = 14
    recording_max_mb: int = 2048
    start_with_windows: bool = False  # abrir la app al iniciar sesión en Windows
    guide_seen: bool = False          # la guía de primeros pasos ya se mostró una vez
    last_server: str = ""             # último servidor elegido para un destino (se propone el siguiente)

    def errors(self) -> List[str]:
        errors = []
        if not 5 <= self.request_timeout_s <= 600:
            errors.append("El tiempo de espera debe estar entre 5 y 600 segundos.")
        if not 250 <= self.send_interval_ms <= 60000:
            errors.append("El intervalo de envío debe estar entre 250 ms y 60 s.")
        if not 1 <= self.reconnect_s <= 300:
            errors.append("La espera para reconectar debe estar entre 1 y 300 segundos.")
        if not 1 <= self.dls_warn_per_30m <= 50:
            errors.append("El umbral de dogleg debe estar entre 1 y 50 °/30 m.")
        if not 1 <= self.queue_warn_pct < self.queue_high_pct < self.queue_critical_pct <= 99:
            errors.append("Los niveles de la cola deben ir de menor a mayor: aviso < alto < crítico ≤ 99 %.")
        if not 0.1 <= self.queue_reserve_gb <= 100:
            errors.append("La reserva de disco debe estar entre 0.1 y 100 GB.")
        if not 1 <= self.audit_compress_days <= 365:
            errors.append("Los días para comprimir la auditoría deben estar entre 1 y 365.")
        if not 1 <= self.recording_days <= 365:
            errors.append("Los días de grabación deben estar entre 1 y 365.")
        if not 50 <= self.recording_max_mb <= 100000:
            errors.append("El tamaño de la grabación debe estar entre 50 MB y 100 000 MB.")
        if self.theme not in THEMES:
            errors.append(f"El tema debe ser uno de: {', '.join(THEMES)}.")
        return errors


@dataclass
class AppConfig:
    sources: List[SourceConfig] = field(default_factory=list)
    profiles: List[MappingProfile] = field(default_factory=list)
    server_url: str = ""
    server_user: str = ""
    settings: Settings = field(default_factory=Settings)
    servers: List[ServerConfig] = field(default_factory=list)  # catálogo de servidores de destino


def _profile(d: dict) -> MappingProfile:
    d = dict(d)
    d["channels"] = [migrate_channel(ChannelMapping(**c)) for c in d.get("channels", [])]
    d["time_source"] = TimeSource(d.get("time_source", TimeSource.CLOCK.value))
    return MappingProfile(**d)


def _source(d: dict) -> SourceConfig:
    d = dict(d)
    d["kind"] = TransportKind(d["kind"])
    d["destinations"] = [Destination(**x) for x in d.get("destinations", [])]
    d["routes"] = [ChannelRoute(**x) for x in d.get("routes", [])]  # configuraciones viejas: sin rutas
    return SourceConfig(**d)  # migra target_* a un destino «Principal» si hace falta


def link_servers(config: AppConfig) -> int:
    """Enlaza al catálogo los destinos con URL propia que aún no lo están (crea la entrada si falta)."""
    linked = 0
    for source in config.sources:
        for d in source.destinations:
            if d.use_panel_connection or d.server:
                continue
            match = next((s for s in config.servers if s.url == d.url and s.user == d.user), None)
            if match is None:
                base = urlparse(d.url).hostname or d.url or "servidor"
                names = {s.name for s in config.servers}
                name, n = base, 2
                while name in names:
                    name, n = f"{base} ({n})", n + 1
                match = ServerConfig(name, d.url, d.user)
                config.servers.append(match)
            d.server = match.name
            linked += 1
    return linked


def _known_fields(values: dict) -> dict:
    """Solo las claves que el modelo conoce: una configuración vieja con claves retiradas carga igual."""
    return {k: v for k, v in values.items() if k in Settings.__dataclass_fields__}


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            config = AppConfig(
                sources=[_source(s) for s in data.get("sources", [])],
                profiles=[_profile(p) for p in data.get("profiles", [])],
                server_url=data.get("server_url", ""),
                server_user=data.get("server_user", ""),
                settings=Settings(**_known_fields(data.get("settings", {}))),
                servers=[ServerConfig(**x) for x in data.get("servers", [])],
            )
            link_servers(config)
            return config
        except (ValueError, TypeError, KeyError):
            # Archivo dañado: se aparta para revisarlo y se arranca con valores por omisión.
            self.path.replace(self.path.with_name(self.path.name + ".corrupto"))
            return AppConfig()

    def save(self, config: AppConfig) -> None:
        data = {"version": VERSION, **asdict(config)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        tmp.replace(self.path)  # escritura atómica: no deja un archivo a medias
