import httpx
import pytest

from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient, WmlsHttpError
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.test_http_client import OK_BODY


def _client(handler):
    return HttpxWmlsClient("https://example.test/witsml", "u", "p", transport=httpx.MockTransport(handler))


def test_response_carries_correlation_status_and_sizes():
    sent = {}

    def handler(request):
        sent["len"] = len(request.content)
        return httpx.Response(200, content=OK_BODY.encode(), headers={"x-correlation-id": "abc"})

    r = _client(handler).get_from_store(ObjectType.WELL, "<wells/>")
    assert r.call.correlation_id == "abc" and r.call.http_status == 200
    assert r.call.bytes_out == sent["len"] and r.call.bytes_in == len(OK_BODY.encode())
    assert r.call.body.startswith("<?xml")


def test_auth_error_carries_call_info():
    with pytest.raises(WmlsHttpError) as e:
        _client(lambda req: httpx.Response(401, headers={"x-correlation-id": "z"})).add_to_store(
            ObjectType.WELL, "<wells/>")
    assert e.value.call.http_status == 401 and e.value.call.correlation_id == "z"


def test_non_soap_500_keeps_the_body():
    with pytest.raises(WmlsHttpError) as e:
        _client(lambda req: httpx.Response(500, content=b"<html>proxy</html>")).add_to_store(
            ObjectType.WELL, "<wells/>")
    assert e.value.call.body.startswith("<html") and e.value.call.http_status == 500


def test_call_info_does_not_change_response_equality():
    from features.witsml_transmission.domain.soap import parse_response
    r = _client(lambda req: httpx.Response(200, content=OK_BODY.encode())).get_from_store(ObjectType.WELL, "<wells/>")
    assert r == parse_response(OK_BODY)
