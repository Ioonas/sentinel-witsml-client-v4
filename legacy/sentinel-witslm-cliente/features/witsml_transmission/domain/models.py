"""
features/witsml_transmission/domain/models.py
Entidades de dominio inmutables para el subsistema de transmisión WITSML STORE API.
Independiente de PySide6, bases de datos o librerías de red.

El contrato histórico (curve_definitions/rows) y el contrato por canales
(channels/values/index_value) conviven para no romper workers ni vistas que
todavía consumen el primero.
"""
from dataclasses import dataclass
from typing import Dict, Any, List, Optional


def normalize_tls_version(value: Any) -> str:
    """
    Normaliza una preferencia de TLS a las dos versiones soportadas.

    La UI solo expone TLS 1.2 y TLS 1.3. Cualquier valor heredado (SSLv3,
    TLS 1.0, TLS 1.1, 'auto', vacío) se eleva a TLS 1.2 como mínimo seguro.
    """
    text = str(value or "").strip().lower().replace("_", ".").replace(" ", "")
    if "1.3" in text:
        return "TLS v1.3"
    return "TLS v1.2"


@dataclass(frozen=True)
class LogCurveDefinition:
    """Definición inmutable de curva WITSML."""
    mnemonic: str
    uom: str = "unitless"
    description: str = ""
    is_index: bool = False
    index_type: str = "none"  # "depth", "time", "none"
    type_log_data: str = "double"


# Alias para compatibilidad con workers y vistas históricas.
CurveDefinition = LogCurveDefinition


@dataclass(frozen=True)
class ServerTargetConfig:
    """Configuración inmutable de un servidor destino WITSML."""
    key: str
    display_name: str
    url: str
    username: str = ""
    password: str = ""
    uid_well: str = ""
    name_well: str = ""
    uid_wellbore: str = ""
    name_wellbore: str = ""
    uid_log: str = ""
    name_log: str = ""
    uid_trajectory: str = ""
    name_trajectory: str = ""
    offset: float = 0.0
    ssl_version: str = "TLS v1.2"
    server_type: str = "RN"
    enabled: bool = True
    # La verificación TLS debe ser explícita para desactivarse.
    verify_tls: bool = True
    inherit_offset: bool = False


class LogDataBatch:
    """
    Lote de datos de curvas preparado para serialización y despacho SOAP.

    Contrato histórico:
        LogDataBatch(curve_definitions=..., rows=..., start_index_str=...,
                     end_index_str=..., is_time_index=...)

    Contrato por canales:
        LogDataBatch(channels=..., values=..., index_value=...,
                     index_type=..., index_uom=..., timestamp_utc=...)
    """

    def __init__(
        self,
        curve_definitions: Optional[List[LogCurveDefinition]] = None,
        rows: Optional[List[List[Any]]] = None,
        start_index_str: str = "",
        end_index_str: str = "",
        is_time_index: Optional[bool] = None,
        *,
        channels: Optional[List[LogCurveDefinition]] = None,
        values: Optional[Dict[str, Any]] = None,
        index_value: Any = None,
        index_type: Optional[str] = None,
        index_uom: Optional[str] = None,
        timestamp_utc: str = "",
    ):
        definitions = list(
            curve_definitions if curve_definitions is not None else (channels or [])
        )
        channel_values = dict(values or {})
        row_values = [list(row) for row in (rows or [])]

        if index_type is None:
            index_type = "time" if is_time_index is True else "depth"
        if is_time_index is None:
            is_time_index = index_type == "time"

        if index_value is None and row_values and row_values[0]:
            index_value = row_values[0][0]

        if not start_index_str and index_value is not None:
            start_index_str = str(index_value)
        if not end_index_str and row_values and row_values[-1]:
            end_index_str = str(row_values[-1][0])
        if not end_index_str:
            end_index_str = start_index_str

        if index_uom is None:
            index_curve = next(
                (curve for curve in definitions if getattr(curve, "is_index", False)),
                None,
            )
            index_uom = getattr(index_curve, "uom", None) or "m"

        if not channel_values and row_values and definitions:
            first_row = row_values[0]
            channel_values = {
                curve.mnemonic: first_row[pos]
                for pos, curve in enumerate(definitions)
                if pos < len(first_row)
            }

        # Si el lote llega por canales, materializa una fila compatible con el
        # contrato histórico y con build_update_log_xml.
        if not row_values and definitions and index_value is not None:
            row = []
            has_index_curve = False
            for curve in definitions:
                if getattr(curve, "is_index", False):
                    has_index_curve = True
                    row.append(index_value)
                else:
                    row.append(channel_values.get(curve.mnemonic, ""))
            if not has_index_curve:
                row.insert(0, index_value)
            row_values = [row]

        self.curve_definitions = definitions
        self.rows = row_values
        self.start_index_str = str(start_index_str)
        self.end_index_str = str(end_index_str)
        self.is_time_index = bool(is_time_index)

        self.channels = definitions
        self.values = channel_values
        self.index_value = index_value
        self.index_type = str(index_type)
        self.index_uom = str(index_uom)
        self.timestamp_utc = timestamp_utc

    def __repr__(self) -> str:
        return (
            "LogDataBatch("
            f"curves={len(self.curve_definitions)}, rows={len(self.rows)}, "
            f"start={self.start_index_str!r}, end={self.end_index_str!r}, "
            f"is_time_index={self.is_time_index})"
        )


