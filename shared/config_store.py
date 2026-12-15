"""
Configuración local de la aplicación en JSON: fuentes WITS0, perfiles de mapeo
y la URL y cuenta del servidor. Nunca guarda el secreto de la cuenta WMLS.
"""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

VERSION = 1
THEMES = ("dark", "light")


@dataclass
class Settings:
    request_timeout_s: int = 60     # tiempo de espera de cada solicitud WMLS
    send_interval_ms: int = 1000    # cada cuánto se envían los lotes de las fuentes WITS0
    reconnect_s: int = 3            # espera antes de reconectar una fuente TCP
    theme: str = "dark"

    def errors(self) -> List[str]:
        errors = []
        if not 5 <= self.request_timeout_s <= 600:
            errors.append("El tiempo de espera debe estar entre 5 y 600 segundos.")
        if not 250 <= self.send_interval_ms <= 60000:
            errors.append("El intervalo de envío debe estar entre 250 ms y 60 s.")
        if not 1 <= self.reconnect_s <= 300:
            errors.append("La espera para reconectar debe estar entre 1 y 300 segundos.")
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


def _profile(d: dict) -> MappingProfile:
    d = dict(d)
    d["channels"] = [ChannelMapping(**c) for c in d.get("channels", [])]
    d["time_source"] = TimeSource(d.get("time_source", TimeSource.CLOCK.value))
    return MappingProfile(**d)


def _source(d: dict) -> SourceConfig:
    d = dict(d)
    d["kind"] = TransportKind(d["kind"])
    d["destinations"] = [Destination(**x) for x in d.get("destinations", [])]
    source = SourceConfig(**d)
    if not source.destinations and source.target_log:
        # Configuración anterior a la fase de varios destinos: un solo log con la conexión del panel.
        source.destinations = [Destination("Principal", True, well=source.target_well,
                                           wellbore=source.target_wellbore, log=source.target_log,
                                           log_name=source.target_log_name)]
    return source


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return AppConfig(
                sources=[_source(s) for s in data.get("sources", [])],
                profiles=[_profile(p) for p in data.get("profiles", [])],
                server_url=data.get("server_url", ""),
                server_user=data.get("server_user", ""),
                settings=Settings(**data.get("settings", {})),
            )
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
