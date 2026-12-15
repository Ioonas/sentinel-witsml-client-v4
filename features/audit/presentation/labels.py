"""Textos compartidos por la tabla y el detalle de Auditoría."""
from datetime import datetime

from features.audit.domain.entry import AuditEntry

OPERATIONS = {"AddToStore": "Alta", "UpdateInStore": "Actualización", "DeleteFromStore": "Borrado",
              "SourceSilent": "Fuente callada", "SourceResumed": "Fuente reanudada"}
WARNINGS = {"SourceSilent"}       # eventos de las fuentes: aviso, no error del servidor
SOURCE_EVENTS = {"SourceSilent", "SourceResumed"}


def when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso


def result(e: AuditEntry) -> str:
    if e.operation in WARNINGS:
        return "Aviso"
    if e.code > 0:
        return "Correcto"
    return "Sin respuesta" if e.code == 0 else f"Error {e.code}"


def size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    return f"{n / 1024:.1f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} MB"