@dataclass(frozen=True)
class TrajectoryStation:
    """Representa una estación individual de levantamiento direccional (survey)."""
    uid: str
    md: float
    tvd: float
    incl: float
    azi: float
    disp_ns: float = 0.0
    disp_ew: float = 0.0
    vert_sect: float = 0.0
    dls: float = 0.0
    type_traj_station: str = "unknown"
    d_tim_stn: Optional[str] = None
    md_uom: str = "m"
    angle_uom: str = "dega"
    dls_uom: str = "dega/30m"


@dataclass(frozen=True)
class TrajectoryDataBatch:
    """Contenedor de estaciones de trayectoria y metadatos de contexto del pozo."""
    uid_well: str
    name_well: str
    uid_wellbore: str
    name_wellbore: str
    uid_trajectory: str
    name_trajectory: str
    stations: List[TrajectoryStation]
    schema_version: str = "1.4.1.1"

    @property
    def md_mn(self) -> float:
        if not self.stations:
            return 0.0
        return min(stn.md for stn in self.stations)

    @property
    def md_mx(self) -> float:
        if not self.stations:
            return 0.0
        return max(stn.md for stn in self.stations)

    @property
    def md_uom(self) -> str:
        if self.stations:
            return self.stations[0].md_uom
        return "m"


@dataclass(frozen=True)
class TrajectoryImportResult:
    """Resultado de una importación local de trayectoria con trazabilidad de origen."""
    batch: TrajectoryDataBatch
    source_path: str
    source_format: str
    source_units: str = ""
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class TransmissionResult:
    """Resultado formal del intento de transmisión de un lote hacia un servidor."""
    success: bool
    status_code: int
    latency_ms: float
    summary_message: str
    request_soap: str = ""
    response_soap: str = ""


class AuditSoapRecord:
    """
    Registro de auditoría para la bitácora circular SOAP.

    Acepta tanto el contrato histórico (operation/result_code/summary_msg/
    request_xml/response_xml/timestamp_utc) como el contrato nuevo
    (status_code/summary/request_soap/response_soap/created_at).
    """

    def __init__(
        self,
        connection_id: int = 0,
        target_server: str = "",
        timestamp_utc: str = "",
        operation: str = "",
        result_code: int = 0,
        latency_ms: float = 0.0,
        summary_msg: str = "",
        request_xml: str = "",
        response_xml: str = "",
        *,
        status_code: Optional[int] = None,
        summary: Optional[str] = None,
        request_soap: Optional[str] = None,
        response_soap: Optional[str] = None,
        created_at: str = "",
    ):
        final_status = int(result_code if status_code is None else status_code)
        final_summary = summary_msg if summary is None else summary
        final_request = request_xml if request_soap is None else request_soap
        final_response = response_xml if response_soap is None else response_soap
        final_created = created_at or timestamp_utc
        final_timestamp = timestamp_utc or created_at

        self.connection_id = int(connection_id)
        self.target_server = str(target_server)

        # Contrato histórico.
        self.timestamp_utc = final_timestamp
        self.operation = operation or "WMLS_UpdateInStore"
        self.result_code = final_status
        self.latency_ms = float(latency_ms)
        self.summary_msg = final_summary
        self.request_xml = final_request
        self.response_xml = final_response

        # Contrato nuevo.
        self.status_code = final_status
        self.summary = final_summary
        self.request_soap = final_request
        self.response_soap = final_response
        self.created_at = final_created

    def __repr__(self) -> str:
        return (
            "AuditSoapRecord("
            f"connection_id={self.connection_id}, target={self.target_server!r}, "
            f"status={self.status_code}, summary={self.summary!r})"
        )
