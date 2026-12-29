"""
Re-enrutamiento físico: de qué código de la trama se lee cada canal del perfil.

El perfil es reutilizable y conserva el código WITS estándar, el mnemónico y la unidad. Cada
fuente guarda solo sus excepciones («0113 → llega en 0141»), porque el cableado es del equipo,
no del perfil. Dominio puro.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from features.channel_mapping.domain.conversion import can_convert
from features.channel_mapping.domain.mapping import MappingProfile
from shared.licensing import MODULE_LABELS, AllowAllGate, LicenseGate, Module


@dataclass(frozen=True)
class ChannelRoute:
    code: str            # código del perfil (canal o índice)
    physical: str        # código de la trama del que se lee
    from_unit: str = ""  # unidad en la que llega (opcional; no aplica al índice)


def clean_routes(routes: Iterable[ChannelRoute]) -> List[ChannelRoute]:
    """Una ruta por código (gana la última) y sin rutas hacia el propio código."""
    by_code: Dict[str, ChannelRoute] = {}
    for r in routes:
        r = ChannelRoute(r.code.strip(), r.physical.strip(), r.from_unit.strip())
        if r.physical == r.code:
            by_code.pop(r.code, None)
        else:
            by_code[r.code] = r
    return list(by_code.values())


def routed(profile: MappingProfile, routes: Iterable[ChannelRoute]) -> MappingProfile:
    """Copia del perfil que lee cada canal re-enrutado de su código físico; el perfil no cambia."""
    table = {r.code: r for r in clean_routes(routes)}
    if not table:
        return profile
    channels = []
    for c in profile.channels:
        r = table.get(c.code)
        if r is None:
            channels.append(c)
            continue
        if r.from_unit:  # el equipo manda en otra unidad: sustituye la de llegada (y el factor heredado)
            c = replace(c, source_unit=r.from_unit, factor=1.0)
        channels.append(replace(c, code=r.physical))
    index = table.get(profile.index_code) if profile.index_code else None
    return replace(profile, channels=channels, index_code=index.physical if index else profile.index_code)


def _label(profile: MappingProfile, code: str) -> str:
    if profile.index_code and code == profile.index_code:
        return f"Índice {profile.index_mnemonic}"
    names = [c.mnemonic for c in profile.channels if c.code == code]
    return f"Canal {names[0]}" if names else f"Código {code}"


def route_problems(profile: MappingProfile, routes: Sequence[ChannelRoute],
                   previous: Sequence[ChannelRoute] = (), gate: LicenseGate = AllowAllGate(),
                   frame: Optional[Dict[str, str]] = None) -> Tuple[List[str], List[str]]:
    """(errores, avisos). Los errores impiden guardar; los avisos piden confirmar que es intencional."""
    errors: List[str] = []
    warnings: List[str] = []
    variants: Dict[str, set] = defaultdict(set)  # clean_routes descarta en silencio; aquí se avisa
    for r in routes:
        if r.code.strip() and r.physical.strip() != r.code.strip():
            variants[r.code.strip()].add((r.physical.strip(), r.from_unit.strip()))
    for code, found in variants.items():
        if len(found) > 1:
            errors.append(f"{_label(profile, code)}: el código {code} tiene varias rutas distintas; deja solo una.")
    routes = clean_routes(routes)
    profile_codes = {c.code for c in profile.channels}
    if profile.index_code:
        profile_codes.add(profile.index_code)
    units = {c.code: c.unit for c in profile.channels}
    for r in routes:
        who = _label(profile, r.code)
        if r.code not in profile_codes:
            errors.append(f"La ruta del código {r.code} no corresponde a ningún canal del perfil «{profile.name}».")
            continue
        if not (len(r.physical) == 4 and r.physical.isdigit()):
            errors.append(f"{who}: el código físico «{r.physical}» debe tener 4 dígitos.")
        if r.from_unit:
            if r.code == profile.index_code:
                errors.append(f"{who}: la unidad de origen no aplica al índice.")
            elif units.get(r.code) and not can_convert(r.from_unit, units[r.code]):
                errors.append(f"{who}: la unidad de origen «{r.from_unit}» no es compatible con "
                              f"{units[r.code]}.")
    before = set(clean_routes(previous))
    if any(r not in before for r in routes) and not gate.allows(Module.ADVANCED_ROUTING):
        errors.append(f"Crear o cambiar un re-enrutamiento requiere el módulo de licencia "
                      f"«{MODULE_LABELS[Module.ADVANCED_ROUTING]}». Las rutas actuales se conservan.")
    # Avisos: quién termina leyendo cada código físico.
    effective = routed(profile, routes)
    readers: Dict[str, List[str]] = defaultdict(list)
    if effective.index_code:
        readers[effective.index_code].append(profile.index_mnemonic)
    for original, now in zip(profile.channels, effective.channels):
        if original.enabled:
            readers[now.code].append(original.mnemonic)
    routed_physical = {r.physical for r in routes}
    for code in sorted(routed_physical):
        names = readers.get(code, [])
        if len(names) > 1:
            warnings.append(f"El código {code} alimenta varias curvas ({', '.join(names)}); confirma que es "
                            "intencional.")
    if frame is not None:
        for r in routes:
            if r.physical not in frame:
                warnings.append(f"{_label(profile, r.code)}: el código {r.physical} no llegó en la última trama.")
    return errors, warnings


def live_candidates(profile: MappingProfile, routes: Sequence[ChannelRoute],
                    frame: Dict[str, str]) -> List[Tuple[str, str]]:
    """Códigos que llegan en la trama y el perfil (ya re-enrutado) no lee: lo que se puede asignar."""
    effective = routed(profile, routes)
    used = {c.code for c in effective.channels}
    used |= {x for x in (effective.index_code, effective.date_code) if x}
    return sorted((code, value) for code, value in frame.items() if code not in used)
