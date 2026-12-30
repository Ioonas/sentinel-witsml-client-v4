"""
features/witsml_transmission/domain/trajectory_validation.py
Conversión y validación de estaciones de trayectoria WITSML.

Dominio puro: no importa PySide6, red ni persistencia.
"""
from __future__ import annotations

import math
import re
from typing import Iterable, List, Sequence, Tuple

from features.witsml_transmission.domain.models import (
    TrajectoryDataBatch, TrajectoryStation
)
from shared.domain.uom import convert_value


def normalize_length_to_meters(value: float, uom: str) -> float:
    """Convierte una longitud a metros; rechaza unidades no dimensionales."""
    source = str(uom or "m").strip().lower()
    if source in ("m", "meter", "meters", "metro", "metros"):
        return float(value)
    if source in ("ft", "foot", "feet", "pie", "pies"):
        return float(value) * 0.3048
    converted = convert_value(value, source, "m")
    if converted is None:
        raise ValueError(f"Unidad de longitud no reconocida: '{uom}'.")
    return float(converted)


def normalize_angle_to_degrees(value: float, uom: str) -> float:
    """Convierte ángulos a grados decimales (dega)."""
    source = str(uom or "dega").strip().lower()
    if "rad" in source:
        return math.degrees(float(value))
    return float(value)


def normalize_dls_to_metric(value: float, uom: str) -> float:
    """
    Convierte dogleg severity a dega/30m.

    Acepta expresiones como ``dega/30m``, ``dega/30ft`` o ``deg/100ft``.
    """
    text = str(uom or "dega/30m").strip().lower().replace(" ", "")
    if "rad" in text:
        value = math.degrees(float(value))
    match = re.search(r"/\s*(\d+(?:\.\d+)?)\s*(ft|m|in)?", text)
    if not match:
        return float(value)
    interval = float(match.group(1))
    unit = match.group(2) or "m"
    interval_m = normalize_length_to_meters(interval, unit)
    if interval_m <= 0:
        raise ValueError(f"Intervalo de DLS inválido: '{uom}'.")
    return float(value) * (30.0 / interval_m)


def minimum_curvature_delta(
    md1: float,
    inc1: float,
    azi1: float,
    md2: float,
    inc2: float,
    azi2: float,
) -> Tuple[float, float, float, float]:
    """
    Calcula variaciones de TVD, N/S, E/W y DLS entre dos estaciones.

    Devuelve ``(delta_tvd, delta_ns, delta_ew, dls_dega_30m)``.
    """
    delta_md = float(md2) - float(md1)
    if delta_md <= 0:
        return 0.0, 0.0, 0.0, 0.0

    i1 = math.radians(float(inc1))
    i2 = math.radians(float(inc2))
    a1 = math.radians(float(azi1))
    a2 = math.radians(float(azi2))

    cos_beta = (
        math.cos(i2 - i1)
        - math.sin(i1) * math.sin(i2) * (1.0 - math.cos(a2 - a1))
    )
    cos_beta = max(-1.0, min(1.0, cos_beta))
    beta = math.acos(cos_beta)
    ratio_factor = 1.0 if abs(beta) < 1e-12 else (2.0 / beta) * math.tan(beta / 2.0)

    delta_tvd = (delta_md / 2.0) * (math.cos(i1) + math.cos(i2)) * ratio_factor
    delta_ns = (
        (delta_md / 2.0)
        * (math.sin(i1) * math.cos(a1) + math.sin(i2) * math.cos(a2))
        * ratio_factor
    )
    delta_ew = (
        (delta_md / 2.0)
        * (math.sin(i1) * math.sin(a1) + math.sin(i2) * math.sin(a2))
        * ratio_factor
    )
    dls = math.degrees(beta) * (30.0 / delta_md)
    return delta_tvd, delta_ns, delta_ew, dls


def validate_stations(stations: Sequence[TrajectoryStation]) -> Tuple[bool, List[str]]:
    """Valida la secuencia de estaciones antes de previsualizar o enviar."""
    errors: List[str] = []
    if not stations:
        return False, ["La trayectoria no contiene estaciones."]

    seen_uids = set()
    previous_md = None
    for index, station in enumerate(stations, start=1):
        if not str(station.uid or "").strip():
            errors.append(f"Estación {index}: el UID está vacío.")
        elif station.uid in seen_uids:
            errors.append(f"Estación {index}: UID duplicado '{station.uid}'.")
        else:
            seen_uids.add(station.uid)

        for field_name in ("md", "tvd", "incl", "azi", "disp_ns", "disp_ew", "vert_sect", "dls"):
            value = getattr(station, field_name)
            if not math.isfinite(float(value)):
                errors.append(f"Estación {index}: '{field_name}' no es un número finito.")

        if station.md < 0:
            errors.append(f"Estación {index}: MD no puede ser negativo.")
        if not 0.0 <= station.incl <= 180.0:
            errors.append(f"Estación {index}: inclinación fuera del rango 0–180°.")
        if not 0.0 <= station.azi <= 360.0:
            errors.append(f"Estación {index}: azimut fuera del rango 0–360°.")
        if station.dls < 0:
            errors.append(f"Estación {index}: DLS no puede ser negativo.")
        if previous_md is not None and station.md <= previous_md:
            errors.append(
                f"Estación {index}: el MD debe ser estrictamente creciente "
                f"({station.md:g} <= {previous_md:g})."
            )
        previous_md = station.md

    return not errors, errors


def validate_batch_context(batch: TrajectoryDataBatch) -> Tuple[bool, List[str]]:
    """Valida los UID mínimos para actualizar una trayectoria en un servidor."""
    errors: List[str] = []
    if not str(batch.uid_well or "").strip():
        errors.append("Falta el UID del pozo (Well).")
    if not str(batch.uid_wellbore or "").strip():
        errors.append("Falta el UID de la rama (Wellbore).")
    if not str(batch.uid_trajectory or "").strip():
        errors.append("Falta el UID de la trayectoria (Trajectory).")
    ok, station_errors = validate_stations(batch.stations)
    if not ok:
        errors.extend(station_errors)
    return not errors, errors
