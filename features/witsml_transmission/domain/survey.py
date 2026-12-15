"""
Survey de trayectoria: cálculo por curvatura mínima y revisión antes de enviar. Dominio puro.

Curvatura mínima (método estándar de la industria):
  β  = acos(cos(I2−I1) − sen I1·sen I2·(1 − cos(A2−A1)))   ángulo de dogleg
  RF = (2/β)·tan(β/2)                                        (1 si β = 0)
  ΔTVD = ΔMD/2·(cos I1 + cos I2)·RF
  ΔN   = ΔMD/2·(sen I1·cos A1 + sen I2·cos A2)·RF
  ΔE   = ΔMD/2·(sen I1·sen A1 + sen I2·sen A2)·RF
  DLS  = β·L/ΔMD, con L = 30 m (dega/30m) o 100 ft (dega/100ft)

Los valores importados se conservan; solo se calcula lo que falta y se anota en `computed`.
"""
import math
from dataclasses import dataclass, field, replace
from typing import List, Optional, Sequence, Set, Tuple

M_PER_FT = 0.3048
DLS_WARN_PER_30M = 10.0   # dogleg sospechoso
TVD_TOLERANCE_M = 1.0     # diferencia aceptable entre TVD importada y calculada
MD_GAP_WARN_M = 150.0     # salto de MD que suele indicar una estación faltante


def course_length(length_uom: str) -> float:
    return 100.0 if length_uom == "ft" else 30.0


def dls_uom(length_uom: str) -> str:
    return "dega/100ft" if length_uom == "ft" else "dega/30m"


def _in_meters(value: float, length_uom: str) -> float:
    return value * M_PER_FT if length_uom == "ft" else value


@dataclass
class SurveyRow:
    md: float
    incl: float
    azi: float
    tvd: Optional[float] = None
    ns: Optional[float] = None
    ew: Optional[float] = None
    vsec: Optional[float] = None
    dls: Optional[float] = None
    uid: str = ""
    type_station: str = ""
    computed: Set[str] = field(default_factory=set)


def _dogleg(i1: float, a1: float, i2: float, a2: float) -> float:
    """Ángulo de dogleg en radianes entre dos estaciones (ángulos en radianes)."""
    c = math.cos(i2 - i1) - math.sin(i1) * math.sin(i2) * (1 - math.cos(a2 - a1))
    return math.acos(max(-1.0, min(1.0, c)))


def minimum_curvature(rows: Sequence[SurveyRow], length_uom: str, *,
                      tie_in: Optional[SurveyRow] = None, vs_azimuth: Optional[float] = None,
                      vs_origin: Tuple[float, float] = (0.0, 0.0)) -> List[SurveyRow]:
    """
    Copia de las filas con TVD, N/S, E/W, DLS y sección vertical completados donde falten.

    Sección vertical: proyección del desplazamiento horizontal (desde vs_origin = (N, E)) sobre la
    dirección vs_azimuth, que en la práctica es la del plan del pozo o el objetivo
    (VS = desplazamiento · cos(azimut VS − azimut de cierre)). Sin vs_azimuth se usa el azimut de
    cierre de la última estación como respaldo.
    """
    out = [replace(r, computed=set(r.computed)) for r in rows]
    prev = tie_in
    for r in out:
        if prev is None:  # primera estación sin punto de enlace: se asume vertical desde superficie
            for name, value in (("tvd", r.md), ("ns", 0.0), ("ew", 0.0), ("dls", 0.0)):
                if getattr(r, name) is None:
                    setattr(r, name, value)
                    r.computed.add(name)
            prev = r
            continue
        i1, a1 = math.radians(prev.incl), math.radians(prev.azi)
        i2, a2 = math.radians(r.incl), math.radians(r.azi)
        dmd = r.md - prev.md
        beta = _dogleg(i1, a1, i2, a2)
        rf = 1.0 if beta < 1e-9 else 2 / beta * math.tan(beta / 2)
        half = dmd / 2 * rf
        calc = {
            "tvd": (prev.tvd or 0.0) + half * (math.cos(i1) + math.cos(i2)),
            "ns": (prev.ns or 0.0) + half * (math.sin(i1) * math.cos(a1) + math.sin(i2) * math.cos(a2)),
            "ew": (prev.ew or 0.0) + half * (math.sin(i1) * math.sin(a1) + math.sin(i2) * math.sin(a2)),
            "dls": math.degrees(beta) * course_length(length_uom) / dmd if dmd > 0 else 0.0,
        }
        for name, value in calc.items():
            if getattr(r, name) is None:
                setattr(r, name, value)
                r.computed.add(name)
        prev = r
    if out:
        n0, e0 = vs_origin
        if vs_azimuth is not None:
            direction = math.radians(vs_azimuth)
        else:  # respaldo: azimut de cierre de la última estación
            last = out[-1]
            direction = math.atan2((last.ew or 0.0) - e0, (last.ns or 0.0) - n0)
        for r in out:
            if r.vsec is None:
                r.vsec = ((r.ns or 0.0) - n0) * math.cos(direction) + ((r.ew or 0.0) - e0) * math.sin(direction)
                r.computed.add("vsec")
    return out


