"""
features/witsml_transmission/domain/soap_builder.py
Generador estandarizado de peticiones SOAP WITSML conforme a Energistics API
v1.4.1 / v1.3.1.1. Dominio puro: sin red ni GUI.

Incluye escape de todos los valores que se interpolan en XML, deduplicación de
filas por índice maestro y reordenamiento para que el índice siempre sea la
columna cero.
"""
import datetime
import math
from typing import Dict, Any, List, Optional
from xml.sax.saxutils import escape as _xml_escape

from features.witsml_transmission.domain.models import (
    ServerTargetConfig,
    LogDataBatch,
    LogCurveDefinition,
    TrajectoryDataBatch,
)

# Constantes normativas Energistics WSDL 1.2
WITSML_BODY_NS = "http://www.witsml.org/message/120"
WITSML_ACTION_PREFIX = "http://www.witsml.org/action/120/Store."
WITSML_141_NS = "http://www.witsml.org/schemas/1series"
WITSML_131_NS = "http://www.witsml.org/schemas/131"

MEXICO_TZ = datetime.timezone(datetime.timedelta(hours=-6), name="CST")


def _escape_text(value: Any) -> str:
    """Escapa texto para nodos XML (&, <, >)."""
    return _xml_escape(str(value))


def _escape_attr(value: Any) -> str:
    """Escapa texto para valores de atributo XML, incluyendo comillas."""
    return _xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def get_current_mexico_datetime() -> datetime.datetime:
    """Retorna la fecha y hora actual en zona horaria UTC -06:00."""
    return datetime.datetime.now(MEXICO_TZ)


def format_witsml_datetime(dt: Optional[datetime.datetime] = None) -> str:
    """
    Formatea una fecha y hora en ISO 8601 con offset estricto UTC -06:00.
    Ejemplo: 2026-10-23T00:08:00.000-06:00
    """
    if dt is None:
        dt = get_current_mexico_datetime()
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=MEXICO_TZ)
    else:
        dt = dt.astimezone(MEXICO_TZ)

    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "-06:00"


def sanitize_wits_value(val: Any) -> str:
    """
    Normaliza nulos, vacíos, NaN e infinitos al nulo WITS (-999.25).
    Un cero numérico se publica como "0" y los valores no numéricos se
    conservan para que el llamador pueda decidir si los rechaza.
    """
    if val is None:
        return "-999.25"
    text = str(val).strip()
    if not text or text.lower() in ("nan", "none", "null", "+inf", "-inf", "inf"):
        return "-999.25"
    try:
        number = float(text)
    except (ValueError, TypeError):
        return text
    if not math.isfinite(number):
        return "-999.25"
    if number == 0.0:
        return "0"
    return text


def get_schema_details(server_type: str) -> tuple[str, str]:
    """Retorna espacio de nombres y versión según el tipo de servidor."""
    st = str(server_type).upper()
    if st == "RN" or "1.4" in st:
        return WITSML_141_NS, "1.4.1.1"
    return WITSML_131_NS, "1.3.1.1"


def wrap_soap_envelope(method_name: str, parameters: Dict[str, Any]) -> str:
    """Construye un sobre SOAP 1.1 conforme al WSDL estándar de Energistics."""
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:wmls="{WITSML_BODY_NS}">',
        '  <soapenv:Header/>',
        '  <soapenv:Body>',
    ]

    if not parameters:
        lines.append(f'    <wmls:{method_name}/>')
    else:
        lines.append(f'    <wmls:{method_name}>')
        for param_name, param_val in parameters.items():
            if param_val is None or param_val == "":
                lines.append(f'      <{param_name}/>')
            else:
                lines.append(
                    f'      <{param_name}>{_escape_text(param_val)}</{param_name}>'
                )
        lines.append(f'    </wmls:{method_name}>')

    lines.extend([
        '  </soapenv:Body>',
        '</soapenv:Envelope>',
    ])
    return "\n".join(lines)


