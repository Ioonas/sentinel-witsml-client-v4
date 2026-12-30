"""
features/witsml_transmission/application/transmission_service.py
Servicio de orquestación de transmisión WITSML SOAP.
Aplica offsets de servidor y transformaciones matemáticas de unidades de medida (UOM)
antes de generar el lote de datos y despacharlo a los puertos de transporte.
"""
from datetime import datetime
from typing import List, Dict, Tuple, Optional, Any
from features.witsml_transmission.domain.models import (
    ServerTargetConfig, LogCurveDefinition, LogDataBatch, TransmissionResult,
    AuditSoapRecord, TrajectoryDataBatch, normalize_tls_version
)
from features.witsml_transmission.ports.witsml_transport import WitsmlTransportPort
from features.witsml_transmission.ports.witsml_repository import WitsmlAuditRepositoryPort
from features.witsml_transmission.domain.soap_builder import sanitize_wits_value, format_witsml_datetime
from shared.domain.uom import convert_value
from shared.licensing.domain.models import LicenseAccessDeniedError, SystemModule


class TransmissionService:
    """Caso de uso: despacho concurrente o individual de telemetría hacia servidores WITSML."""

    def __init__(
        self,
        transport: WitsmlTransportPort,
        audit_repo: Optional[WitsmlAuditRepositoryPort] = None,
        license_service=None,
    ):
        self.transport = transport
        self.audit_repo = audit_repo
        self.license_service = license_service

    def _ensure_module(self, module: SystemModule, message: Optional[str] = None) -> None:
        if self.license_service is None:
            return
        if not self.license_service.is_module_active(module.value):
            raise LicenseAccessDeniedError(
                module_name=module.value,
                message=message or (
                    f"La operación requiere el módulo '{module.value}' activo en su licencia."
                ),
            )

    @staticmethod
    def _target_is_optional(target: ServerTargetConfig) -> bool:
        key = str(getattr(target, "key", "primary") or "primary").strip().lower()
        return key in {"secondary", "internal"}

    def _ensure_multi_server(self, targets: List[ServerTargetConfig]) -> None:
        if len(targets) > 1 or any(self._target_is_optional(target) for target in targets):
            self._ensure_module(
                SystemModule.MULTI_SERVER,
                "El uso de servidores secundario/interno o la transmisión "
                "paralela requiere el módulo 'multi_server'.",
            )

    def dispatch_batch(
        self,
        targets: List[ServerTargetConfig],
        curves: List[LogCurveDefinition],
        raw_rows: List[Tuple[Any, List[Any]]],
        connection_id: Optional[int] = None,
        is_time_index: bool = False,
        uom_conversions: Optional[Dict[str, Dict[str, str]]] = None
    ) -> Dict[str, TransmissionResult]:
        """
        Aplica calibraciones de offset, transformaciones matemáticas de UOM y despacha el lote.
        :param uom_conversions: Diccionario opcional por mnemónico {'mnemonic': {'base_uom': 'm', 'target_uom': 'ft'}}
        """
        results: Dict[str, TransmissionResult] = {}
        if not targets or not raw_rows or not curves:
            return results

        self._ensure_multi_server(targets)

        conversions = uom_conversions or {}
        if conversions:
            self._ensure_module(
                SystemModule.UOM_CONVERSION,
                "La conversión dimensional de unidades requiere el módulo 'uom_conversion'.",
            )

        for target in targets:
            # 1. Preparar las filas ajustadas por offset y conversión UOM para este servidor
            prepared_rows: List[List[str]] = []
            server_offset = float(target.offset or 0.0)

            for raw_index, raw_values in raw_rows:
                # Ajuste del índice
                if is_time_index:
                    index_str = str(raw_index).strip()
                else:
                    try:
                        f_idx = float(raw_index) + server_offset
                        index_str = f"{f_idx:.2f}"
                    except (ValueError, TypeError):
                        index_str = str(raw_index)

                row_vals = [index_str]

                # Curvas secundarias (índices 1 a N)
                for c_idx, raw_v in enumerate(raw_values):
                    curve_def = curves[c_idx + 1] if (c_idx + 1) < len(curves) else None
                    mnem = curve_def.mnemonic if curve_def else ""

                    # Sanitizar valor crudo
                    sanitized = sanitize_wits_value(raw_v)

                    # Aplicar conversión matemática si existe
                    if sanitized != "-999.25" and mnem in conversions:
                        base_uom = conversions[mnem].get("base_uom")
                        target_uom = conversions[mnem].get("target_uom")
                        if base_uom and target_uom and base_uom != target_uom:
                            try:
                                f_numeric = float(sanitized)
                                converted_f = convert_value(f_numeric, base_uom, target_uom)
                            except (ValueError, TypeError):
                                converted_f = None
                            # Si la conversión falla, enviar nulo es más seguro
                            # que publicar un valor en la unidad equivocada.
                            sanitized = (
                                "-999.25"
                                if converted_f is None
                                else sanitize_wits_value(converted_f)
                            )

                    row_vals.append(sanitized)

                prepared_rows.append(row_vals)

            start_str = prepared_rows[0][0] if prepared_rows else "0.00"
            end_str = prepared_rows[-1][0] if prepared_rows else start_str

            batch = LogDataBatch(
                curve_definitions=curves,
                rows=prepared_rows,
                is_time_index=is_time_index,
                start_index_str=start_str,
                end_index_str=end_str
            )

            # 2. Despacho hacia el puerto de transporte
            res = self.transport.send_batch(target, batch)
            results[target.key] = res

            # 3. Auditoría forense
            if self.audit_repo:
                audit_rec = AuditSoapRecord(
                    connection_id=connection_id,
                    target_server=target.key,
                    timestamp_utc=format_witsml_datetime(),
                    operation="WMLS_UpdateInStore",
                    result_code=res.status_code,
                    latency_ms=res.latency_ms,
                    summary_msg=res.summary_message,
                    request_xml=res.request_soap,
                    response_xml=res.response_soap
                )
                self.audit_repo.log_event(audit_rec)

        return results

    def dispatch_trajectory(
        self,
        target: ServerTargetConfig,
        batch: TrajectoryDataBatch,
        connection_id: Optional[int] = None,
    ) -> TransmissionResult:
        """Crea o actualiza una trayectoria completa en un servidor WITSML."""
        self._ensure_multi_server([target])
        self._ensure_module(
            SystemModule.TRAJECTORY,
            "El envío de trayectorias requiere el módulo 'trajectory'.",
        )
        send = getattr(self.transport, "send_trajectory", None)
        if send is None:
            return TransmissionResult(
                success=False,
                status_code=-997,
                latency_ms=0.0,
                summary_message="El adaptador de transporte no soporta envío de trayectorias.",
            )

        result = send(target, batch)
        if self.audit_repo:
            audit_rec = AuditSoapRecord(
                connection_id=connection_id or 0,
                target_server=target.key,
                timestamp_utc=format_witsml_datetime(),
                operation="WMLS_UpdateInStore",
                result_code=result.status_code,
                latency_ms=result.latency_ms,
                summary_msg=result.summary_message,
                request_xml=result.request_soap,
                response_xml=result.response_soap,
            )
            self.audit_repo.log_event(audit_rec)
        return result

    def probe_connection(self, target: ServerTargetConfig) -> Tuple[bool, str, Dict[str, Any]]:
        """Comprueba conectividad y capacidades conservando el contexto TLS real."""
        self._ensure_multi_server([target])
        ok, message, data = self.transport.get_capabilities(target)
        payload = dict(data or {})
        payload.update({
            "server_name": target.display_name,
            "url": target.url,
            "ssl_protocol": normalize_tls_version(target.ssl_version),
            "verify_tls": bool(target.verify_tls),
            "timestamp": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
        })
        latency_ms = payload.get("latency_ms")
        if latency_ms is not None and "latency_get_cap_ms" not in payload:
            try:
                payload["latency_get_cap_ms"] = float(latency_ms)
            except (TypeError, ValueError):
                pass
        return ok, message, payload

    def fetch_wells(self, target: ServerTargetConfig) -> Tuple[bool, str, List[Dict[str, str]]]:
        """Obtiene la lista de pozos disponibles en el servidor."""
        self._ensure_multi_server([target])
        return self.transport.fetch_wells(target)

    def fetch_wellbores(self, target: ServerTargetConfig, uid_well: str) -> Tuple[bool, str, List[Dict[str, str]]]:
        """Obtiene las ramas asociadas a un pozo."""
        self._ensure_multi_server([target])
        return self.transport.fetch_wellbores(target, uid_well)

    def fetch_trajectories(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
    ) -> Tuple[bool, str, List[Dict[str, Any]]]:
        """Obtiene las trayectorias de un pozo; requiere el módulo 'trajectory'."""
        self._ensure_multi_server([target])
        self._ensure_module(
            SystemModule.TRAJECTORY,
            "La consulta de trayectorias requiere el módulo 'trajectory'.",
        )
        fetch = getattr(self.transport, "fetch_trajectories", None)
        if fetch is None:
            return False, "El adaptador de transporte no soporta trayectorias WITSML.", []
        return fetch(target, uid_well, uid_wellbore)

    def fetch_trajectory(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
        uid_trajectory: str,
    ) -> Tuple[bool, str, Optional[TrajectoryDataBatch]]:
        """Recupera una trayectoria completa; requiere el módulo 'trajectory'."""
        self._ensure_multi_server([target])
        self._ensure_module(
            SystemModule.TRAJECTORY,
            "La consulta de trayectorias requiere el módulo 'trajectory'.",
        )
        fetch = getattr(self.transport, "fetch_trajectory", None)
        if fetch is None:
            return False, "El adaptador de transporte no soporta consulta de trayectorias.", None
        return fetch(target, uid_well, uid_wellbore, uid_trajectory)