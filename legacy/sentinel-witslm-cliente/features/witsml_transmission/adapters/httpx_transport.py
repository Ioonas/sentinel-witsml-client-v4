"""
features/witsml_transmission/adapters/httpx_transport.py
Adaptador de transporte SOAP WITSML de alto rendimiento sobre HTTP/2 utilizando httpx.
Implementa WitsmlTransportPort y utiliza lxml.etree con parser defensivo anti-XXE en C.
"""
import ssl
import time
from typing import Tuple, Dict, Any, List, Optional
import httpx

try:
    from lxml import etree as ET
    HAS_LXML = True
except (ImportError, ModuleNotFoundError):
    import xml.etree.ElementTree as ET
    HAS_LXML = False

from features.witsml_transmission.ports.witsml_transport import WitsmlTransportPort
from features.witsml_transmission.domain.models import (
    ServerTargetConfig, LogDataBatch, TransmissionResult, TrajectoryDataBatch,
    normalize_tls_version
)
from features.witsml_transmission.domain.soap_builder import (
    build_update_log_xml, build_update_in_store_soap,
    build_get_cap_soap, build_get_wells_soap, build_get_wellbores_soap,
    build_get_trajectories_soap, build_get_trajectory_soap,
    build_update_trajectory_soap, get_schema_details, WITSML_ACTION_PREFIX
)
from features.witsml_transmission.adapters.trajectory_file_reader import (
    TrajectoryFileReader
)


def _strip_ns(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def safe_xml_parse(xml_bytes: bytes) -> Any:
    """
    Parser defensivo: rechaza DTD, entidades y codificaciones UTF-16.

    lxml se configura sin resolución de entidades ni acceso a red. En el
    fallback de la librería estándar se rechazan explícitamente las mismas
    construcciones antes de delegar en ElementTree.
    """
    if not isinstance(xml_bytes, (bytes, bytearray)) or not bytes(xml_bytes).strip():
        raise ValueError("XML vacío")

    raw = bytes(xml_bytes)
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:128]:
        raise ValueError("Codificación UTF-16 no permitida en respuestas SOAP")
    lowered = raw[:4096].lower()
    if b"encoding=\"utf-16\"" in lowered or b"encoding='utf-16'" in lowered:
        raise ValueError("Codificación UTF-16 no permitida en respuestas SOAP")
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise ValueError("DTD/entidades no permitidas en respuestas SOAP")

    if HAS_LXML:
        parser = ET.XMLParser(
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
            dtd_validation=False,
            huge_tree=False,
        )
        return ET.fromstring(raw, parser=parser)
    return ET.fromstring(raw)