def build_soap_envelope(method_name: str, body_xml_content: Any) -> str:
    """
    Compatibilidad con el envoltorio de cuerpo XML crudo.

    Si ``body_xml_content`` es un diccionario se interpreta como parámetros y
    se delega en wrap_soap_envelope; si es texto se inserta como cuerpo XML
    ya construido.
    """
    if isinstance(body_xml_content, dict):
        return wrap_soap_envelope(method_name, body_xml_content)

    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:wmls="{WITSML_BODY_NS}">\n'
        '  <soapenv:Header/>\n'
        '  <soapenv:Body>\n'
        f'    <wmls:{method_name}>\n'
        f'{body_xml_content}\n'
        f'    </wmls:{method_name}>\n'
        '  </soapenv:Body>\n'
        '</soapenv:Envelope>'
    )


def build_get_version_soap() -> str:
    """Construye la petición para WMLS_GetVersion sin parámetros."""
    return wrap_soap_envelope("WMLS_GetVersion", {})


def build_get_cap_soap(
    server_type: str = "RN",
    options_in: str = "",
    data_version: Optional[str] = None,
) -> str:
    """
    Construye la petición para WMLS_GetCap.
    Requiere dataVersion en OptionsIn para evitar el error -424.
    """
    if not data_version:
        _, data_version = get_schema_details(server_type)

    opts = f"dataVersion={data_version}"
    if options_in:
        extra_opts = [
            opt.strip()
            for opt in options_in.split(";")
            if opt.strip() and not opt.strip().lower().startswith("dataversion=")
        ]
        if extra_opts:
            opts = f"{opts};{';'.join(extra_opts)}"

    return wrap_soap_envelope("WMLS_GetCap", {
        "OptionsIn": opts,
        "CapabilitiesIn": "",
    })


def build_get_from_store_soap(
    wml_type: str, query_xml: str, options_in: str = ""
) -> str:
    """Construye la petición WMLS_GetFromStore estándar."""
    return wrap_soap_envelope("WMLS_GetFromStore", {
        "WMLtypeIn": wml_type,
        "QueryIn": query_xml,
        "OptionsIn": options_in,
        "CapabilitiesIn": "",
    })


def build_get_wells_query(server_type: str = "RN") -> str:
    """Plantilla Query-by-Example para listar pozos sin filtros restrictivos."""
    ns, ver = get_schema_details(server_type)
    return (
        f'<wells xmlns="{ns}" version="{ver}">\n'
        '  <well>\n'
        '    <name/>\n'
        '  </well>\n'
        '</wells>'
    )


def build_get_wellbores_query(server_type: str = "RN", uid_well: str = "") -> str:
    """Plantilla Query-by-Example para listar ramas (wellbores) de un pozo."""
    ns, ver = get_schema_details(server_type)
    well_attr = f' uidWell="{_escape_attr(uid_well)}"' if uid_well else ""
    return (
        f'<wellbores xmlns="{ns}" version="{ver}">\n'
        f'  <wellbore{well_attr}>\n'
        '    <name/>\n'
        '  </wellbore>\n'
        '</wellbores>'
    )


def build_get_wells_soap(
    target_config: ServerTargetConfig, return_all_fields: bool = False
) -> str:
    """Construye el sobre SOAP completo para consultar pozos en un servidor."""
    query = build_get_wells_query(target_config.server_type)
    opts = "returnElements=all" if return_all_fields else "returnElements=id-only"
    return build_get_from_store_soap("well", query, options_in=opts)


def build_get_wellbores_soap(
    target_config: ServerTargetConfig, uid_well: str = ""
) -> str:
    """Construye el sobre SOAP completo para consultar ramas en un servidor."""
    query = build_get_wellbores_query(target_config.server_type, uid_well)
    return build_get_from_store_soap(
        "wellbore", query, options_in="returnElements=id-only"
    )


