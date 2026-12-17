"""
Conversión entre unidades del diccionario WITSML 1.4.1.1. Dominio puro.

Los datos (`witsml_conversions.json`) se generan con tools/gen_conversions.py desde
ancillary/witsmlUnitDict.xml: cada unidad se describe como [base, A, B, C], con
valor_base = (A + B·x) / C. Dos unidades se convierten si comparten la unidad base.
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_FILE = Path(__file__).with_name("witsml_conversions.json")


@lru_cache(maxsize=1)
def _units() -> Dict[str, List]:
    return json.loads(_FILE.read_text(encoding="utf-8"))["units"]


# Unidades de origen que usa WITS y no existen en el diccionario WITSML: solo sirven para convertir
# lo que llega; nunca se ofrecen como unidad de envío.
_SOURCE_ONLY = {"kdaN": ["N", 0.0, 10000.0, 1.0]}  # kilodecanewton (KDN en WITS) = 10 kN


def conversion(src: str, dst: str) -> Optional[Tuple[float, float]]:
    """(a, b) con dst = a·src + b, o None si no son de la misma magnitud."""
    if src == dst:
        return (1.0, 0.0)
    u = {**_units(), **_SOURCE_ONLY}
    if src not in u or dst not in u or u[src][0] != u[dst][0]:
        return None
    _, a1, b1, c1 = u[src]
    _, a2, b2, c2 = u[dst]
    return (b1 * c2 / (c1 * b2), (a1 * c2 / c1 - a2) / b2)


def targets(src: str) -> List[str]:
    """Unidades vigentes a las que se puede convertir `src` (también recíprocas), incluida ella misma."""
    if src not in _table():
        return []
    return sorted((s for s in _units() if can_convert(src, s)), key=str.lower)


# ---- valores: afines y recíprocas -------------------------------------------------------

# Lentitud (s/m: min/m, s/ft, us/ft…) y velocidad (m/s: m/h, ft/h…) son recíprocas: el ROP de
# muchos equipos llega en minutos por metro y se envía en metros por hora.
_RECIPROCAL = {("s/m", "m/s"), ("m/s", "s/m")}


def _table() -> Dict[str, List]:
    return {**_units(), **_SOURCE_ONLY}


def _reciprocal(src: str, dst: str) -> bool:
    u = _table()
    return src in u and dst in u and (u[src][0], u[dst][0]) in _RECIPROCAL


def can_convert(src: str, dst: str) -> bool:
    return src == dst or conversion(src, dst) is not None or _reciprocal(src, dst)


def convert(value: float, src: str, dst: str) -> Optional[float]:
    """Valor en `dst`, o None si no se puede convertir (o es el recíproco de cero)."""
    pair = conversion(src, dst)
    if pair is not None:
        return value * pair[0] + pair[1]
    if not _reciprocal(src, dst):
        return None
    u = _table()
    _, a1, b1, c1 = u[src]
    _, a2, b2, c2 = u[dst]
    base = (a1 + b1 * value) / c1
    if base == 0:
        return None
    return ((1.0 / base) * c2 - a2) / b2


def relation(src: str, dst: str) -> str:
    """Texto para el usuario: «1 kPa = 0.145038 psi», «m/h = 60 ÷ min/m»; vacío si no aplica."""
    if not src or not dst or src == dst:
        return ""
    pair = conversion(src, dst)
    if pair is not None:
        a, b = pair
        if abs(b) < 1e-12:
            return f"1 {src} = {a:.6g} {dst}"
        return f"{dst} = {a:.6g} × {src} {'+' if b > 0 else '−'} {abs(b):.6g}"
    if _reciprocal(src, dst):
        return f"{dst} = {convert(1.0, src, dst):.6g} ÷ {src}"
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
