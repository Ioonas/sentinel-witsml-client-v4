"""Qué importador recibe un archivo arrastrado a la ventana. Una sola tabla de extensión → destino."""
from pathlib import Path
from typing import Tuple

PROFILES = "perfiles"
SURVEY = "encuesta"

_ROUTES = {
    ".json": (PROFILES,),
    ".db": (PROFILES,),
    ".csv": (PROFILES, SURVEY),  # perfiles si el archivo lo es; si no, encuesta
    ".xlsx": (SURVEY,),
    ".xlsm": (SURVEY,),
    ".txt": (SURVEY,),
    ".xml": (SURVEY,),
}

ACCEPTED_TEXT = ("Se aceptan perfiles de mapeo (.json, .csv, .db) y encuestas de trayectoria "
                 "(.xlsx, .xlsm, .csv, .txt, .xml).")


def candidates(path: str) -> Tuple[str, ...]:
    """Importadores que pueden recibir el archivo, en orden de preferencia. Vacío: no se acepta."""
    return _ROUTES.get(Path(path).suffix.lower(), ())
