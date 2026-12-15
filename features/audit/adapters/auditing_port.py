"""
Envoltura del puerto WMLS que registra cada escritura (Add, Update, Delete) en
la auditoría, incluidas las que fallan por red. Las lecturas no se registran.
La respuesta del servidor pasa intacta.

De las correctas guarda solo los datos para identificarlas (correlación, HTTP,
tamaños, rango y curvas); el XML completo, solo de las que fallan.
"""
import time
import uuid
from datetime import datetime
from typing import Optional

from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.audit_xml_store import AuditXmlStore
from features.audit.domain.entry import AuditEntry, summarize_xml
from features.witsml_transmission.domain.models import CallInfo, ObjectType, WmlsResponse


class AuditingWmlsPort:
    def __init__(self, inner, log: AuditLog, *, server: str, xml_store: Optional[AuditXmlStore] = None) -> None:
        self._inner, self._log, self._server, self._xml = inner, log, server, xml_store

    def __getattr__(self, name):  # get_version, get_cap, close, etc.
        return getattr(self._inner, name)

    def _audited(self, operation: str, object_type: ObjectType, xml: str, options_in: str, call) -> WmlsResponse:
        summary = summarize_xml(object_type, xml)
        started = time.perf_counter()
        code, message, error = 0, "", ""
        info: Optional[CallInfo] = None
        try:
            response = call()
            code, message, info = response.result.code, response.result.supp_msg, response.call
            return response
        except Exception as exc:
            message = error = f"{type(exc).__name__}: {exc}"
            info = getattr(exc, "call", None)
            raise
        finally:
            info = info or CallInfo()
            entry_id = uuid.uuid4().hex
            if code <= 0 and self._xml is not None:
                self._xml.put(entry_id, xml_in=xml, options_in=options_in, response=info.body, error=error)
            self._log.append(AuditEntry(
                time=datetime.now().astimezone().isoformat(timespec="seconds"), operation=operation,
                object_type=object_type.value, uid_well=summary.uid_well, uid_wellbore=summary.uid_wellbore,
                uid=summary.uid, code=code, message=message, detail=summary.detail,
                duration_ms=int((time.perf_counter() - started) * 1000), server=self._server,
                id=entry_id, correlation_id=info.correlation_id, http_status=info.http_status,
                options_in=options_in, bytes_out=info.bytes_out, bytes_in=info.bytes_in, name=summary.name,
                index_range=summary.index_range, curves=summary.curves))

    def add_to_store(self, object_type: ObjectType, xml: str, options_in: str = "") -> WmlsResponse:
        return self._audited("AddToStore", object_type, xml, options_in,
                             lambda: self._inner.add_to_store(object_type, xml, options_in))

    def update_in_store(self, object_type: ObjectType, xml: str, options_in: str = "") -> WmlsResponse:
        return self._audited("UpdateInStore", object_type, xml, options_in,
                             lambda: self._inner.update_in_store(object_type, xml, options_in))

    def delete_from_store(self, object_type: ObjectType, query_xml: str, options_in: str = "") -> WmlsResponse:
        return self._audited("DeleteFromStore", object_type, query_xml, options_in,
                             lambda: self._inner.delete_from_store(object_type, query_xml, options_in))
