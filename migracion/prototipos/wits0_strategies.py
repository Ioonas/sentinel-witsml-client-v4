"""Estrategias para códigos WITS0 repetidos dentro de una trama (prototipo de fase 4)."""
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional

ESTRATEGIAS = ("rechazar", "ultimo_silencioso", "primero_con_aviso", "descartar_codigo")


@dataclass
class Resultado:
    datos: Optional[Dict[str, str]]
    avisos: List[str] = field(default_factory=list)


def _lineas(trama: str):
    limpia = trama.replace("&&", "").replace("!!", "").strip()
    for linea in limpia.splitlines():
        linea = linea.strip()
        if len(linea) < 4:
            continue
        codigo = linea[:4].replace(".", "").zfill(4)
        yield codigo, linea[4:].strip()


def contar_codigos(trama: str) -> Counter:
    return Counter(c for c, _ in _lineas(trama))


def aplicar(estrategia: str, trama: str) -> Resultado:
    pares = list(_lineas(trama))
    repetidos = {c for c, n in contar_codigos(trama).items() if n > 1}
    if not repetidos:
        return Resultado(dict(pares))
    if estrategia == "rechazar":
        return Resultado(None, [f"trama rechazada: códigos repetidos {sorted(repetidos)}"])
    if estrategia == "ultimo_silencioso":
        return Resultado(dict(pares))
    if estrategia == "primero_con_aviso":
        datos, avisos = {}, []
        for c, v in pares:
            if c in datos:
                avisos.append(f"código {c} repetido; se conserva el primero")
            else:
                datos[c] = v
        return Resultado(datos, avisos)
    if estrategia == "descartar_codigo":
        datos = {c: v for c, v in pares if c not in repetidos}
        return Resultado(datos, [f"código {c} repetido; descartado" for c in sorted(repetidos)])
    raise ValueError(estrategia)