class HttpxTransportAdapter(WitsmlTransportPort):
    """Implementación oficial del transporte SOAP WITSML con HTTP/2 multiplexado."""

    def __init__(self, timeout_sec: float = 25.0):
        self.timeout_sec = timeout_sec
        self._clients: Dict[str, httpx.Client] = {}

    @staticmethod
    def _build_ssl_context(target: ServerTargetConfig) -> ssl.SSLContext:
        """Construye un contexto que fija la versión TLS elegida por el usuario.

        Es importante pasar siempre este contexto a httpx, incluso cuando
        ``verify_tls`` es falso. Si se usa ``verify=False`` httpx crea su propio
        contexto y se pierde la restricción TLS 1.2/TLS 1.3 seleccionada.
        """
        ssl_choice = normalize_tls_version(
            str(getattr(target, "ssl_version", "TLS v1.2")).strip()
        )
        ssl_ctx = ssl.create_default_context()
        if bool(getattr(target, "verify_tls", True)):
            ssl_ctx.check_hostname = True
            ssl_ctx.verify_mode = ssl.CERT_REQUIRED
        else:
            # Certificado autofirmado de campo: se desactiva la verificación,
            # pero el contexto sigue fijando la versión TLS seleccionada.
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE

        if ssl_choice == "TLS v1.3":
            ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_3
            ssl_ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        else:
            ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ssl_ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        return ssl_ctx

    def _get_client(self, target: ServerTargetConfig) -> httpx.Client:
        ssl_choice = normalize_tls_version(
            str(getattr(target, "ssl_version", "TLS v1.2")).strip()
        )
        verify_tls = bool(getattr(target, "verify_tls", True))
        password_fingerprint = hash(str(getattr(target, "password", "") or ""))
        client_key = (
            f"{target.key}_{target.url}_{ssl_choice}_{verify_tls}_"
            f"{target.username}_{password_fingerprint}"
        )
        if client_key not in self._clients:
            auth = (
                (target.username, target.password)
                if target.username and target.password
                else None
            )

            client = httpx.Client(
                http2=True,
                auth=auth,
                verify=self._build_ssl_context(target),
                timeout=self.timeout_sec,
            )
            self._clients[client_key] = client
        return self._clients[client_key]

    def _execute_soap_call(
        self,
        target: ServerTargetConfig,
        method_name: str,
        soap_body: str
    ) -> Tuple[bool, int, str, str, float, str]:
        t_start = time.perf_counter()
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{WITSML_ACTION_PREFIX}{method_name}"',
            "User-Agent": "Sentinel-WITSML-Client/3.4.0  (Sentinel HTTP/2 Engine)"
        }
        client = self._get_client(target)
        try:
            resp = client.post(target.url, content=soap_body.encode("utf-8"), headers=headers)
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 1)

            if resp.status_code != 200:
                return False, -resp.status_code, "", resp.text, latency_ms, f"HTTP Error {resp.status_code}"

            soap_tree = safe_xml_parse(resp.content)

            result_code = 1
            for elem in soap_tree.iter():
                tag_local = _strip_ns(elem.tag).lower()
                if tag_local in ("result", "return"):
                    try:
                        result_code = int((elem.text or "").strip())
                    except (ValueError, TypeError):
                        result_code = 1
                    break

            out_content = ""
            supp_msg = ""
            for elem in soap_tree.iter():
                tag_local = _strip_ns(elem.tag).lower()
                text_val = (elem.text or "").strip()
                if tag_local in ("xmlout", "capabilitiesout"):
                    if text_val:
                        out_content = text_val
                elif tag_local == "suppmsgout":
                    supp_msg = text_val

            success = result_code > 0
            return success, result_code, out_content, resp.text, latency_ms, supp_msg

        except httpx.RequestError as e:
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
            return False, -999, "", "", latency_ms, f"Fallo HTTP/2: {str(e)}"
        except Exception as e:
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
            return False, -998, "", "", latency_ms, f"Error al parsear XML: {str(e)}"

    def send_batch(self, target: ServerTargetConfig, batch: LogDataBatch) -> TransmissionResult:
        log_xml = build_update_log_xml(target, batch)
        soap_body = build_update_in_store_soap("log", log_xml)

        ok, code, _, raw_resp, latency, supp_msg = self._execute_soap_call(
            target, "WMLS_UpdateInStore", soap_body
        )

        msg = "Transmisión exitosa" if ok else f"Fallo WITSML ({code}): {supp_msg}"
        return TransmissionResult(
            success=ok,
            status_code=code,
            latency_ms=latency,
            summary_message=msg,
            request_soap=soap_body,
            response_soap=raw_resp
        )

    def send_trajectory(
        self,
        target: ServerTargetConfig,
        batch: TrajectoryDataBatch,
    ) -> TransmissionResult:
        _, schema_version = get_schema_details(target.server_type)
        soap_body = build_update_trajectory_soap(batch, schema_version=schema_version)

        ok, code, _, raw_resp, latency, supp_msg = self._execute_soap_call(
            target, "WMLS_UpdateInStore", soap_body
        )

        msg = "Trayectoria transmitida" if ok else f"Fallo WITSML ({code}): {supp_msg}"
        return TransmissionResult(
            success=ok,
            status_code=code,
            latency_ms=latency,
            summary_message=msg,
            request_soap=soap_body,
            response_soap=raw_resp,
        )

    def get_capabilities(self, target: ServerTargetConfig) -> Tuple[bool, str, Dict[str, Any]]:
        soap_body = build_get_cap_soap("1.4.1.1")
        ok, code, xml_out, raw_resp, latency_ms, msg = self._execute_soap_call(
            target, "WMLS_GetCap", soap_body
        )
        return ok, msg or ("Capacidades obtenidas" if ok else f"Error {code}"), {
            "raw_xml": xml_out,
            "raw_response": raw_resp,
            "latency_ms": latency_ms,
            "http_status": code,
            "supp_msg": msg,
        }

    def fetch_wells(self, target: ServerTargetConfig) -> Tuple[bool, str, list]:
        soap_body = build_get_wells_soap(target, return_all_fields=False)
        ok, code, xml_out, _, _, msg = self._execute_soap_call(
            target, "WMLS_GetFromStore", soap_body
        )
        if not ok or not xml_out:
            return False, msg or f"Error al consultar pozos ({code})", []

        try:
            tree = safe_xml_parse(xml_out.encode("utf-8"))
            wells = []
            for w in tree.iter():
                if _strip_ns(w.tag).lower() == "well":
                    uid = w.attrib.get("uid", "")
                    name = ""
                    for child in w:
                        if _strip_ns(child.tag).lower() == "name":
                            name = child.text or ""
                            break
                    wells.append({"uid": uid, "name": name or uid})
            return True, f"Se encontraron {len(wells)} pozos", wells
        except Exception as e:
            return False, f"Error al parsear XML de pozos: {str(e)}", []

    def fetch_wellbores(self, target: ServerTargetConfig, uid_well: str) -> Tuple[bool, str, list]:
        soap_body = build_get_wellbores_soap(target, uid_well)
        ok, code, xml_out, _, _, msg = self._execute_soap_call(
            target, "WMLS_GetFromStore", soap_body
        )
        if not ok or not xml_out:
            return False, msg or f"Error al consultar ramas ({code})", []

        try:
            tree = safe_xml_parse(xml_out.encode("utf-8"))
            wellbores = []
            for wb in tree.iter():
                if _strip_ns(wb.tag).lower() == "wellbore":
                    uid = wb.attrib.get("uid", "")
                    name = ""
                    for child in wb:
                        if _strip_ns(child.tag).lower() == "name":
                            name = child.text or ""
                            break
                    wellbores.append({"uid": uid, "name": name or uid})
            return True, f"Se encontraron {len(wellbores)} ramas", wellbores
        except Exception as e:
            return False, f"Error al parsear XML de ramas: {str(e)}", []

    def fetch_trajectories(self, target: ServerTargetConfig, uid_well: str, uid_wellbore: str) -> Tuple[bool, str, list]:
        _, schema_version = get_schema_details(target.server_type)
        soap_body = build_get_trajectories_soap(
            uid_well, uid_wellbore, schema_version=schema_version
        )
        ok, code, xml_out, _, _, msg = self._execute_soap_call(
            target, "WMLS_GetFromStore", soap_body
        )
        if not ok or not xml_out:
            return False, msg or f"Error al consultar trayectorias ({code})", []

        try:
            tree = safe_xml_parse(xml_out.encode("utf-8"))
            trajectories = []
            for tr in tree.iter():
                if _strip_ns(tr.tag).lower() == "trajectory":
                    uid = tr.attrib.get("uid", "")
                    name = ""
                    for child in tr:
                        if _strip_ns(child.tag).lower() == "name":
                            name = child.text or ""
                            break
                    trajectories.append({"uid": uid, "name": name or uid})
            return True, f"Se encontraron {len(trajectories)} trayectorias", trajectories
        except Exception as e:
            return False, f"Error al parsear XML de trayectorias: {str(e)}", []

    def fetch_trajectory(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
        uid_trajectory: str,
    ) -> Tuple[bool, str, Optional[TrajectoryDataBatch]]:
        _, schema_version = get_schema_details(target.server_type)
        soap_body = build_get_trajectory_soap(
            uid_well, uid_wellbore, uid_trajectory, schema_version=schema_version
        )
        ok, code, xml_out, _, _, msg = self._execute_soap_call(
            target, "WMLS_GetFromStore", soap_body
        )
        if not ok or not xml_out:
            return False, msg or f"Error al consultar la trayectoria ({code})", None

        parsed_ok, parsed_msg, result = TrajectoryFileReader().parse_xml(
            xml_out.encode("utf-8"),
            source_path=f"WITSML:{target.key}",
        )
        if not parsed_ok or result is None:
            return False, parsed_msg, None
        return True, parsed_msg, result.batch

    def close(self):
        for client in self._clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._clients.clear()