def build_get_trajectories_soap(
    uid_well: str, uid_wellbore: str, schema_version: str = "1.4.1.1"
) -> str:
    """Consulta las trayectorias asociadas a un pozo y una rama."""
    is_v131 = str(schema_version) == "1.3.1.1"
    ns = WITSML_131_NS if is_v131 else WITSML_141_NS
    ver = "1.3.1.1" if is_v131 else "1.4.1.1"
    query = (
        f'<trajectorys xmlns="{ns}" version="{ver}">\n'
        f'  <trajectory uidWell="{_escape_attr(uid_well)}" '
        f'uidWellbore="{_escape_attr(uid_wellbore)}">\n'
        '    <name/>\n'
        '    <mdMn/>\n'
        '    <mdMx/>\n'
        '  </trajectory>\n'
        '</trajectorys>'
    )
    return build_get_from_store_soap(
        "trajectory", query, options_in="returnElements=id-only"
    )


def build_get_trajectory_query(
    uid_well: str,
    uid_wellbore: str,
    uid_trajectory: str,
    schema_version: str = "1.4.1.1",
) -> str:
    """Plantilla Query-by-Example para recuperar una trayectoria completa."""
    is_v131 = str(schema_version) == "1.3.1.1"
    ns = WITSML_131_NS if is_v131 else WITSML_141_NS
    ver = "1.3.1.1" if is_v131 else "1.4.1.1"
    uid_attr = (
        f' uid="{_escape_attr(uid_trajectory)}"'
        if str(uid_trajectory or "").strip()
        else ""
    )
    return (
        f'<trajectorys xmlns="{ns}" version="{ver}">\n'
        f'  <trajectory uidWell="{_escape_attr(uid_well)}" '
        f'uidWellbore="{_escape_attr(uid_wellbore)}"{uid_attr}>\n'
        '  </trajectory>\n'
        '</trajectorys>'
    )


def build_get_trajectory_soap(
    uid_well: str,
    uid_wellbore: str,
    uid_trajectory: str,
    schema_version: str = "1.4.1.1",
) -> str:
    """Construye el sobre SOAP para consultar una trayectoria completa."""
    query = build_get_trajectory_query(
        uid_well, uid_wellbore, uid_trajectory, schema_version
    )
    return build_get_from_store_soap(
        "trajectory", query, options_in="returnElements=all"
    )


def build_update_in_store_soap(
    wml_type: str, xml_in: str, options_in: str = ""
) -> str:
    """Construye la petición SOAP para WMLS_UpdateInStore."""
    return wrap_soap_envelope("WMLS_UpdateInStore", {
        "WMLtypeIn": wml_type,
        "XMLin": xml_in,
        "OptionsIn": options_in,
        "CapabilitiesIn": "",
    })


def build_add_to_store_soap(
    wml_type: str, xml_in: str, options_in: str = ""
) -> str:
    """Construye la petición SOAP para WMLS_AddToStore."""
    return wrap_soap_envelope("WMLS_AddToStore", {
        "WMLtypeIn": wml_type,
        "XMLin": xml_in,
        "OptionsIn": options_in,
        "CapabilitiesIn": "",
    })


def build_delete_from_store_soap(
    wml_type: str, query_xml: str, options_in: str = ""
) -> str:
    """Construye la petición SOAP para WMLS_DeleteFromStore."""
    return wrap_soap_envelope("WMLS_DeleteFromStore", {
        "WMLtypeIn": wml_type,
        "QueryIn": query_xml,
        "OptionsIn": options_in,
        "CapabilitiesIn": "",
    })


def _ordered_index_and_rows(
    batch: LogDataBatch,
) -> tuple[List[LogCurveDefinition], List[List[Any]]]:
    """
    Fuerza el índice maestro a la columna cero, ordena por índice y elimina
    filas duplicadas conservando la primera aparición.
    """
    definitions = list(batch.curve_definitions or [])
    if not definitions:
        return definitions, []

    index_pos = next(
        (pos for pos, curve in enumerate(definitions) if getattr(curve, "is_index", False)),
        0,
    )
    index_curve = definitions[index_pos]
    ordered_definitions = [index_curve] + [
        curve for pos, curve in enumerate(definitions) if pos != index_pos
    ]
    other_positions = [pos for pos in range(len(definitions)) if pos != index_pos]

    rows: List[List[Any]] = []
    seen_indexes = set()
    for raw_row in batch.rows or []:
        values = list(raw_row)
        index_value = values[index_pos] if index_pos < len(values) else batch.start_index_str
        dedupe_key = str(index_value).strip()
        if dedupe_key in seen_indexes:
            continue
        seen_indexes.add(dedupe_key)
        rows.append(
            [index_value]
            + [values[pos] if pos < len(values) else "" for pos in other_positions]
        )

    def sort_key(row: List[Any]):
        raw_index = row[0] if row else ""
        try:
            return (0, float(raw_index))
        except (TypeError, ValueError):
            return (1, str(raw_index))

    rows.sort(key=sort_key)
    return ordered_definitions, rows


