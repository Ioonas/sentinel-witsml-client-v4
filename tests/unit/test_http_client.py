import gzip

import httpx

from features.witsml_transmission.adapters.httpx_wmls_client import USER_AGENT, HttpxWmlsClient
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.soap import parse_response

OK_BODY = ('<?xml version="1.0"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
           '<soap:Body><WMLS_GetFromStoreResponse xmlns="http://www.witsml.org/message/120">'
           '<Result>1</Result><XMLout>&lt;wells uid=&quot;A&quot;/&gt;</XMLout>'
           '</WMLS_GetFromStoreResponse></soap:Body></soap:Envelope>')


def test_parse_response_unescapes_xmlout():
    r = parse_response(OK_BODY)
    assert r.result.ok
    assert r.xml_out == '<wells uid="A"/>'


def test_parse_negative_result_with_supp_msg():
    body = ('<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
            '<w:R xmlns:w="http://www.witsml.org/message/120"><w:Result>-409</w:Result>'
            '<w:SuppMsgOut>log requiere indexCurve.</w:SuppMsgOut></w:R></s:Body></s:Envelope>')
    r = parse_response(body)
    assert r.result.code == -409 and not r.result.ok
    assert r.result.supp_msg == "log requiere indexCurve."


def test_parse_text_result_of_get_version():
    body = ('<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
            '<witsml:WMLS_GetVersionResponse xmlns:witsml="http://www.witsml.org/message/120">'
            '<witsml:Result>1.4.1.1</witsml:Result></witsml:WMLS_GetVersionResponse></s:Body></s:Envelope>')
    r = parse_response(body)
    assert r.result.ok and r.text_result == "1.4.1.1"


def test_partial_result_flag():
    r = parse_response(OK_BODY.replace("<Result>1</Result>", "<Result>2</Result>"))
    assert r.result.ok and r.result.partial


def test_client_sends_required_headers_and_accepts_gzip():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.headers)
        return httpx.Response(200, content=gzip.compress(OK_BODY.encode()),
                              headers={"Content-Encoding": "gzip"})

    client = HttpxWmlsClient("https://example.test/witsml", "u", "p",
                             transport=httpx.MockTransport(handler))
    r = client.get_from_store(ObjectType.WELL, "<wells/>", "returnElements=id-only")
    assert r.result.ok and r.xml_out == '<wells uid="A"/>'
    assert client.last_content_encoding == "gzip"
    assert seen["soapaction"] == '"http://www.witsml.org/action/120/Store.WMLS_GetFromStore"'
    assert seen["authorization"] == "Basic dTpw"
    assert seen["user-agent"] == USER_AGENT
    assert "gzip" in seen["accept-encoding"]
