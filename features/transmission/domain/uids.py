"""UID a partir de un nombre: sin espacios ni acentos, hasta 64 caracteres y único. Dominio puro."""
import re
import unicodedata
from typing import Iterable


def uid_from_name(name: str, existing: Iterable[str], fallback: str = "log") -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^A-Za-z0-9_]+", "-", text).strip("-")[:60] or fallback
    taken = set(existing)
    uid, n = base, 2
    while uid in taken:
        uid, n = f"{base}-{n}", n + 1
    return uid
