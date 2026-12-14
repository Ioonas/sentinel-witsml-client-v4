import httpx

from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient, parse_response
from features.witsml_transmission.domain.models import ObjectType

OK_BODY = ('<?xml version="1.0"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
           '<soap:Body><WMLS_GetFromStoreResponse xmlns="http://www.witsml.org/message/120">'
           '<Result>1</Result><XMLout>&lt;wells uid=&quot;A&quot;/&gt;</XMLout>'
           '</WMLS_GetFromStoreResponse></soap:Body></soap:Envelope>')


def test_parse_response_unescapes_xmlout():
    result, xml_out = parse_response(OK_BODY)
    assert result.ok
    assert xml_out == '<wells uid="A"/>'


def test_parse_negative_result_with_supp_msg():
    body = ('<soap:Envelope xmlns:soap="x"><soap:Body><Result>-409</Result>'
            '<SuppMsgOut>log requiere indexCurve.</SuppMsgOut></soap:Body></soap:Envelope>')
    result, _ = parse_response(body)
    assert result.code == -409
    assert not result.ok
    assert result.supp_msg == "log requiere indexCurve."


def test_client_sends_soap_action_and_basic_auth():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["action"] = request.headers["SOAPAction"]
        seen["auth"] = request.headers["Authorization"]
        return httpx.Response(200, text=OK_BODY)

    client = HttpxWmlsClient("https://example.test/witsml", "u", "p",
                             transport=httpx.MockTransport(handler))
    result, xml_out = client.get_from_store(ObjectType.WELL, "<wells/>")
    assert result.ok
    assert seen["action"] == '"http://www.witsml.org/action/120/Store.WMLS_GetFromStore"'
    assert seen["auth"] == "Basic dTpw"
