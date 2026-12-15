"""
Envoltura del puerto WMLS que registra cada escritura (Add, Update, Delete) en
la auditoría, incluidas las que fallan por red. Las lecturas no se registran.
La respuesta del servidor pasa intacta.
"""
import time
from datetime import datetime

from features.audit.adapters.audit_log import AuditLog
from features.audit.domain.entry import AuditEntry, summarize_xml
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse


class AuditingWmlsPort:
    def __init__(self, inner, log: AuditLog, *, server: str) -> None:
        self._inner, self._log, self._server = inner, log, server

    def __getattr__(self, name):  # get_version, get_cap, close, etc.
        return getattr(self._inner, name)

    def _audited(self, operation: str, object_type: ObjectType, xml: str, call) -> WmlsResponse:
        summary = summarize_xml(object_type, xml)
        started = time.perf_counter()
        code, message = 0, ""
        try:
            response = call()
            code, message = response.result.code, response.result.supp_msg
            return response
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            self._log.append(AuditEntry(
                time=datetime.now().astimezone().isoformat(timespec="seconds"), operation=operation,
                object_type=object_type.value, uid_well=summary.uid_well, uid_wellbore=summary.uid_wellbore,
                uid=summary.uid, code=code, message=message, detail=summary.detail,
                duration_ms=int((time.perf_counter() - started) * 1000), server=self._server))

    def add_to_store(self, object_type: ObjectType, xml: str, options_in: str = "") -> WmlsResponse:
        return self._audited("AddToStore", object_type, xml,
                             lambda: self._inner.add_to_store(object_type, xml, options_in))

    def update_in_store(self, object_type: ObjectType, xml: str, options_in: str = "") -> WmlsResponse:
        return self._audited("UpdateInStore", object_type, xml,
                             lambda: self._inner.update_in_store(object_type, xml, options_in))

    def delete_from_store(self, object_type: ObjectType, query_xml: str, options_in: str = "") -> WmlsResponse:
        return self._audited("DeleteFromStore", object_type, query_xml,
                             lambda: self._inner.delete_from_store(object_type, query_xml, options_in))
