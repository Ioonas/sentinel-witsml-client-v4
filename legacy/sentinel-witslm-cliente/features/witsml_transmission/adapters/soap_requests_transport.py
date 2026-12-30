"""
features/witsml_transmission/adapters/soap_requests_transport.py
Adaptador de infraestructura para transporte SOAP WITSML sobre HTTPS mediante requests.Session.
Incorpora protección contra inyección de entidades externas XML (XXE) y soporte multi-TLS.
"""
import time
import ssl
import xml.etree.ElementTree as ET
from typing import Tuple, Dict, Any, List, Optional
import requests
from requests.adapters import HTTPAdapter

from features.witsml_transmission.ports.witsml_transport import WitsmlTransportPort
from features.witsml_transmission.domain.models import (
    ServerTargetConfig,
    LogDataBatch,
    TransmissionResult,
    TrajectoryDataBatch,
    normalize_tls_version,
)
from features.witsml_transmission.domain.soap_builder import (
    build_update_log_xml, build_update_in_store_soap, build_get_cap_soap,
    build_get_wells_soap, build_get_wellbores_soap,
    build_get_trajectories_soap, build_get_trajectory_soap,
    build_update_trajectory_soap, get_schema_details
)
from features.witsml_transmission.adapters.trajectory_file_reader import (
    TrajectoryFileReader
)