def build_update_log_xml(
    target: ServerTargetConfig,
    batch: LogDataBatch,
    timestamp_utc: Optional[str] = None,
) -> str:
    """Construye el fragmento XML de actualización de log para WMLS_UpdateInStore."""
    ns, ver = get_schema_details(target.server_type)
    ts_str = timestamp_utc or format_witsml_datetime()

    definitions, rows = _ordered_index_and_rows(batch)
    if not definitions:
        raise ValueError("El lote no contiene definiciones de curvas")

    index_curve = definitions[0]
    mnemonic_list = ",".join(_escape_text(curve.mnemonic) for curve in definitions)
    unit_list = ",".join(
        _escape_text(curve.uom if curve.uom else "unitless")
        for curve in definitions
    )
    data_lines = "\n".join(
        "        <data>"
        + ",".join(_escape_text(sanitize_wits_value(value)) for value in row)
        + "</data>"
        for row in rows
    )

    first_index = str(rows[0][0]) if rows else batch.start_index_str
    last_index = str(rows[-1][0]) if rows else batch.end_index_str

    if batch.is_time_index:
        index_curve_name = index_curve.mnemonic or "TIME"
        index_type = "date time"
        index_range = (
            f'      <startDateTimeIndex>{_escape_text(first_index)}</startDateTimeIndex>\n'
            f'      <endDateTimeIndex>{_escape_text(last_index)}</endDateTimeIndex>'
        )
    else:
        index_curve_name = index_curve.mnemonic or "DEPTH"
        index_type = "measured depth"
        index_uom = index_curve.uom or "m"
        index_range = (
            f'      <startIndex uom="{_escape_attr(index_uom)}">'
            f'{_escape_text(first_index)}</startIndex>\n'
            f'      <endIndex uom="{_escape_attr(index_uom)}">'
            f'{_escape_text(last_index)}</endIndex>'
        )

    log_curve_info_blocks = []
    for curve in definitions:
        type_log_data = (
            "date time"
            if curve.is_index and batch.is_time_index
            else (curve.type_log_data or "double")
        )
        log_curve_info_blocks.append(
            f'      <logCurveInfo uid="{_escape_attr(curve.mnemonic)}">\n'
            f'        <mnemonic>{_escape_text(curve.mnemonic)}</mnemonic>\n'
            f'        <unit>{_escape_text(curve.uom if curve.uom else "unitless")}</unit>\n'
            f'        <typeLogData>{_escape_text(type_log_data)}</typeLogData>\n'
            '      </logCurveInfo>'
        )
    log_curve_info_xml = "\n".join(log_curve_info_blocks)

    return (
        f'<logs xmlns="{ns}" version="{ver}">\n'
        f'  <log uidWell="{_escape_attr(target.uid_well)}" '
        f'uidWellbore="{_escape_attr(target.uid_wellbore)}" '
        f'uid="{_escape_attr(target.uid_log)}">\n'
        f'    <nameWell>{_escape_text(target.name_well or target.uid_well or "Well")}</nameWell>\n'
        f'    <nameWellbore>{_escape_text(target.name_wellbore or target.uid_wellbore or "Wellbore")}</nameWellbore>\n'
        f'    <name>{_escape_text(target.name_log or target.uid_log or "Log")}</name>\n'
        '    <serviceCompany>SENTINEL</serviceCompany>\n'
        f'    <indexType>{index_type}</indexType>\n'
        f'    <indexCurve>{_escape_text(index_curve_name)}</indexCurve>\n'
        '    <objectGrowing>true</objectGrowing>\n'
        f'{index_range}\n'
        f'{log_curve_info_xml}\n'
        '    <logData>\n'
        f'      <mnemonicList>{mnemonic_list}</mnemonicList>\n'
        f'      <unitList>{unit_list}</unitList>\n'
        f'{data_lines}\n'
        '    </logData>\n'
        '    <commonData>\n'
        f'      <dTimLastChange>{_escape_text(ts_str)}</dTimLastChange>\n'
        '    </commonData>\n'
        '  </log>\n'
        '</logs>'
    )


