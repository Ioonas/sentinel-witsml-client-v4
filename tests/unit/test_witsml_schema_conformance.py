"""Conformidad con los esquemas oficiales WITSML 1.4.1.1 (XSD de Energistics).

Cada XML que genera el cliente se valida contra su XSD. Las pruebas se omiten si no
existe la carpeta de esquemas: defina WITSML_XSD_DIR apuntando a la carpeta que contiene
obj_well.xsd, obj_wellbore.xsd, obj_log.xsd (y, junto a ella, las carpetas hermanas
abstract_v1.0 y aggregate_1.0, porque los XSD las importan por ruta relativa).
"""
import os
import re
from pathlib import Path

import pytest
from lxml import etree

from features.channel_mapping.domain.mapping import iso_utc
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import object_ids, well_time_zone
from shared.timefmt import parse_offset_minutes

XSD_DIR = os.environ.get("WITSML_XSD_DIR", "")
pytestmark = pytest.mark.skipif(
    not XSD_DIR or not (Path(XSD_DIR) / "obj_well.xsd").exists(),
    reason="definir WITSML_XSD_DIR con los XSD de WITSML 1.4.1.1")

_cache: dict = {}


def _schema(name: str) -> etree.XMLSchema:
    if name not in _cache:
        _cache[name] = etree.XMLSchema(etree.parse(str(Path(XSD_DIR) / name)))
    return _cache[name]


def _valid(xsd: str, xml: str):
    schema = _schema(xsd)
    ok = schema.validate(etree.fromstring(xml.encode("utf-8")))
    return ok, [str(e.message) for e in schema.error_log]


def _assert_valid(xsd: str, xml: str):
    ok, errors = _valid(xsd, xml)
    assert ok, errors


# ---- pozo y wellbore ---------------------------------------------------------

@pytest.mark.parametrize("zone", ["-06:00", "+05:30", "+00:00", "Z", "+23:59", "-23:59"])
def test_well_with_a_valid_time_zone_conforms(zone):
    _assert_valid("obj_well.xsd", o.well_xml("W1", "Pozo Alfa", time_zone=zone))


def test_well_name_with_markup_characters_conforms_and_round_trips():
    name = 'Pozo & "Norte" <prueba>'
    xml = o.well_xml("W1", name, time_zone="-06:00")
    _assert_valid("obj_well.xsd", xml)
    assert object_ids(xml, "well")[0].name == name


def test_wellbore_conforms():
    _assert_valid("obj_wellbore.xsd", o.wellbore_xml("W1", "B1", "Bitácora principal"))


def test_well_time_zone_round_trips_through_the_schema_valid_xml():
    assert well_time_zone(o.well_xml("W1", "Pozo", time_zone="-06:00")) == "-06:00"


# ---- consistencia de la zona horaria con el esquema --------------------------

@pytest.mark.parametrize("zone", [
    "Z", "+00:00", "-06:00", "+14:00", "+15:00", "-12:00", "+23:59", "-23:59",
    "+24:00", "-06:60", "06:00", "GMT", "-06", "+5:30", "+05:3",
])
def test_time_zone_parser_agrees_with_the_schema(zone):
    """Si el esquema acepta el valor, el parser debe leerlo; si lo rechaza, el parser lo descarta."""
    schema_ok, _ = _valid("obj_well.xsd", o.well_xml("W1", "Pozo", time_zone=zone))
    assert (parse_offset_minutes(zone) is not None) == schema_ok


# ---- consultas ----------------------------------------------------------------

@pytest.mark.parametrize("object_type,kwargs", [
    (ObjectType.WELL, {}),
    (ObjectType.WELLBORE, {"well_uid": "W1"}),
    (ObjectType.LOG, {"well_uid": "W1", "wellbore_uid": "B1"}),
])
def test_queries_are_templates_with_the_right_root_element(object_type, kwargs):
    """Una consulta es una plantilla: no lleva los elementos obligatorios de un objeto completo,
    así que no se valida contra el XSD de objeto. Se comprueba su raíz, namespace y versión."""
    root = etree.fromstring(o.query_xml(object_type, **kwargs).encode("utf-8"))
    assert etree.QName(root).localname == object_type.value + "s"  # wells, wellbores, logs
    assert etree.QName(root).namespace == "http://www.witsml.org/schemas/1series"
    assert root.get("version") == "1.4.1.1"


# ---- logs -------------------------------------------------------------------

def test_log_with_a_depth_index_conforms():
    xml = o.log_xml("W1", "B1", "L1", "Registro", ("DEPT", "m"), [("DEPT", "m"), ("ROPA", "m/h")],
                    [["100.5", "12.0"], ["101.0", "11.8"]])
    _assert_valid("obj_log.xsd", xml)


def test_log_with_a_time_index_conforms():
    xml = o.log_xml("W1", "B1", "L1", "Registro", ("TIME", ""), [("TIME", ""), ("ROPA", "m/h")],
                    [["2026-12-30T18:00:00.000Z", "12.0"]], index_type=o.TIME_INDEX)
    _assert_valid("obj_log.xsd", xml)


_XSD_DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


def _log_data_fragment_valid(log_data_xml: str):
    """Valida un fragmento <logData> contra el tipo cs_logData de WITSML 1.4.1.1."""
    wrapper = (
        '<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
        'xmlns:witsml="http://www.witsml.org/schemas/1series" '
        'targetNamespace="http://www.witsml.org/schemas/1series" elementFormDefault="qualified">'
        f'<xsd:include schemaLocation="{Path(XSD_DIR, "cs_logData.xsd").as_posix()}"/>'
        '<xsd:element name="logData" type="witsml:cs_logData"/></xsd:schema>')
    if "logdata" not in _cache:
        _cache["logdata"] = etree.XMLSchema(etree.fromstring(wrapper.encode("utf-8")))
    schema = _cache["logdata"]
    # Dentro de un documento WITSML el fragmento hereda el namespace de <log>; aquí se le da.
    namespaced = log_data_xml.replace("<logData>", '<logData xmlns="http://www.witsml.org/schemas/1series">', 1)
    ok = schema.validate(etree.fromstring(namespaced.encode("utf-8")))
    assert ok, [str(e.message) for e in schema.error_log]


def test_time_index_produced_by_the_zone_conversion_conforms():
    """La hora WITS (hora local del pozo) convertida a UTC debe ser un dateTime válido en el log."""
    from datetime import datetime, timedelta, timezone
    local = datetime(2026, 12, 30, 12, 0, 0)               # 12:00 hora del pozo
    utc = local - timedelta(minutes=-360)                  # pozo en -06:00 → 18:00 UTC
    index = iso_utc(utc.replace(tzinfo=timezone.utc))
    assert index == "2026-12-30T18:00:00.000Z"
    assert _XSD_DATE_TIME.match(index), index  # lexical xsd:dateTime
    _log_data_fragment_valid(o.log_data_xml(["TIME", "ROPA"], ["", "m/h"], [[index, "12.0"]]))


def test_log_append_rows_conform_as_log_data():
    """UpdateInStore es parcial: se valida el fragmento logData, no el objeto log completo."""
    _log_data_fragment_valid(o.log_data_xml(["DEPT", "ROPA"], ["m", "m/h"], [["100.5", "12.0"]]))
