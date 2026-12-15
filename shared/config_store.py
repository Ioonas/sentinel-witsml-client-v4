"""
Configuración local de la aplicación en JSON: fuentes WITS0, perfiles de mapeo
y la URL y cuenta del servidor. Nunca guarda el secreto de la cuenta WMLS.
"""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

VERSION = 1


@dataclass
class AppConfig:
    sources: List[SourceConfig] = field(default_factory=list)
    profiles: List[MappingProfile] = field(default_factory=list)
    server_url: str = ""
    server_user: str = ""


def _profile(d: dict) -> MappingProfile:
    d = dict(d)
    d["channels"] = [ChannelMapping(**c) for c in d.get("channels", [])]
    d["time_source"] = TimeSource(d.get("time_source", TimeSource.CLOCK.value))
    return MappingProfile(**d)


def _source(d: dict) -> SourceConfig:
    d = dict(d)
    d["kind"] = TransportKind(d["kind"])
    return SourceConfig(**d)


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