def build_update_trajectory_soap(
    batch: TrajectoryDataBatch,
    schema_version: Optional[str] = None,
) -> str:
    """Construye el XMLin de trayectoria y lo envuelve en WMLS_UpdateInStore."""
    if not batch.stations:
        raise ValueError("La trayectoria no contiene estaciones")
    version = str(schema_version or batch.schema_version or "1.4.1.1")
    is_v131 = version == "1.3.1.1"
    ns = WITSML_131_NS if is_v131 else WITSML_141_NS
    ver = "1.3.1.1" if is_v131 else "1.4.1.1"
    xsi_attr = (
        'xsi:schemaLocation="http://www.witsml.org/schemas/131 '
        'http://www.witsml.org/schemas/1311/obj_trajectory.xsd" '
        if is_v131
        else ""
    )

    stations_xml = []
    for station in batch.stations:
        d_tim_line = (
            f'         <dTimStn>{_escape_text(station.d_tim_stn)}</dTimStn>\n'
            if station.d_tim_stn
            else ""
        )
        stations_xml.append(
            f'      <trajectoryStation uid="{_escape_attr(station.uid)}">\n'
            f'         <typeTrajStation>{_escape_text(station.type_traj_station or "unknown")}</typeTrajStation>\n'
            f'{d_tim_line}'
            f'         <md uom="{_escape_attr(station.md_uom)}">{station.md:g}</md>\n'
            f'         <tvd uom="{_escape_attr(station.md_uom)}">{station.tvd:g}</tvd>\n'
            f'         <incl uom="{_escape_attr(station.angle_uom)}">{station.incl:g}</incl>\n'
            f'         <azi uom="{_escape_attr(station.angle_uom)}">{station.azi:g}</azi>\n'
            f'         <dispNs uom="{_escape_attr(station.md_uom)}">{station.disp_ns:g}</dispNs>\n'
            f'         <dispEw uom="{_escape_attr(station.md_uom)}">{station.disp_ew:g}</dispEw>\n'
            f'         <vertSect uom="{_escape_attr(station.md_uom)}">{station.vert_sect:g}</vertSect>\n'
            f'         <dls uom="{_escape_attr(station.dls_uom)}">{station.dls:g}</dls>\n'
            '      </trajectoryStation>'
        )

    stations_joined = "\n".join(stations_xml)
    xml_in = (
        f'<trajectorys xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        f'{xsi_attr}version="{ver}" xmlns="{ns}">\n'
        f'   <trajectory uidWell="{_escape_attr(batch.uid_well)}" '
        f'uidWellbore="{_escape_attr(batch.uid_wellbore)}" '
        f'uid="{_escape_attr(batch.uid_trajectory)}">\n'
        f'      <nameWell>{_escape_text(batch.name_well)}</nameWell>\n'
        f'      <nameWellbore>{_escape_text(batch.name_wellbore)}</nameWellbore>\n'
        f'      <name>{_escape_text(batch.name_trajectory)}</name>\n'
        f'      <mdMn uom="{_escape_attr(batch.md_uom)}">{batch.md_mn:g}</mdMn>\n'
        f'      <mdMx uom="{_escape_attr(batch.md_uom)}">{batch.md_mx:g}</mdMx>\n'
        f'{stations_joined}\n'
        '   </trajectory>\n'
        '</trajectorys>'
    )
    return build_update_in_store_soap("trajectory", xml_in)
