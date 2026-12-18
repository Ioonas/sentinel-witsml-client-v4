"""
Conversión entre unidades del diccionario WITSML 1.4.1.1. Dominio puro.

Los datos (`witsml_conversions.json`) se generan con tools/gen_conversions.py desde
ancillary/witsmlUnitDict.xml: cada unidad se describe como [base, A, B, C], con
valor_base = (A + B·x) / C.

Solo se convierte entre unidades compatibles, como en el cliente anterior: la misma unidad
base SI. Además deben medir la misma magnitud (clase de cantidad del diccionario): N.m y Btu
comparten base pero uno es momento de fuerza y el otro energía; % y ppm, o degC y ddegC,
tampoco son intercambiables. No hay conversiones recíprocas (min/m no se convierte a m/h).
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from features.witsml_transmission.domain import units

_FILE = Path(__file__).with_name("witsml_conversions.json")


@lru_cache(maxsize=1)
def _units() -> Dict[str, List]:
    return json.loads(_FILE.read_text(encoding="utf-8"))["units"]


# Unidades de origen que usa WITS y no existen en el diccionario WITSML: solo sirven para convertir
# lo que llega; nunca se ofrecen como unidad de envío.
_SOURCE_ONLY = {"kdaN": ["N", 0.0, 10000.0, 1.0]}  # kilodecanewton (KDN en WITS) = 10 kN
_SOURCE_ONLY_QUANTITY = {"kdaN": "force"}

# Clases de cantidad del diccionario que nombran la misma magnitud.
_SAME_QUANTITY = {
    "angle per time": "angular velocity", "rotational frequency": "angular velocity",
    "pressure": "force per area", "depth": "length",
}


def _quantity(unit: str) -> str:
    q = _SOURCE_ONLY_QUANTITY.get(unit) or units.quantity(unit)
    return _SAME_QUANTITY.get(q, q)


def same_base(src: str, dst: str) -> bool:
    """Misma unidad base SI: el único criterio del cliente anterior."""
    u = {**_units(), **_SOURCE_ONLY}
    return src in u and dst in u and u[src][0] == u[dst][0]


def compatible(src: str, dst: str) -> bool:
    """Misma unidad base SI y misma magnitud: las únicas que se convierten."""
    return same_base(src, dst) and _quantity(src) == _quantity(dst) != ""


def conversion(src: str, dst: str) -> Optional[Tuple[float, float]]:
    """(a, b) con dst = a·src + b, o None si no son de la misma magnitud."""
    if src == dst:
        return (1.0, 0.0)
    if not compatible(src, dst):
        return None
    u = {**_units(), **_SOURCE_ONLY}
    _, a1, b1, c1 = u[src]
    _, a2, b2, c2 = u[dst]
    return (b1 * c2 / (c1 * b2), (a1 * c2 / c1 - a2) / b2)


def targets(src: str) -> List[str]:
    """Unidades vigentes compatibles con `src`, incluida ella misma."""
    if src not in _table():
        return []
    return sorted((s for s in _units() if can_convert(src, s)), key=str.lower)


# ---- valores ---------------------------------------------------------------------------------

def _table() -> Dict[str, List]:
    return {**_units(), **_SOURCE_ONLY}


def can_convert(src: str, dst: str) -> bool:
    return src == dst or conversion(src, dst) is not None


def convert(value: float, src: str, dst: str) -> Optional[float]:
    """Valor en `dst`, o None si las unidades no son compatibles."""
    pair = conversion(src, dst)
    return None if pair is None else value * pair[0] + pair[1]


def relation(src: str, dst: str) -> str:
    """Texto para el usuario: «1 kPa = 0.145038 psi»; vacío si no aplica."""
    if not src or not dst or src == dst:
        return ""
    pair = conversion(src, dst)
    if pair is not None:
        a, b = pair
        if abs(b) < 1e-12:
            if abs(a) < 0.01:  # mejor «1 psi = 6894.76 Pa» que «1 Pa = 0.000145038 psi»
                return f"1 {dst} = {1 / a:.6g} {src}"
            return f"1 {src} = {a:.6g} {dst}"
        return f"{dst} = {a:.6g} × {src} {'+' if b > 0 else '−'} {abs(b):.6g}"
    return ""


def sources_for(dst: str) -> List[str]:
    """Unidades en las que puede llegar un dato que se envía en `dst`, incluida ella misma."""
    return list(_sources_for(dst))


@lru_cache(maxsize=256)
def _sources_for(dst: str) -> Tuple[str, ...]:
    u = _table()
    if dst not in u:
        return ()
    return tuple(sorted((s for s in u if can_convert(s, dst)), key=str.lower))
