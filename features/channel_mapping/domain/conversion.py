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
    """Unidades vigentes a las que se puede convertir `src`, incluida ella misma."""
    u = _units()
    if src not in u:
        return []
    base = u[src][0]
    return sorted((s for s, v in u.items() if v[0] == base), key=str.lower)
