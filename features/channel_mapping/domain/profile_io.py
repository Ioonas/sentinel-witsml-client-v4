"""
Exportar e importar perfiles de mapeo, y convertir los del cliente anterior. Dominio puro.

Formato v4: {"format": FORMAT, "version": 1, "profiles": [perfil, ...]} con los campos de
MappingProfile. Formato del cliente anterior (archivos «2.0», CSV o su base SQLite): filas
con channel, source_channel, mnemonic, uom, description, index_role y offset.
"""
from dataclasses import asdict, dataclass, field, replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from features.channel_mapping.domain.catalog import legacy_native_unit
from features.channel_mapping.domain.conversion import conversion, convert, same_base
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource, migrate_channel
from features.wits0_ingestion.domain.sources import SourceConfig
from features.witsml_transmission.domain import units

FORMAT = "sentinel-witsml-client-v4/mapping-profiles"
VERSION = 1

# Unidades del cliente anterior → diccionario WITSML 1.4.1.1 (en minúsculas para comparar).
_UNIT_ALIASES = {
    "unitless": "Euc", "none": "Euc", "": "", "deg": "dega", "degree": "dega", "degrees": "dega",
    "ft/hr": "ft/h", "m/hr": "m/h", "hr": "h", "hrs": "h", "spm": "1/min", "ppg": "lbm/galUS",
    "gpm": "galUS/min", "klbs": "klbf", "klb": "klbf", "ton": "Mgf", "tons": "Mgf", "lpm": "L/min",
    "degf": "degF", "degc": "degC", "sg": "g/cm3", "ft-lbf": "ft.lbf", "ft.lbs": "ft.lbf", "kft.lbf": "kft.lbf",
    "deg/30m": "dega/30m", "deg/100ft": "dega/100ft",
}


class ProfileFormatError(ValueError):
    """El archivo no es de perfiles de mapeo o no se puede leer; el mensaje se muestra al usuario."""


@dataclass
class ImportResult:
    profiles: List[MappingProfile] = field(default_factory=list)
    sources: List[SourceConfig] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


@dataclass
class PlannedProfile:
    profile: MappingProfile
    original_name: str
    problems: List[str]

    @property
    def name(self) -> str:
        return self.profile.name


@dataclass
class ImportPlan:
    profiles: List[PlannedProfile]
    sources: List[SourceConfig]
    notes: List[str]


# ---- v4 ---------------------------------------------------------------------------

def export_profiles(profiles: Iterable[MappingProfile]) -> dict:
    out = []
    for p in profiles:
        d = asdict(p)
        d["time_source"] = p.time_source.value
        out.append(d)
    return {"format": FORMAT, "version": VERSION, "profiles": out}


def import_v4(data: dict) -> ImportResult:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ProfileFormatError("El archivo no es de perfiles de mapeo de Sentinel WITSML Client.")
    if data.get("version") != VERSION:
        raise ProfileFormatError(f"Versión de archivo {data.get('version')} no admitida (se espera {VERSION}).")
    profiles = []
    try:
        for d in data.get("profiles", []):
            d = dict(d)
            d["channels"] = [migrate_channel(ChannelMapping(**c)) for c in d.get("channels", [])]
            d["time_source"] = TimeSource(d.get("time_source", TimeSource.CLOCK.value))
            profiles.append(MappingProfile(**d))
    except (TypeError, ValueError) as exc:
        raise ProfileFormatError(f"Perfil con campos no válidos: {exc}") from exc
    return ImportResult(profiles)


# ---- cliente anterior -------------------------------------------------------------------

def legacy_unit(uom: str) -> Tuple[str, bool]:
    """(unidad WITSML, se cambió). Se respeta la unidad si ya es válida; si no, se busca un alias."""
    raw = (uom or "").strip()
    if units.is_valid(raw):
        return raw, False
    alias = _UNIT_ALIASES.get(raw.lower())
    if alias is not None:
        return alias, alias != raw
    match = next((u for u in units.all_units() if u.lower() == raw.lower()), None)
    return (match, True) if match else (raw, False)


def _code(value) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits.zfill(4) if digits else ""


def _role(value) -> str:
    v = str(value or "").strip().lower()
    if v in ("depth", "profundidad", "d", "present_depth"):
        return "depth"
    if v in ("time", "tiempo", "date time", "datetime", "t"):
        return "time"
    return ""


