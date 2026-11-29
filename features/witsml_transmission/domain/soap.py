"""Construcción de sobres SOAP y XML WITSML 1.4.1.1. Dominio puro."""
from typing import Dict, Iterable, Sequence, Tuple
from xml.sax.saxutils import escape

from features.witsml_transmission.domain.models import (
    WMLS_MESSAGE_NAMESPACE,
    WMLS_SCHEMA_NAMESPACE,
    WMLS_SCHEMA_VERSION,
    ObjectType,
)

_PLURALS = {
    ObjectType.WELL: "wells",
    ObjectType.WELLBORE: "wellbores",
    ObjectType.LOG: "logs",
    ObjectType.MUDLOG: "mudLogs",
    ObjectType.TRAJECTORY: "trajectorys",
}


def soap_action(method: str) -> str:
    return f'"http://www.witsml.org/action/120/Store.{method}"'


def envelope(method: str, params: Dict[str, str]) -> str:
    inner = "".join(f"<{k}>{escape(v)}</{k}>" for k, v in params.items())
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:wmls="{WMLS_MESSAGE_NAMESPACE}"><soapenv:Header/><soapenv:Body>'
        f"<wmls:{method}>{inner}</wmls:{method}>"
        "</soapenv:Body></soapenv:Envelope>"
    )


def _root(object_type: ObjectType) -> str:
    return (f'<{_PLURALS[object_type]} xmlns="{WMLS_SCHEMA_NAMESPACE}" '
            f'version="{WMLS_SCHEMA_VERSION}">')


def query_xml(object_type: ObjectType, well_uid: str = "", wellbore_uid: str = "", uid: str = "") -> str:
    """Consulta por ejemplo (Query-by-Example) para GetFromStore o DeleteFromStore."""
    tag = object_type.value
    attrs = ""
    if well_uid:
        attrs += f' uidWell="{escape(well_uid)}"'
    if wellbore_uid:
        attrs += f' uidWellbore="{escape(wellbore_uid)}"'
    if uid:
        attrs += f' uid="{escape(uid)}"'
    return f"{_root(object_type)}<{tag}{attrs}/></{_PLURALS[object_type]}>"


def well_xml(uid: str, name: str) -> str:
    return f'{_root(ObjectType.WELL)}<well uid="{escape(uid)}"><name>{escape(name)}</name></well></wells>'


def wellbore_xml(well_uid: str, uid: str, name: str) -> str:
    return (f'{_root(ObjectType.WELLBORE)}<wellbore uidWell="{escape(well_uid)}" uid="{escape(uid)}">'
            f"<name>{escape(name)}</name></wellbore></wellbores>")


def log_xml(
    well_uid: str,
    wellbore_uid: str,
    uid: str,
    name: str,
    index_curve: Tuple[str, str],
    curves: Sequence[Tuple[str, str]],
    rows: Sequence[Sequence[str]],
) -> str:
    """
    Log con curva índice declarada. El DataStore exige <indexCurve> al crear
    un log (sin él responde -409).

    index_curve: (mnemónico, unidad) de la curva índice; debe ser la primera de `curves`.
    curves: lista de (mnemónico, unidad) incluyendo el índice.
    rows: filas de valores en el mismo orden que `curves`.
    """
    if not curves or curves[0][0] != index_curve[0]:
        raise ValueError("La curva índice debe ser la primera de curves")
    curve_info = "".join(
        f'<logCurveInfo uid="{escape(m)}"><mnemonic>{escape(m)}</mnemonic>'
        f"<unit>{escape(u)}</unit><typeLogData>double</typeLogData></logCurveInfo>"
        for m, u in curves
    )
    mnemonics = ",".join(escape(m) for m, _ in curves)
    units = ",".join(escape(u) for _, u in curves)
    data = "".join(f"<data>{','.join(escape(v) for v in row)}</data>" for row in rows)
    start, end = rows[0][0], rows[-1][0]
    return (
        f'{_root(ObjectType.LOG)}<log uidWell="{escape(well_uid)}" '
        f'uidWellbore="{escape(wellbore_uid)}" uid="{escape(uid)}">'
        f"<name>{escape(name)}</name><indexType>measured depth</indexType>"
        f"<indexCurve>{escape(index_curve[0])}</indexCurve>"
        f'<startIndex uom="{escape(index_curve[1])}">{escape(start)}</startIndex>'
        f'<endIndex uom="{escape(index_curve[1])}">{escape(end)}</endIndex>'
        f"{curve_info}<logData><mnemonicList>{mnemonics}</mnemonicList>"
        f"<unitList>{units}</unitList>{data}</logData></log></logs>"
    )
