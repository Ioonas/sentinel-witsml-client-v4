"""
XML WITSML 1.4.1.1 de objetos y consultas. Dominio puro.

Los constructores de escritura producen XML que valida contra los esquemas
derivados de escritura (generated_write_schemas). Las consultas siguen las
plantillas estándar SQ-001 a SQ-018 del Store API 1.4.1 (§6.6.5).
"""
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple
from xml.sax.saxutils import escape, quoteattr

from features.witsml_transmission.domain.models import (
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
    ObjectType.CHANGELOG: "changeLogs",
}

DEPTH_INDEX = "measured depth"
TIME_INDEX = "date time"


def plural(object_type: ObjectType) -> str:
    return _PLURALS[object_type]


def _wrap(object_type: ObjectType, body: str) -> str:
    tag = plural(object_type)
    return (f'<{tag} xmlns="{WMLS_SCHEMA_NAMESPACE}" version="{WMLS_SCHEMA_VERSION}">'
            f"{body}</{tag}>")


def _attrs(well_uid: str = "", wellbore_uid: str = "", uid: str = "") -> str:
    out = ""
    if well_uid:
        out += f" uidWell={quoteattr(well_uid)}"
    if wellbore_uid:
        out += f" uidWellbore={quoteattr(wellbore_uid)}"
    if uid:
        out += f" uid={quoteattr(uid)}"
    return out


def _el(tag: str, value: object, uom: str = "") -> str:
    if value is None or value == "":
        return ""
    attr = f" uom={quoteattr(uom)}" if uom else ""
    return f"<{tag}{attr}>{escape(str(value))}</{tag}>"


# --------------------------------------------------------------------------
# Escritura: well, wellbore
# --------------------------------------------------------------------------

def well_xml(uid: str, name: str, *, time_zone: str = "", field: str = "",
             country: str = "", operator: str = "") -> str:
    """Pozo. `uid` vacío pide al servidor que genere el UID (lo devuelve en SuppMsgOut)."""
    uid_attr = f" uid={quoteattr(uid)}" if uid else ""
    body = (_el("name", name) + _el("field", field) + _el("country", country)
            + _el("timeZone", time_zone) + _el("operator", operator))
    return _wrap(ObjectType.WELL, f"<well{uid_attr}>{body}</well>")


def wellbore_xml(well_uid: str, uid: str, name: str, *, name_well: str = "") -> str:
    """Wellbore. El esquema de escritura exige nameWell; si no se da, se usa el uid del pozo."""
    body = _el("nameWell", name_well or well_uid) + _el("name", name)
    return _wrap(ObjectType.WELLBORE,
                 f"<wellbore{_attrs(well_uid, '', uid)}>{body}</wellbore>")


def _parent_names(well_uid: str, wellbore_uid: str, name_well: str, name_wellbore: str) -> str:
    return _el("nameWell", name_well or well_uid) + _el("nameWellbore", name_wellbore or wellbore_uid)


# --------------------------------------------------------------------------
# Escritura: log
# --------------------------------------------------------------------------

# LogDataType de WITSML 1.4.1.1 (typ_catalog.xsd).
LOG_DATA_TYPES = ("double", "float", "long", "int", "short", "byte", "string", "string40", "string16",
                  "date time", "unknown")


def curve_uid(mnemonic: str) -> str:
    """UID de logCurveInfo: el mnemónico sin espacios (el tipo uidString no los admite)."""
    return "_".join(mnemonic.split())


@dataclass(frozen=True)
class Curve:
    mnemonic: str
    unit: str = ""
    type_log_data: str = "double"


