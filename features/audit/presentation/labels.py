"""Textos compartidos por la tabla y el detalle de Auditoría."""
from datetime import datetime

from features.audit.domain.entry import AuditEntry

OPERATIONS = {"AddToStore": "Alta", "UpdateInStore": "Actualización", "DeleteFromStore": "Borrado",
              "SourceSilent": "Fuente callada", "SourceResumed": "Fuente reanudada",
              "QueueNormal": "Cola normal", "QueueWarning": "Cola en aviso", "QueueHigh": "Cola alta",
              "QueueCritical": "Cola crítica", "QueueSetAside": "Lote a cuarentena",
              "QueueDiscarded": "Filas descartadas", "QueueRequeued": "Lote reintegrado",
              "AuthRejected": "Contraseña rechazada", "AuthAccepted": "Contraseña aceptada",
              "RowsNotSent": "Filas no enviadas",
              "BackfillStarted": "Envío de lo grabado", "BackfillDone": "Lo grabado, enviado",
              "BackfillCancelled": "Envío de lo grabado detenido", "RecordingFailed": "Grabación fallida",
              "RecordingDeleted": "Grabación borrada", "TransmissionResumed": "Reanudada al abrir",
              "TransmissionNotResumed": "No se pudo reanudar", "QueueRecovered": "Cola dañada, apartada",
              "RecordingRecovered": "Grabación dañada, apartada"}
_NEW = {"BackfillStarted", "BackfillDone", "BackfillCancelled", "RecordingFailed", "RecordingDeleted",
        "TransmissionResumed", "TransmissionNotResumed", "QueueRecovered", "RecordingRecovered"}
# Eventos del equipo (fuentes y cola): aviso, no error del servidor.
WARNINGS = {"SourceSilent", "QueueWarning", "QueueHigh", "QueueCritical", "QueueSetAside", "QueueDiscarded",
            "RowsNotSent", "BackfillCancelled", "RecordingFailed", "TransmissionNotResumed", "RecordingDeleted",
            "QueueRecovered", "RecordingRecovered"}
SOURCE_EVENTS = {"SourceSilent", "SourceResumed", "QueueNormal", "QueueWarning", "QueueHigh", "QueueCritical",
                 "QueueSetAside", "QueueDiscarded", "QueueRequeued", "AuthRejected", "AuthAccepted", "RowsNotSent"} | _NEW  # sin intercambio con el servidor: el detalle es solo la ficha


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
