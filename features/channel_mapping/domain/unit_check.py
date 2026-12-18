"""
Curvas que el log del servidor registra en otra unidad que la que se envía.

Se detecta antes de enviar (al preparar un log que ya existe) y también se lee del rechazo -452 del
DataStore. El mensaje propio y el del servidor se pueden leer con unit_mismatches().
"""
import re
from typing import List, Sequence, Tuple

Mismatch = Tuple[str, str, str]  # (mnemónico, unidad que se envía, unidad del log)

_OURS = re.compile(r"'([^']+)' se envía en '([^']*)' y el log la tiene en '([^']*)'")
_DATASTORE = re.compile(r"unidad de '([^']+)' en unitList \('([^']*)'\) no coincide con logCurveInfo \('([^']*)'\)")


def mismatch_message(log_uid: str, mismatches: Sequence[Mismatch]) -> str:
    parts = "; ".join(f"'{m}' se envía en '{sent}' y el log la tiene en '{logu}'" for m, sent, logu in mismatches)
    return (f"El log {log_uid} registra curvas en otras unidades: {parts}. El servidor rechazaría los datos "
            "o los guardaría con la unidad equivocada.")


def unit_mismatches(message: str) -> List[Mismatch]:
    message = message or ""
    found = _OURS.findall(message) or _DATASTORE.findall(message)
    return [tuple(x) for x in found]