def survey_findings(rows: Sequence[SurveyRow], length_uom: str, *, existing_last_md: Optional[float] = None,
                    new_trajectory: bool = False, original: Optional[Sequence[SurveyRow]] = None,
                    dls_per_30m: float = DLS_WARN_PER_30M) -> Tuple[List[str], List[str]]:
    """(errores que bloquean el envío, advertencias). `rows` ya pasadas por minimum_curvature."""
    errors: List[str] = []
    warnings: List[str] = []
    u = length_uom
    limit = dls_limit(u, dls_per_30m)
    if existing_last_md is not None and rows and rows[0].md <= existing_last_md:
        errors.append(f"La primera MD nueva ({rows[0].md:g} {u}) debe superar la última estación existente "
                      f"({existing_last_md:g} {u}).")
    for n, r in enumerate(rows, start=1):
        where = f"Estación {n} (MD {r.md:g} {u})"
        if not 0 <= r.incl <= 180:
            errors.append(f"{where}: la inclinación {r.incl:g}° está fuera de 0–180°.")
        if not 0 <= r.azi <= 360:
            errors.append(f"{where}: el azimut {r.azi:g}° está fuera de 0–360°.")
        if r.tvd is not None and "tvd" not in r.computed and r.tvd > r.md + 1e-6:
            errors.append(f"{where}: la TVD ({r.tvd:g}) no puede ser mayor que la MD.")
        if n > 1:
            prev = rows[n - 2]
            if r.md <= prev.md:
                errors.append(f"{where}: la MD debe ser mayor que la anterior ({prev.md:g}); "
                              "está repetida o retrocede.")
            elif _in_meters(r.md - prev.md, u) > MD_GAP_WARN_M:
                warnings.append(f"{where}: salto de {r.md - prev.md:g} {u} desde la estación anterior; "
                                "¿falta alguna estación?")
        if r.dls is not None and r.dls > limit:
            warnings.append(f"{where}: DLS de {r.dls:.2f} {dls_uom(u)}, mayor que {limit:.1f}; "
                            "revisa inclinación y azimut.")
    # TVD importada contra la que daría la curvatura mínima.
    recomputed = minimum_curvature([replace(r, tvd=None, ns=None, ew=None, dls=None, vsec=None, computed=set())
                                    for r in rows], u, tie_in=None) if rows else []
    if rows and recomputed:
        offset = (rows[0].tvd or 0.0) - (recomputed[0].tvd or 0.0)
        tol = TVD_TOLERANCE_M / M_PER_FT if u == "ft" else TVD_TOLERANCE_M
        for n, (r, c) in enumerate(zip(rows, recomputed), start=1):
            if n > 1 and "tvd" not in r.computed and r.tvd is not None and abs(r.tvd - (c.tvd + offset)) > tol:
                warnings.append(f"Estación {n} (MD {r.md:g} {u}): la TVD importada ({r.tvd:g}) difiere "
                                f"{abs(r.tvd - (c.tvd + offset)):.2f} {u} de la calculada por curvatura mínima.")
    if new_trajectory and rows and rows[0].type_station not in ("tie in point", "tie-in point"):
        warnings.append("La primera estación de una trayectoria nueva suele ser el «tie in point».")
    return errors, warnings


def dls_limit(length_uom: str, per_30m: float = DLS_WARN_PER_30M) -> float:
    """Umbral de dogleg sospechoso en la unidad del survey (per_30m en °/30 m; en pies, por 100 ft)."""
    return per_30m * (100 * M_PER_FT) / 30.0 if length_uom == "ft" else per_30m


def flagged_stations(rows: Sequence[SurveyRow], length_uom: str, per_30m: float = DLS_WARN_PER_30M) -> Set[int]:
    """Índices (desde 0) de las estaciones con DLS por encima del umbral."""
    limit = dls_limit(length_uom, per_30m)
    return {i for i, r in enumerate(rows) if r.dls is not None and r.dls > limit}