def log_xml(
    well_uid: str,
    wellbore_uid: str,
    uid: str,
    name: str,
    index_curve: Tuple[str, str],
    curves: Sequence[Tuple[str, str]] | Sequence[Curve],
    rows: Sequence[Sequence[str]],
    *,
    index_type: str = DEPTH_INDEX,
    direction: str = "",
    name_well: str = "",
    name_wellbore: str = "",
    null_value: str = "",
) -> str:
    """
    Log con curva índice declarada. El DataStore exige <indexCurve> al crear
    un log (sin él responde -409).

    index_curve: (mnemónico, unidad) de la curva índice; debe ser la primera de `curves`.
    rows: filas en el mismo orden que `curves`. Puede ir vacío (solo encabezado).
    index_type: DEPTH_INDEX o TIME_INDEX.
    null_value: si se da, se declara en el log y en cada curva (<nullValue>); un valor igual a él, o una
    celda vacía, es nulo para el servidor.
    """
    curve_list = [c if isinstance(c, Curve) else Curve(c[0], c[1]) for c in curves]
    if not curve_list or curve_list[0].mnemonic != index_curve[0]:
        raise ValueError("La curva índice debe ser la primera de curves")
    is_time = index_type == TIME_INDEX
    if is_time:
        curve_list[0] = Curve(curve_list[0].mnemonic, curve_list[0].unit, "date time")
    curve_info = _curve_info(curve_list, null_value)
    range_xml = ""
    if rows:
        start, end = rows[0][0], rows[-1][0]
        if is_time:
            range_xml = _el("startDateTimeIndex", start) + _el("endDateTimeIndex", end)
        else:
            range_xml = _el("startIndex", start, index_curve[1]) + _el("endIndex", end, index_curve[1])
    body = (
        _parent_names(well_uid, wellbore_uid, name_well, name_wellbore)
        + _el("name", name)
        + _el("indexType", index_type)
        + range_xml
        + _el("direction", direction)
        + _el("indexCurve", index_curve[0])
        + _el("nullValue", null_value)
        + curve_info
        + (log_data_xml([c.mnemonic for c in curve_list], [c.unit for c in curve_list], rows)
           if rows else "")
    )
    return _wrap(ObjectType.LOG, f"<log{_attrs(well_uid, wellbore_uid, uid)}>{body}</log>")


def _curve_info(curves: Sequence[Curve], null_value: str = "") -> str:
    # Orden del esquema de logCurveInfo: mnemonic, ..., unit, mnemAlias, nullValue, ..., typeLogData.
    return "".join(
        f"<logCurveInfo uid={quoteattr(curve_uid(c.mnemonic))}>{_el('mnemonic', c.mnemonic)}"
        f"{_el('unit', c.unit)}{_el('nullValue', null_value)}{_el('typeLogData', c.type_log_data)}</logCurveInfo>"
        for c in curves)


def log_add_curves_xml(well_uid: str, wellbore_uid: str, uid: str, curves: Sequence[Curve],
                       null_value: str = "") -> str:
    """UpdateInStore que agrega curvas a un log existente (solo su logCurveInfo)."""
    info = _curve_info(curves, null_value)
    return _wrap(ObjectType.LOG, f"<log{_attrs(well_uid, wellbore_uid, uid)}>{info}</log>")


