"""
Dominio del asistente de mapeo: candidatos, estado por fila y armado del perfil.

Un candidato es una fila del paso «Canales»: un código WITS0 con el mnemónico y la
unidad que tendrá la curva. El canal resultante sigue la regla «llega en → se envía
en → offset»: se convierte de la unidad de origen a la destino y la calibración se
suma después, en la unidad destino.
"""
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from features.channel_mapping.domain.catalog import SERVICE_PROFILES, WITS0_CATALOG, source_unit
from features.channel_mapping.domain.conversion import can_convert, relation
from features.channel_mapping.domain.mapping import (
    FORBIDDEN_MNEMONIC_CHARS, ChannelMapping, MappingProfile, TimeSource, _fmt, _is_code, _number, suggested_min,
)
from features.witsml_transmission.domain import units
from shared.licensing import MODULE_LABELS, AllowAllGate, LicenseGate, Module

_ALLOW_ALL = AllowAllGate()

# Estados de fila, de menor a mayor gravedad.
OFF, INDEX, OK, WARN, ERROR = "off", "index", "ok", "warn", "error"


@dataclass
class Candidate:
    code: str
    mnemonic: str
    source_unit: str = ""
    unit: str = ""
    description: str = ""
    live: Optional[str] = None
    selected: bool = True
    calibration: float = 0.0
    mapped: bool = False
    valid_min: Optional[float] = None  # rango sugerido por la plantilla (p. ej. presiones >= 0)
    calibration_error: str = ""  # texto escrito que no es un offset válido; bloquea la fila mientras exista


def _from_catalog_code(code: str, live: Optional[str] = None, selected: bool = True) -> Candidate:
    mnem, unit, desc = WITS0_CATALOG.get(code, ("", "", "Código fuera del catálogo"))
    return Candidate(code, mnem, source_unit(code) if code in WITS0_CATALOG else unit, unit, desc, live, selected)


def from_template(service: str) -> List[Candidate]:
    return [Candidate(c, m, u, u, d, valid_min=suggested_min(u)) for c, m, u, d in SERVICE_PROFILES[service]]


def from_live(frame: Dict[str, str]) -> List[Candidate]:
    return [_from_catalog_code(code, value) for code, value in sorted(frame.items()) if _is_code(code)]


def from_catalog() -> List[Candidate]:
    return [_from_catalog_code(code, selected=False) for code in sorted(WITS0_CATALOG)]


def suggest_index(cands: Sequence[Candidate]) -> Optional[Candidate]:
    """Solo DMEA: es el índice de profundidad del catálogo. Cualquier otro canal de longitud (p. ej. DBTM, que
    sube y baja) o de tiempo se propone al operador, no se elige en su lugar."""
    for c in cands:
        if c.mnemonic.upper() == "DMEA":
            return c
    return None


def mark_mapped(cands: Sequence[Candidate], profile: MappingProfile) -> None:
    """Desmarca lo que el perfil ya tiene, para no duplicarlo al aplicar."""
    have = {c.code for c in profile.active()} | {_index_code(profile)}
    for c in cands:
        if c.code in have:
            c.mapped, c.selected = True, False


def _index_code(index: MappingProfile) -> Optional[str]:
    return None if index.is_time and index.time_source == TimeSource.CLOCK else index.index_code


def channel(c: Candidate) -> ChannelMapping:
    """Canal del perfil para el candidato: llega en → se envía en → calibración."""
    arrives = c.source_unit if c.source_unit and c.unit and c.source_unit != c.unit else ""
    return ChannelMapping(c.code, c.mnemonic.strip(), c.unit, offset=c.calibration,
                          description=c.description, source_unit=arrives, valid_min=c.valid_min)


def preview(c: Candidate) -> str:
    """Valor en vivo como se enviaría, o «—»."""
    value = _number(c.live or "")
    sent = channel(c).sent_value(value) if value is not None else None
    return _fmt(sent) if sent is not None else "—"


def status(c: Candidate, cands: Sequence[Candidate], index: MappingProfile,
           gate: LicenseGate = _ALLOW_ALL) -> Tuple[str, str]:
    """(estado, motivo) de una fila. Solo cuentan las filas seleccionadas."""
    if c.code == _index_code(index):
        return INDEX, "Es la curva índice del log."
    if not c.selected:
        return OFF, "Ya está en el perfil." if c.mapped else "No se incluirá."
    if c.calibration_error:
        return ERROR, c.calibration_error
    if not _is_code(c.code):
        return ERROR, f"El código «{c.code}» debe tener 4 dígitos."
    m = c.mnemonic.strip()
    if not m:
        return ERROR, "Falta el mnemónico de la curva."
    if set(m) & FORBIDDEN_MNEMONIC_CHARS:
        return ERROR, "El mnemónico tiene caracteres no permitidos (' \" < > / \\ & , espacio)."
    others = [o for o in cands if o is not c and o.selected and o.code != _index_code(index)]
    if m.upper() == index.index_mnemonic.upper() or any(o.mnemonic.strip().upper() == m.upper() for o in others):
        return ERROR, f"El mnemónico «{m}» está repetido."
    converting = bool(c.source_unit and c.unit and c.source_unit != c.unit)
    if converting:
        if not gate.allows(Module.UOM_CONVERSION):
            return ERROR, f"Convertir unidades requiere el módulo «{MODULE_LABELS[Module.UOM_CONVERSION]}»."
        if not can_convert(c.source_unit, c.unit):
            return ERROR, f"No se puede convertir {c.source_unit} a {c.unit}."
    if any(o.code == c.code for o in others):
        if not gate.allows(Module.ADVANCED_ROUTING):
            return ERROR, (f"El sensor {c.code} ya alimenta otra curva; requiere el módulo "
                           f"«{MODULE_LABELS[Module.ADVANCED_ROUTING]}».")
        return WARN, f"El sensor {c.code} alimenta varias curvas."
    if c.unit and not units.is_valid(c.unit):
        return WARN, f"La unidad «{c.unit}» no está en el diccionario WITSML; se enviará tal cual."
    if converting:
        return OK, relation(c.source_unit, c.unit)
    return OK, ""


def apply(cands: Sequence[Candidate], index: MappingProfile, target: Optional[MappingProfile]) -> MappingProfile:
    """Perfil resultante: índice de `index`, canales de `target` más los nuevos seleccionados."""
    idx = _index_code(index)
    new = []
    for c in cands:
        if c.selected and c.code != idx:
            new.append(channel(c))
    existing = list(target.channels) if target else []
    return replace(index, channels=existing + new)
