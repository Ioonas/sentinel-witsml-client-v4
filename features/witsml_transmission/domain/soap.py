"""Sobre SOAP 1.1 de WMLS y lectura de respuestas. Dominio puro."""
from typing import Dict
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from features.witsml_transmission.domain.models import (
    WMLS_MESSAGE_NAMESPACE,
    Function,
    WmlsResponse,
    WmlsResult,
)

# Se reexportan los constructores de objetos por compatibilidad con código existente.
from features.witsml_transmission.domain.objects import (  # noqa: F401
    log_xml,
    query_xml,
    well_xml,
    wellbore_xml,
)

_SOAP_ENV = "http://schemas.xmlsoap.org/soap/envelope/"


def soap_action(method: str | Function) -> str:
    name = method.value if isinstance(method, Function) else method
    return f'"http://www.witsml.org/action/120/Store.{name}"'


def envelope(method: str | Function, params: Dict[str, str]) -> str:
    name = method.value if isinstance(method, Function) else method
    inner = "".join(f"<{k}>{escape(v)}</{k}>" for k, v in params.items())
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<soapenv:Envelope xmlns:soapenv="{_SOAP_ENV}" '
        f'xmlns:wmls="{WMLS_MESSAGE_NAMESPACE}"><soapenv:Header/><soapenv:Body>'
        f"<wmls:{name}>{inner}</wmls:{name}>"
        "</soapenv:Body></soapenv:Envelope>"
    )


class SoapFault(RuntimeError):
    """El servidor respondió un SOAP Fault sin código WMLS."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_response(body: str | bytes) -> WmlsResponse:
    """
    Lee Result, XMLout, CapabilitiesOut y SuppMsgOut con un parser XML, sin
    depender del prefijo de namespace que use el servidor.
    """
    data = body.encode("utf-8") if isinstance(body, str) else body
    root = ElementTree.fromstring(data)
    values: Dict[str, str] = {}
    fault = None
    for el in root.iter():
        tag = _local(el.tag)
        if tag in ("Result", "XMLout", "CapabilitiesOut", "SuppMsgOut") and tag not in values:
            values[tag] = el.text or ""
        elif tag == "faultstring":
            fault = el.text or ""
    if "Result" not in values:
        raise SoapFault(fault or "Respuesta WMLS sin elemento Result")
    raw = values["Result"].strip()
    supp = values.get("SuppMsgOut", "")
    try:
        result = WmlsResult(int(raw), supp)
        text = ""
    except ValueError:
        # GetVersion y GetBaseMsg devuelven texto; se consideran exitosos si no está vacío.
        result = WmlsResult(1 if raw else -1, supp)
        text = raw
    return WmlsResponse(result, values.get("XMLout", ""), values.get("CapabilitiesOut", ""), text)