def log_data_xml(mnemonics: Sequence[str], units: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    data = "".join(f"<data>{escape(','.join(str(v) for v in row))}</data>" for row in rows)
    return (f"<logData>{_el('mnemonicList', ','.join(mnemonics))}"
            f"<unitList>{escape(','.join(units))}</unitList>{data}</logData>")


def log_append_xml(well_uid: str, wellbore_uid: str, uid: str,
                   mnemonics: Sequence[str], units: Sequence[str],
                   rows: Sequence[Sequence[str]]) -> str:
    """UpdateInStore para agregar o reemplazar filas. Las curvas omitidas no cambian."""
    return _wrap(ObjectType.LOG, f"<log{_attrs(well_uid, wellbore_uid, uid)}>"
                                 f"{log_data_xml(mnemonics, units, rows)}</log>")


# --------------------------------------------------------------------------
# Escritura: trajectory
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class TrajectoryStation:
    uid: str
    md: float
    md_uom: str = "m"
    type_traj_station: str = "unknown"
    tvd: Optional[float] = None
    incl: Optional[float] = None
    azi: Optional[float] = None
    angle_uom: str = "dega"
    d_tim_stn: str = ""
    # Posición y curvatura (en la unidad de md_uom); el orden en el XML sigue cs_trajectoryStation.
    disp_ns: Optional[float] = None
    disp_ew: Optional[float] = None
    vert_sect: Optional[float] = None
    dls: Optional[float] = None
    dls_uom: str = ""  # vacío: dega/30m si la longitud es m, dega/100ft si es ft


def _station_xml(s: TrajectoryStation) -> str:
    return (
        f"<trajectoryStation uid={quoteattr(s.uid)}>"
        + _el("dTimStn", s.d_tim_stn)
        + _el("typeTrajStation", s.type_traj_station)
        + _el("md", s.md, s.md_uom)
        + _el("tvd", s.tvd, s.md_uom)
        + _el("incl", s.incl, s.angle_uom)
        + _el("azi", s.azi, s.angle_uom)
        + _el("dispNs", s.disp_ns, s.md_uom)
        + _el("dispEw", s.disp_ew, s.md_uom)
        + _el("vertSect", s.vert_sect, s.md_uom)
        + _el("dls", s.dls, s.dls_uom or ("dega/100ft" if s.md_uom == "ft" else "dega/30m"))
        + "</trajectoryStation>"
    )


def trajectory_xml(well_uid: str, wellbore_uid: str, uid: str, name: str,
                   stations: Sequence[TrajectoryStation] = (), *,
                   name_well: str = "", name_wellbore: str = "", azi_vert_sect: Optional[float] = None) -> str:
    # aziVertSect: dirección de la sección vertical (plan u objetivo); va antes de las estaciones (grp_trajectory).
    body = (_parent_names(well_uid, wellbore_uid, name_well, name_wellbore) + _el("name", name)
            + _el("aziVertSect", azi_vert_sect, "dega")
            + "".join(_station_xml(s) for s in stations))
    return _wrap(ObjectType.TRAJECTORY,
                 f"<trajectory{_attrs(well_uid, wellbore_uid, uid)}>{body}</trajectory>")


def trajectory_stations_update_xml(well_uid: str, wellbore_uid: str, uid: str,
                                   stations: Sequence[TrajectoryStation]) -> str:
    """UpdateInStore: estaciones con uid nuevo se agregan; con uid existente se reemplazan."""
    return _wrap(ObjectType.TRAJECTORY,
                 f"<trajectory{_attrs(well_uid, wellbore_uid, uid)}>"
                 + "".join(_station_xml(s) for s in stations) + "</trajectory>")


# --------------------------------------------------------------------------
# Escritura: mudLog
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class GeologyInterval:
    uid: str
    md_top: float
    md_bottom: float
    md_uom: str = "m"
    type_lithology: str = "interpreted"


def _interval_xml(g: GeologyInterval) -> str:
    return (f"<geologyInterval uid={quoteattr(g.uid)}>"
            + _el("typeLithology", g.type_lithology)
            + _el("mdTop", g.md_top, g.md_uom)
            + _el("mdBottom", g.md_bottom, g.md_uom)
            + "</geologyInterval>")


def mudlog_xml(well_uid: str, wellbore_uid: str, uid: str, name: str,
               intervals: Sequence[GeologyInterval] = (), *,
               name_well: str = "", name_wellbore: str = "") -> str:
    body = (_parent_names(well_uid, wellbore_uid, name_well, name_wellbore) + _el("name", name)
            + "".join(_interval_xml(g) for g in intervals))
    return _wrap(ObjectType.MUDLOG,
                 f"<mudLog{_attrs(well_uid, wellbore_uid, uid)}>{body}</mudLog>")


def mudlog_intervals_update_xml(well_uid: str, wellbore_uid: str, uid: str,
                                intervals: Sequence[GeologyInterval]) -> str:
    return _wrap(ObjectType.MUDLOG,
                 f"<mudLog{_attrs(well_uid, wellbore_uid, uid)}>"
                 + "".join(_interval_xml(g) for g in intervals) + "</mudLog>")


# --------------------------------------------------------------------------
# Consultas (GetFromStore) y selecciones de borrado (DeleteFromStore)
# --------------------------------------------------------------------------

def query_xml(object_type: ObjectType, well_uid: str = "", wellbore_uid: str = "", uid: str = "") -> str:
    """Consulta mínima por UIDs (SQ-001 a SQ-011 según OptionsIn)."""
    tag = object_type.value
    if object_type == ObjectType.CHANGELOG:
        attrs = _attrs(well_uid, wellbore_uid)
        attrs += f" uidObject={quoteattr(uid)}" if uid else ""
        return _wrap(object_type, f"<{tag}{attrs}/>")
    return _wrap(object_type, f"<{tag}{_attrs(well_uid, wellbore_uid, uid)}/>")


def log_query_xml(well_uid: str, wellbore_uid: str, uid: str, *,
                  start: object = None, end: object = None, uom: str = "",
                  time_index: bool = False, mnemonics: Sequence[str] = ()) -> str:
    """
    SQ-014/SQ-015: rango por índice (profundidad o tiempo) y subconjunto de curvas.
    `mnemonics` debe incluir la curva índice primero.
    """
    if time_index:
        rng = _el("startDateTimeIndex", start) + _el("endDateTimeIndex", end)
    else:
        rng = _el("startIndex", start, uom) + _el("endIndex", end, uom)
    data = f"<logData>{_el('mnemonicList', ','.join(mnemonics))}</logData>" if mnemonics else ""
    return _wrap(ObjectType.LOG, f"<log{_attrs(well_uid, wellbore_uid, uid)}>{rng}{data}</log>")


def trajectory_query_xml(well_uid: str, wellbore_uid: str, uid: str, *,
                         md_min: object = None, md_max: object = None, uom: str = "m") -> str:
    """SQ-012/SQ-013: estaciones por rango mdMn–mdMx."""
    rng = _el("mdMn", md_min, uom) + _el("mdMx", md_max, uom)
    return _wrap(ObjectType.TRAJECTORY,
                 f"<trajectory{_attrs(well_uid, wellbore_uid, uid)}>{rng}</trajectory>")


def mudlog_query_xml(well_uid: str, wellbore_uid: str, uid: str, *,
                     start_md: object = None, end_md: object = None, uom: str = "m") -> str:
    rng = _el("startMd", start_md, uom) + _el("endMd", end_md, uom)
    return _wrap(ObjectType.MUDLOG,
                 f"<mudLog{_attrs(well_uid, wellbore_uid, uid)}>{rng}</mudLog>")


def changelog_since_xml(since_iso: str, *, change_type: str = "", object_type: str = "") -> str:
    """
    SQ-016 (latest-change-only): cambios desde una fecha.
    SQ-017 (all + change_type='add'): objetos agregados desde una fecha.
    SQ-018 (all + object_type='log'|'mudLog'): cambios en logs o mudLogs.
    """
    if change_type:
        body = (f"<changeHistory>{_el('dTimChange', since_iso)}"
                f"{_el('changeType', change_type)}</changeHistory>")
    else:
        body = f"<commonData>{_el('dTimLastChange', since_iso)}</commonData>"
    return _wrap(ObjectType.CHANGELOG, f"<changeLog>{_el('objectType', object_type)}{body}</changeLog>")


def log_rows_delete_xml(well_uid: str, wellbore_uid: str, uid: str, *,
                        start: object = None, end: object = None, uom: str = "",
                        time_index: bool = False) -> str:
    """DeleteFromStore de filas por rango (§6.5.4.1). Sin rango borra todos los datos."""
    return log_query_xml(well_uid, wellbore_uid, uid, start=start, end=end, uom=uom,
                         time_index=time_index)


def log_curve_delete_xml(well_uid: str, wellbore_uid: str, uid: str, curve_uid: str) -> str:
    """DeleteFromStore de una curva completa (identificador de columna en el encabezado)."""
    return _wrap(ObjectType.LOG, f"<log{_attrs(well_uid, wellbore_uid, uid)}>"
                                 f"<logCurveInfo uid={quoteattr(curve_uid)}/></log>")


def trajectory_station_delete_xml(well_uid: str, wellbore_uid: str, uid: str, station_uid: str) -> str:
    return _wrap(ObjectType.TRAJECTORY, f"<trajectory{_attrs(well_uid, wellbore_uid, uid)}>"
                                        f"<trajectoryStation uid={quoteattr(station_uid)}/></trajectory>")


def mudlog_interval_delete_xml(well_uid: str, wellbore_uid: str, uid: str, interval_uid: str) -> str:
    return _wrap(ObjectType.MUDLOG, f"<mudLog{_attrs(well_uid, wellbore_uid, uid)}>"
                                    f"<geologyInterval uid={quoteattr(interval_uid)}/></mudLog>")


def rename_xml(object_type: ObjectType, well_uid: str, wellbore_uid: str, uid: str, name: str) -> str:
    """UpdateInStore que solo cambia el nombre de un objeto."""
    tag = object_type.value
    return _wrap(object_type, f"<{tag}{_attrs(well_uid, wellbore_uid, uid)}>{_el('name', name)}</{tag}>")
