"""
Unidades válidas de WITSML 1.4.1.1, derivadas del diccionario oficial
(ancillary/witsmlUnitDict.xml). El DataStore rechaza con -443 una unidad que
no está en el diccionario y también las 78 deprecadas.
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple

_FILE = Path(__file__).with_name("witsml_units.json")


@lru_cache(maxsize=1)
def _catalog() -> Dict[str, Tuple[str, bool]]:
    data = json.loads(_FILE.read_text(encoding="utf-8"))
    return {k: (v[0], bool(v[1])) for k, v in data["units"].items()}


def is_deprecated(uom: str) -> bool:
    entry = _catalog().get(uom)
    return bool(entry and entry[1])


def is_valid(uom: str) -> bool:
    """Existe en el diccionario y no está deprecada."""
    entry = _catalog().get(uom)
    return bool(entry) and not entry[1]


def quantity(uom: str) -> str:
    entry = _catalog().get(uom)
    return entry[0] if entry else ""


def all_units() -> List[str]:
    return sorted(u for u, (_, dep) in _catalog().items() if not dep)


def length_units() -> List[str]:
    return sorted(u for u, (q, dep) in _catalog().items() if q == "length" and not dep)


# Valores de los catálogos WITSML 1.4.1.1 (typ_catalog.xsd).
TRAJ_STATION_TYPES = (
    "unknown", "tie in point", "magnetic MWD", "gyro MWD", "gyro north seeking", "gyro inertial",
    "magnetic multi-shot", "magnetic single shot", "casing MD", "casing TVD", "formation MD",
    "formation TVD", "marker MD", "marker TVD", "target center", "target offset",
    "azimuth on plane", "buildrate to delta-MD", "buildrate to INCL", "buildrate to MD",
    "buildrate and turnrate to AZI", "buildrate and turnrate to delta-MD",
    "buildrate and turnrate to INCL", "buildrate and turnrate to INCL and AZI",
    "buildrate and turnrate to MD", "buildrate and turnrate to TVD", "buildrate TVD", "DLS",
    "DLS to AZI and MD", "DLS to AZI-TVD", "DLS to INCL", "DLS to INCL and AZI", "DLS to INCL and MD",
    "DLS to INCL and TVD", "DLS to NS, EW and TVD", "DLS and toolface to AZI",
    "DLS and toolface to delta-MD", "DLS and toolface to INCL", "DLS and toolface to INCL-AZI",
    "DLS and toolface to MD", "DLS and toolface to TVD", "hold to delta-MD", "hold to MD",
    "hold to TVD", "INCL, AZI and TVD", "NS, EW and TVD", "turnrate to AZI", "turnrate to delta-MD",
    "turnrate to MD", "turnrate to TVD",
)
LITHOLOGY_SOURCES = ("interpreted", "core", "cuttings", "unknown")