def _strip_ns(tag: str) -> str:
    """Elimina el prefijo de espacio de nombres XML (ej. '{http://...}well' -> 'well')."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _safe_xml_fromstring(xml_text: Any) -> ET.Element:
    """
    Parser XML seguro que previene ataques de entidades externas (XXE) y bombas DTD.
    Usa defusedxml si está disponible y, en su ausencia, rechaza explícitamente
    cualquier DTD o definición de entidad antes de delegar en ElementTree.
    """
    data = xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text
    if not data:
        raise ValueError("XML rechazado: contenido vacío")
    # La comprobación textual debe funcionar también con XML UTF-16, donde
    # los caracteres ASCII aparecen intercalados con bytes nulos.
    probe = data.replace(b"\x00", b"").lower()
    if b"<!doctype" in probe or b"<!entity" in probe:
        raise ValueError("XML rechazado: contiene DTD o entidades no permitidas")

    try:
        import defusedxml.ElementTree as DefusedET
        return DefusedET.fromstring(data)
    except ImportError:
        return ET.fromstring(data)


class CustomSSLAdapter(HTTPAdapter):
    """Adaptador de transporte HTTPS con negociación específica de versión TLS."""

    def __init__(
        self,
        ssl_version_choice: str = "TLS v1.2",
        verify_tls: bool = True,
        *args,
        **kwargs
    ):
        self.ssl_version_choice = normalize_tls_version(ssl_version_choice)
        self.verify_tls = bool(verify_tls)
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, *args, **kwargs):
        context = ssl.create_default_context()

        if self.verify_tls:
            context.check_hostname = True
            context.verify_mode = ssl.CERT_REQUIRED
        else:
            # Solo para certificados autofirmados de campo, habilitado de forma
            # explícita por el usuario en la configuración del servidor.
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE

        try:
            if self.ssl_version_choice == "TLS v1.3":
                context.minimum_version = ssl.TLSVersion.TLSv1_3
                context.maximum_version = ssl.TLSVersion.TLSv1_3
            else:
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                context.maximum_version = ssl.TLSVersion.TLSv1_2
        except (ValueError, AttributeError):
            # Si el runtime no expone la versión solicitada, se conserva el
            # contexto por defecto (verificado) en lugar de degradar la seguridad.
            pass

        kwargs['ssl_context'] = context
        return super().init_poolmanager(*args, **kwargs)


class SoapRequestsTransportAdapter(WitsmlTransportPort):
    """Implementación de transporte WITSML 1.4.1.1 SOAP mediante biblioteca requests."""

    def __init__(self, timeout_sec: int = 25):
        self.timeout_sec = timeout_sec

    def _create_session(self, target: ServerTargetConfig) -> requests.Session:
        session = requests.Session()
        if target.username and target.password:
            session.auth = (target.username, target.password)

        verify_tls = bool(getattr(target, 'verify_tls', True))
        session.verify = verify_tls
        ssl_choice = normalize_tls_version(
            str(getattr(target, 'ssl_version', 'TLS v1.2')).strip()
        )
        adapter = CustomSSLAdapter(ssl_version_choice=ssl_choice, verify_tls=verify_tls)
        session.mount("https://", adapter)
        session.mount("http://", HTTPAdapter())
        return session

    def _execute_soap_call(
        self,
        target: ServerTargetConfig,
        soap_action: str,
        payload_soap: str
    ) -> Tuple[bool, int, str, str, float]:
        """
        Ejecuta la llamada HTTP POST enviando el sobre SOAP y parseando la respuesta de forma segura.
        :return: (ok, status_code, xml_out_or_error, raw_response, latency_ms)
        """
        session = self._create_session(target)
        verify_tls = bool(getattr(target, 'verify_tls', True))
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{soap_action}"',
            "User-Agent": "Sentinel-WITSML-Client/3.4.0 (Industrial)"
        }

        t_start = time.perf_counter()
        try:
            resp = session.post(
                target.url,
                data=payload_soap.encode("utf-8"),
                headers=headers,
                timeout=self.timeout_sec,
                verify=verify_tls,
            )
            latency = (time.perf_counter() - t_start) * 1000.0

            if resp.status_code != 200:
                return False, -abs(resp.status_code), f"HTTP Error {resp.status_code}: {resp.reason}", resp.text, latency

            # Parseo seguro con mitigación de entidades externas
            root = _safe_xml_fromstring(resp.content)
            body = None
            for child in root:
                if _strip_ns(child.tag).lower() == "body":
                    body = child
                    break

            if body is None or len(body) == 0:
                return False, -1, "SOAP Body vacío en la respuesta", resp.text, latency

            response_node = body[0]
            result_code = 1
            xml_out = ""

            for elem in response_node:
                tag_name = _strip_ns(elem.tag)
                if tag_name == "Result":
                    try:
                        result_code = int(elem.text.strip())
                    except (ValueError, TypeError, AttributeError):
                        result_code = 1
                elif tag_name == "XMLout":
                    xml_out = elem.text or ""

            success = result_code > 0
            return success, result_code, xml_out, resp.text, latency

        except requests.exceptions.RequestException as e:
            latency = (time.perf_counter() - t_start) * 1000.0
            return False, -999, f"Excepción de transporte de red: {str(e)}", "", latency
        except (ET.ParseError, ValueError) as e:
            latency = (time.perf_counter() - t_start) * 1000.0
            return False, -998, f"Error al deserializar XML del servidor: {str(e)}", "", latency
        finally:
            session.close()

    def send_batch(self, target: ServerTargetConfig, batch: LogDataBatch) -> TransmissionResult:
        log_xml = build_update_log_xml(target, batch)
        soap_req = build_update_in_store_soap("log", log_xml)

        ok, code, xml_out, raw_resp, latency = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_UpdateInStore",
            soap_req
        )

        summary = "Transmisión exitosa" if ok else f"Fallo WITSML (Código {code})"
        if not ok and xml_out:
            summary += f": {xml_out[:120]}"

        return TransmissionResult(
            success=ok,
            status_code=code,
            latency_ms=latency,
            summary_message=summary,
            request_soap=soap_req,
            response_soap=raw_resp
        )

    def send_trajectory(
        self,
        target: ServerTargetConfig,
        batch: TrajectoryDataBatch,
    ) -> TransmissionResult:
        _, schema_version = get_schema_details(target.server_type)
        soap_req = build_update_trajectory_soap(
            batch, schema_version=schema_version
        )
        ok, code, xml_out, raw_resp, latency = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_UpdateInStore",
            soap_req,
        )
        summary = "Trayectoria transmitida" if ok else f"Fallo WITSML (Código {code})"
        if not ok and xml_out:
            summary += f": {xml_out[:120]}"
        return TransmissionResult(
            success=ok,
            status_code=code,
            latency_ms=latency,
            summary_message=summary,
            request_soap=soap_req,
            response_soap=raw_resp,
        )

    def get_capabilities(self, target: ServerTargetConfig) -> Tuple[bool, str, Dict[str, Any]]:
        soap_req = build_get_cap_soap("1.4.1.1")
        ok, code, xml_out, raw_resp, latency_ms = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_GetCap",
            soap_req
        )
        msg = "Capacidades obtenidas exitosamente" if ok else f"Error al consultar capacidades: {xml_out}"
        return ok, msg, {
            "raw_xml": xml_out,
            "raw_response": raw_resp,
            "latency_ms": latency_ms,
            "http_status": code,
            "supp_msg": "" if ok else msg,
        }

    def fetch_wells(self, target: ServerTargetConfig) -> Tuple[bool, str, List[Dict[str, str]]]:
        soap_req = build_get_wells_soap(target, return_all_fields=False)
        ok, code, xml_out, raw_resp, _ = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_GetFromStore",
            soap_req
        )
        if not ok or not xml_out:
            return False, f"Fallo al consultar pozos ({code})", []

        try:
            root = _safe_xml_fromstring(xml_out)
            wells = []
            for w in root.iter():
                if _strip_ns(w.tag) == "well":
                    uid = w.attrib.get("uid", "")
                    name = ""
                    for child in w:
                        if _strip_ns(child.tag) == "name":
                            name = child.text or ""
                            break
                    wells.append({"uid": uid, "name": name or uid})
            return True, f"Se encontraron {len(wells)} pozos", wells
        except (ET.ParseError, ValueError) as e:
            return False, f"XML de pozos malformado: {str(e)}", []

    def fetch_wellbores(self, target: ServerTargetConfig, uid_well: str) -> Tuple[bool, str, List[Dict[str, str]]]:
        soap_req = build_get_wellbores_soap(target, uid_well)
        ok, code, xml_out, raw_resp, _ = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_GetFromStore",
            soap_req
        )
        if not ok or not xml_out:
            return False, f"Fallo al consultar ramas ({code})", []

        try:
            root = _safe_xml_fromstring(xml_out)
            wellbores = []
            for wb in root.iter():
                if _strip_ns(wb.tag) == "wellbore":
                    uid = wb.attrib.get("uid", "")
                    name = ""
                    for child in wb:
                        if _strip_ns(child.tag) == "name":
                            name = child.text or ""
                            break
                    wellbores.append({"uid": uid, "name": name or uid})
            return True, f"Se encontraron {len(wellbores)} ramas", wellbores
        except (ET.ParseError, ValueError) as e:
            return False, f"XML de ramas malformado: {str(e)}", []

    def fetch_trajectories(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
    ) -> Tuple[bool, str, List[Dict[str, str]]]:
        _, schema_version = get_schema_details(target.server_type)
        soap_req = build_get_trajectories_soap(
            uid_well, uid_wellbore, schema_version=schema_version
        )
        ok, code, xml_out, _, _ = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_GetFromStore",
            soap_req,
        )
        if not ok or not xml_out:
            return False, f"Fallo al consultar trayectorias ({code})", []

        try:
            root = _safe_xml_fromstring(xml_out)
            trajectories: List[Dict[str, str]] = []
            for tr in root.iter():
                if _strip_ns(tr.tag) == "trajectory":
                    uid = tr.attrib.get("uid", "")
                    name = ""
                    for child in tr:
                        if _strip_ns(child.tag) == "name":
                            name = child.text or ""
                            break
                    trajectories.append({"uid": uid, "name": name or uid})
            return True, f"Se encontraron {len(trajectories)} trayectorias", trajectories
        except (ET.ParseError, ValueError) as e:
            return False, f"XML de trayectorias malformado: {str(e)}", []

    def fetch_trajectory(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
        uid_trajectory: str,
    ) -> Tuple[bool, str, Optional[TrajectoryDataBatch]]:
        _, schema_version = get_schema_details(target.server_type)
        soap_req = build_get_trajectory_soap(
            uid_well, uid_wellbore, uid_trajectory, schema_version=schema_version
        )
        ok, code, xml_out, _, _ = self._execute_soap_call(
            target,
            "http://www.witsml.org/action/120/Store.WMLS_GetFromStore",
            soap_req,
        )
        if not ok or not xml_out:
            return False, f"Fallo al consultar la trayectoria ({code})", None
        parsed_ok, parsed_msg, result = TrajectoryFileReader().parse_xml(
            xml_out.encode("utf-8"),
            source_path=f"WITSML:{target.key}",
        )
        if not parsed_ok or result is None:
            return False, parsed_msg, None
        return True, parsed_msg, result.batch