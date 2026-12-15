"""
Fase 5 contra el DataStore real: cada escritura deja su ID de correlación y solo
las rechazadas guardan el XML. Crea objetos SWC-TEST y los borra al terminar.
"""
import os
import time

import pytest

from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.audit_xml_store import AuditXmlStore
from features.audit.adapters.auditing_port import AuditingWmlsPort
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = [pytest.mark.skipif(not (URL and USER and PWD), reason="sin credenciales WMLS"),
              pytest.mark.skipif(os.environ.get("WMLS_ALLOW_WRITES") != "1", reason="escrituras no autorizadas")]
TS = time.strftime("%Y%m%d%H%M%S")
NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


def test_correlation_on_success_and_xml_only_on_rejection(tmp_path):
    w, b = f"SWC-TEST-W-AU{TS}", f"SWC-TEST-B-AU{TS}"
    log, store = AuditLog(tmp_path / "audit.jsonl"), AuditXmlStore(tmp_path / "audit-xml.jsonl")
    with HttpxWmlsClient(URL, USER, PWD) as inner:
        port = AuditingWmlsPort(inner, log, server=URL, xml_store=store)
        try:
            assert port.add_to_store(ObjectType.WELL, o.well_xml(w, "sonda auditoría")).result.ok
            ok = log.recent()[0]
            assert len(ok.correlation_id) >= 16 and ok.http_status == 200 and ok.bytes_out > 0
            assert store.get(ok.id) is None and ok.name == "sonda auditoría"

            bad = f'<wellbores {NS}><wellbore uidWell="{w}" uid="{b}"><name>x</name></wellbore></wellbores>'
            assert port.add_to_store(ObjectType.WELLBORE, bad).result.code == -409
            rejected = log.recent()[0]
            saved = store.get(rejected.id)
            assert rejected.correlation_id and rejected.correlation_id != ok.correlation_id
            assert saved["xml_in"] == bad and "-409" in saved["response"]
        finally:
            inner.delete_from_store(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
            inner.delete_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
