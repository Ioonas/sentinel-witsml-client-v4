import dataclasses

import httpx
import pytest

from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.audit_xml_store import AuditXmlStore
from features.audit.adapters.auditing_port import AuditingWmlsPort
from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import CallInfo, ObjectType, WmlsResponse, WmlsResult
from tests.unit.fakes import FakeWmls

CALL = CallInfo(correlation_id="corr-1", http_status=200, bytes_out=900, bytes_in=300, body="<soap>resp</soap>")
LOG = o.log_append_xml("W", "B", "L", ["MD", "ROP"], ["m", "m/h"], [["1", "2"], ["2", "3"]])


class Scripted(FakeWmls):
    def __init__(self, result=None, exc=None):
        super().__init__()
        self.result, self.exc = result, exc

    def update_in_store(self, object_type, xml, options_in=""):
        if self.exc:
            raise self.exc
        return WmlsResponse(self.result, call=CALL)


def _port(tmp_path, inner):
    log, xml = AuditLog(tmp_path / "audit.jsonl"), AuditXmlStore(tmp_path / "audit-xml.jsonl")
    return AuditingWmlsPort(inner, log, server="s", xml_store=xml), log, xml


def test_success_keeps_identification_but_no_xml(tmp_path):
    port, log, xml = _port(tmp_path, Scripted(WmlsResult(1)))
    port.update_in_store(ObjectType.LOG, LOG, "compressionMethod=none")
    e = log.recent()[0]
    assert (e.correlation_id, e.http_status, e.bytes_out, e.bytes_in) == ("corr-1", 200, 900, 300)
    assert (e.curves, e.index_range, e.options_in) == ("MD,ROP", "1 → 2", "compressionMethod=none")
    assert e.id and xml.get(e.id) is None
    assert not (tmp_path / "audit-xml.jsonl").exists()


def test_wmls_rejection_stores_request_and_response(tmp_path):
    port, log, xml = _port(tmp_path, Scripted(WmlsResult(-452, "unidad")))
    port.update_in_store(ObjectType.LOG, LOG, "x=1")
    saved = xml.get(log.recent()[0].id)
    assert saved["xml_in"] == LOG and saved["options_in"] == "x=1" and saved["response"] == "<soap>resp</soap>"


def test_network_failure_stores_request_and_error(tmp_path):
    port, log, xml = _port(tmp_path, Scripted(exc=httpx.ConnectError("sin red")))
    with pytest.raises(httpx.ConnectError):
        port.update_in_store(ObjectType.LOG, LOG)
    e = log.recent()[0]
    saved = xml.get(e.id)
    assert saved["xml_in"] == LOG and saved["response"] == "" and "ConnectError" in saved["error"]
    assert e.http_status == 0 and e.correlation_id == ""


def test_http_error_keeps_non_soap_body(tmp_path):
    err = WmlsHttpError(500, "proxy", call=dataclasses.replace(CALL, http_status=500, body="<html>502</html>"))
    port, log, xml = _port(tmp_path, Scripted(exc=err))
    with pytest.raises(WmlsHttpError):
        port.update_in_store(ObjectType.LOG, LOG)
    e = log.recent()[0]
    assert e.http_status == 500 and xml.get(e.id)["response"] == "<html>502</html>"


def test_xml_store_rotates_and_finds_older_files(tmp_path):
    store = AuditXmlStore(tmp_path / "audit-xml.jsonl", max_bytes=2000, keep=5)
    for i in range(40):
        store.put(f"id{i}", xml_in="x" * 300, options_in="", response="", error="")
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names[0] == "audit-xml.jsonl" and names[-1] == "audit-xml.jsonl.5" and len(names) == 6
    assert store.get("id39")["xml_in"] == "x" * 300
    assert store.get("id33") is not None and store.get("id0") is None