def legacy_profile(name: str, rows: Sequence[Dict]) -> Tuple[MappingProfile, List[str]]:
    """Perfil v4 desde las filas de una pestaña del cliente anterior, con notas de lo que se ajustó."""
    notes: List[str] = []
    channels: List[ChannelMapping] = []
    index: Optional[Tuple[str, str, str, str]] = None  # (rol, código, mnemónico, unidad)
    for row in rows:
        logical = _code(row.get("channel"))
        if not logical:
            continue
        source = _code(row.get("source_channel")) or logical
        mnemonic = str(row.get("mnemonic") or f"WITS_{logical}").strip()
        unit, changed = legacy_unit(str(row.get("uom") or ""))
        if changed:
            notes.append(f"«{name}»: unidad «{row.get('uom')}» de {mnemonic} convertida a «{unit}».")
        elif unit and not units.is_valid(unit):
            notes.append(f"«{name}»: la unidad «{unit}» de {mnemonic} no está en el diccionario WITSML; "
                         "se enviará tal cual.")
        role = _role(row.get("index_role"))
        if role and index is None:
            index = (role, source, mnemonic, unit)
            continue
        if source != logical:
            notes.append(f"«{name}»: {mnemonic} se leerá del código {source} (re-enrutamiento del código "
                         f"{logical} en el cliente anterior).")
        try:
            offset = float(row.get("offset") or 0.0)
        except (TypeError, ValueError):
            offset = 0.0
        enabled = str(row.get("enabled", 1)).strip() not in ("0", "False", "false")
        # El cliente anterior convertía desde la unidad de su catálogo para el código físico y sumaba el
        # offset antes de convertir; aquí el offset va después, en la unidad que se envía.
        native, arrives = legacy_native_unit(source), ""
        if unit and unit != "Euc" and native and native != unit:
            zero, one = convert(0.0, native, unit), convert(1.0, native, unit)
            if zero is not None and one is not None and conversion(native, unit) is not None:
                arrives, offset = native, offset * (one - zero)
                notes.append(f"«{name}»: {mnemonic} llega en {native} y se envía en {unit}"
                             + (f"; el offset quedó en {unit}." if offset else "."))
            elif same_base(native, unit):
                notes.append(f"«{name}»: el cliente anterior convertía {mnemonic} de {native} a {unit}, pero no "
                             "miden la misma magnitud; se importa sin conversión. Revísalo.")
            else:
                notes.append(f"«{name}»: el cliente anterior no podía convertir {mnemonic} de {native} a {unit} "
                             "(enviaba nulos); se importa sin conversión. Revísalo.")
        channels.append(ChannelMapping(source, mnemonic, unit, offset=offset, enabled=enabled,
                                       description=str(row.get("description") or "").strip(), source_unit=arrives))
    if index is None:
        dmea = next((c for c in channels if c.code == "0110"), None)
        if dmea is not None:
            channels.remove(dmea)
            index = ("depth", dmea.code, dmea.mnemonic, dmea.unit if dmea.unit in units.length_units() else "m")
        else:
            index = ("depth", "0110", "DMEA", "m")
        notes.append(f"«{name}»: el cliente anterior no marcaba índice; se usa {index[2]} ({index[1]}) como índice "
                     "de profundidad. Revísalo.")
    role, code, mnemonic, unit = index
    if role == "time":
        notes.append(f"«{name}»: índice de tiempo con el código {code} (segundos desde 1970). "
                     "Revisa «Hora del índice» en el perfil.")
        profile = MappingProfile(name, "time", code, mnemonic, "", channels, time_source=TimeSource.EPOCH_CODE)
    else:
        profile = MappingProfile(name, "depth", code, mnemonic, unit or "m", channels)
    return profile, notes


# ---- plan --------------------------------------------------------------------------------

def _free_name(base: str, taken: set) -> str:
    if base not in taken:
        return base
    n = 1
    while True:
        name = f"{base} (importado)" if n == 1 else f"{base} (importado {n})"
        if name not in taken:
            return name
        n += 1


def plan_import(result: ImportResult, existing_profiles: Sequence[str], existing_sources: Sequence[str]) -> ImportPlan:
    """Renombra los conflictos (sin tocar lo existente) y lista los problemas de cada perfil."""
    taken = set(existing_profiles)
    profiles = []
    renamed: Dict[str, str] = {}
    for p in result.profiles:
        name = _free_name(p.name, taken)
        taken.add(name)
        renamed.setdefault(p.name, name)
        profiles.append(PlannedProfile(replace(p, name=name), p.name, replace(p, name=name).errors()))
    taken_sources = set(existing_sources)
    sources = []
    for s in result.sources:
        name = _free_name(s.name, taken_sources)
        taken_sources.add(name)
        sources.append(replace(s, name=name, profile_name=renamed.get(s.profile_name, s.profile_name)))
    return ImportPlan(profiles, sources, list(result.notes))
