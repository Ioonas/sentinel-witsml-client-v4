"""Adaptador SOAP 1.1 sobre httpx que implementa WmlsPort. Único módulo con red."""
import base64
import dataclasses
from typing import Dict, Optional

import httpx

from features.witsml_transmission.domain.models import CallInfo, Function, ObjectType, WmlsResponse
from features.witsml_transmission.domain.soap import envelope, parse_response, soap_action
from shared.app_metadata import APP_NAME, APP_VERSION

# Store API §6.5.2: el cliente MUST identificarse con User-Agent (producto/versión), o -472.
USER_AGENT = f"{APP_NAME.replace(' ', '')}/{APP_VERSION}"


def _retry_after(value: str) -> Optional[float]:
    """Retry-After en segundos (no se interpreta la forma de fecha HTTP)."""
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


class WmlsHttpError(RuntimeError):
    def __init__(self, status: int, message: str, retry_after: Optional[float] = None,
                 call: Optional[CallInfo] = None) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.retry_after = retry_after
        self.call = call


class HttpxWmlsClient:
    def __init__(self, url: str, user: str, password: str, *, timeout: float = 60.0,
                 transport: Optional[httpx.BaseTransport] = None, verify: bool | str = True) -> None:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._url = url
        self._client = httpx.Client(
            timeout=timeout,
            transport=transport,
            verify=verify,
            headers={
                "Authorization": f"Basic {token}",
                "User-Agent": USER_AGENT,
                # Store API §3.3: el servidor MUST comprimir la respuesta; httpx la descomprime.
                "Accept-Encoding": "gzip",
            },
        )
        self.last_content_encoding = ""

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "HttpxWmlsClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _call(self, function: Function, params: Dict[str, str]) -> WmlsResponse:
        body = envelope(function, params).encode("utf-8")
        response = self._client.post(
            self._url,
            content=body,
            headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": soap_action(function)},
        )
        self.last_content_encoding = response.headers.get("content-encoding", "")
        call = CallInfo(correlation_id=response.headers.get("x-correlation-id", ""),
                        http_status=response.status_code, bytes_out=len(body),
                        bytes_in=len(response.content), body=response.text)
        if response.status_code in (401, 403):
            raise WmlsHttpError(response.status_code, "credenciales rechazadas", call=call)
        if response.status_code in (429, 503):
            raise WmlsHttpError(response.status_code, "servidor ocupado",
                                retry_after=_retry_after(response.headers.get("retry-after", "")), call=call)
        try:
            # Un SOAP Fault (HTTP 500) con Result también se interpreta como respuesta WMLS.
            return dataclasses.replace(parse_response(response.content), call=call)
        except Exception as exc:  # cuerpo no SOAP: proxy, HTML de error, etc.
            if response.is_success:
                raise
            raise WmlsHttpError(response.status_code, response.text[:200], call=call) from exc

    @staticmethod
    def _store(object_type: ObjectType, key: str, xml: str, options_in: str) -> Dict[str, str]:
        return {"WMLtypeIn": object_type.value, key: xml, "OptionsIn": options_in, "CapabilitiesIn": ""}

    def get_version(self) -> WmlsResponse:
        return self._call(Function.GET_VERSION, {})

    def get_cap(self, options_in: str) -> WmlsResponse:
        return self._call(Function.GET_CAP, {"OptionsIn": options_in})

    def get_base_msg(self, return_value: int) -> WmlsResponse:
        return self._call(Function.GET_BASE_MSG, {"ReturnValueIn": str(return_value)})

    def get_from_store(self, object_type: ObjectType, query_xml: str, options_in: str = "") -> WmlsResponse:
        return self._call(Function.GET_FROM_STORE, self._store(object_type, "QueryIn", query_xml, options_in))

    def add_to_store(self, object_type: ObjectType, xml: str, options_in: str = "") -> WmlsResponse:
        return self._call(Function.ADD_TO_STORE, self._store(object_type, "XMLin", xml, options_in))

    def update_in_store(self, object_type: ObjectType, xml: str, options_in: str = "") -> WmlsResponse:
        return self._call(Function.UPDATE_IN_STORE, self._store(object_type, "XMLin", xml, options_in))

    def delete_from_store(self, object_type: ObjectType, query_xml: str, options_in: str = "") -> WmlsResponse:
        return self._call(Function.DELETE_FROM_STORE, self._store(object_type, "QueryIn", query_xml, options_in))
