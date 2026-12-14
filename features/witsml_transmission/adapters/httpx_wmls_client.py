"""Adaptador SOAP 1.1 sobre httpx que implementa WmlsPort. Único módulo con red."""
import base64
import html
import re
from typing import Optional, Tuple

import httpx

from features.witsml_transmission.domain.models import ObjectType, WmlsResult
from features.witsml_transmission.domain.soap import envelope, soap_action

_RESULT = re.compile(r"<(?:\w+:)?Result>(-?\d+)<")
_SUPP = re.compile(r"<(?:\w+:)?SuppMsgOut>(.*?)</(?:\w+:)?SuppMsgOut>", re.S)
_XMLOUT = re.compile(r"<(?:\w+:)?XMLout>(.*?)</(?:\w+:)?XMLout>", re.S)


def parse_response(body: str) -> Tuple[WmlsResult, str]:
    """Extrae Result, SuppMsgOut y XMLout de la respuesta SOAP."""
    m = _RESULT.search(body)
    if m is None:
        raise ValueError("Respuesta WMLS sin elemento Result")
    supp = _SUPP.search(body)
    xml_out = _XMLOUT.search(body)
    return (
        WmlsResult(int(m.group(1)), html.unescape(supp.group(1)) if supp else ""),
        html.unescape(xml_out.group(1)) if xml_out else "",
    )


class HttpxWmlsClient:
    def __init__(self, url: str, user: str, password: str, *, timeout: float = 60.0,
                 transport: Optional[httpx.BaseTransport] = None) -> None:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._url = url
        self._client = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Basic {token}"},
        )

    def close(self) -> None:
        self._client.close()

    def _call(self, method: str, object_type: ObjectType, query_or_xml: str,
              type_key: str = "WMLtypeIn", body_key: str = "QueryIn") -> Tuple[WmlsResult, str]:
        params = {type_key: object_type.value, body_key: query_or_xml,
                  "OptionsIn": "", "CapabilitiesIn": ""}
        response = self._client.post(
            self._url,
            content=envelope(method, params).encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=utf-8",
                     "SOAPAction": soap_action(method)},
        )
        # Un fallo SOAP (HTTP 500) también trae Result en el cuerpo; se interpreta igual.
        return parse_response(response.text)

    def get_from_store(self, object_type: ObjectType, query_xml: str) -> Tuple[WmlsResult, str]:
        return self._call("WMLS_GetFromStore", object_type, query_xml)

    def add_to_store(self, object_type: ObjectType, xml: str) -> WmlsResult:
        return self._call("WMLS_AddToStore", object_type, xml, body_key="XMLin")[0]

    def update_in_store(self, object_type: ObjectType, xml: str) -> WmlsResult:
        return self._call("WMLS_UpdateInStore", object_type, xml, body_key="XMLin")[0]

    def delete_from_store(self, object_type: ObjectType, query_xml: str) -> WmlsResult:
        return self._call("WMLS_DeleteFromStore", object_type, query_xml)[0]
