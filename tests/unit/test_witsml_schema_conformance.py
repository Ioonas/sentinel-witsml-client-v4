"""Conformidad con los esquemas oficiales WITSML 1.4.1.1 (XSD de Energistics), por operación.

- Crear (AddToStore) se valida contra generated_write_schemas.
- Actualizar (UpdateInStore) es parcial y se valida contra generated_update_schemas.
- Consultar (GetFromStore) usa plantillas: se comprueba su raíz, namespace y versión.

WITSML_SCHEMA_DIR debe apuntar a la carpeta witsml_v1.4.1.1_data del paquete de Energistics
(la que contiene xsd_schemas, generated_write_schemas y generated_update_schemas). Las carpetas
hermanas abstract_v1.0 y aggregate_1.0 deben estar junto a ella: los XSD las importan por ruta
relativa. Sin la variable, las pruebas se omiten.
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

SCHEMA_DIR = Path(os.environ.get("WITSML_SCHEMA_DIR", ""))
WRITE = SCHEMA_DIR / "generated_write_schemas"
UPDATE = SCHEMA_DIR / "generated_update_schemas"
pytestmark = pytest.mark.skipif(
    not (WRITE / "obj_well.xsd").exists(),
    reason="definir WITSML_SCHEMA_DIR con la carpeta witsml_v1.4.1.1_data de Energistics")

_cache: dict = {}
_XSD_DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


def _schema(folder: Path, name: str) -> etree.XMLSchema:
    key = (str(folder), name)
    if key not in _cache:
        _cache[key] = etree.XMLSchema(etree.parse(str(folder / name)))
    return _cache[key]


def _validate(folder: Path, name: str, xml: str):
    schema = _schema(folder, name)
    ok = schema.validate(etree.fromstring(xml.encode("utf-8")))
    return ok, [str(e.message) for e in schema.error_log]


def _assert_create_valid(name: str, xml: str):
    ok, errors = _validate(WRITE, name, xml)
    assert ok, errors


def _assert_update_valid(name: str, xml: str):
    ok, errors = _validate(UPDATE, name, xml)
    assert ok, errors


# ---- crear: pozo y bitácora (write) -----------------------------------------

@pytest.mark.parametrize("zone", ["-06:00", "+05:30", "+00:00", "Z", "+23:59", "-23:59"])
def test_well_with_a_valid_time_zone_conforms_to_write(zone):
    _assert_create_valid("obj_well.xsd", o.well_xml("W1", "Pozo Alfa", time_zone=zone))


def test_well_name_with_markup_characters_conforms_and_round_trips():
    name = 'Pozo & "Norte" <prueba>'
    xml = o.well_xml("W1", name, time_zone="-06:00")
    _assert_create_valid("obj_well.xsd", xml)
    assert object_ids(xml, "well")[0].name == name


def test_well_time_zone_is_read_back_from_schema_valid_xml():
    assert well_time_zone(o.well_xml("W1", "Pozo", time_zone="-06:00")) == "-06:00"


def test_wellbore_conforms_to_write():
    _assert_create_valid("obj_wellbore.xsd", o.wellbore_xml("W1", "B1", "Bitácora principal"))


def test_schema_does_not_require_time_zone_in_a_well_as_written():
    """Hecho fijado: el XSD de escritura acepta un pozo sin timeZone (el grupo grp_well es opcional
    en el objeto). Si el DataStore la exige, debe comprobarse en el servidor de pruebas; aquí no."""
    ok, _ = _validate(WRITE, "obj_well.xsd", o.well_xml("W1", "Pozo", time_zone=""))
    assert ok


# ---- consistencia del parser de zona con el esquema --------------------------

@pytest.mark.parametrize("zone", [
    "Z", "+00:00", "-06:00", "+14:00", "+15:00", "-12:00", "+23:59", "-23:59",
    "+24:00", "-06:60", "06:00", "GMT", "-06", "+5:30", "+05:3",
])
def test_time_zone_parser_agrees_with_the_write_schema(zone):
    """Si el esquema acepta el valor de timeZone, el parser debe leerlo; si lo rechaza, lo descarta."""
    schema_ok, _ = _validate(WRITE, "obj_well.xsd", o.well_xml("W1", "Pozo", time_zone=zone))
    assert (parse_offset_minutes(zone) is not None) == schema_ok


# ---- consultas: plantillas ----------------------------------------------------

@pytest.mark.parametrize("object_type,kwargs", [
    (ObjectType.WELL, {}),
    (ObjectType.WELLBORE, {"well_uid": "W1"}),
    (ObjectType.LOG, {"well_uid": "W1", "wellbore_uid": "B1"}),
])
def test_queries_are_templates_with_the_right_root_element(object_type, kwargs):
    """Una consulta es plantilla: no lleva los obligatorios de un objeto completo, así que no se
    valida contra el XSD de objeto. Se comprueban raíz, namespace y versión."""
    root = etree.fromstring(o.query_xml(object_type, **kwargs).encode("utf-8"))
    assert etree.QName(root).localname == object_type.value + "s"
    assert etree.QName(root).namespace == "http://www.witsml.org/schemas/1series"
    assert root.get("version") == "1.4.1.1"


# ---- logs: crear (write) y actualizar (update) --------------------------------

def test_log_with_a_depth_index_conforms_to_write():
    xml = o.log_xml("W1", "B1", "L1", "Registro", ("DEPT", "m"), [("DEPT", "m"), ("ROPA", "m/h")],
                    [["100.5", "12.0"], ["101.0", "11.8"]])
    _assert_create_valid("obj_log.xsd", xml)


def test_log_with_a_time_index_conforms_to_write():
    xml = o.log_xml("W1", "B1", "L1", "Registro", ("TIME", ""), [("TIME", ""), ("ROPA", "m/h")],
                    [["2026-12-30T18:00:00.000Z", "12.0"]], index_type=o.TIME_INDEX)
    _assert_create_valid("obj_log.xsd", xml)


def test_time_index_from_the_zone_conversion_is_a_valid_update():
    """La hora WITS (local del pozo) convertida a UTC debe ser un xsd:dateTime válido en UpdateInStore."""
    from datetime import datetime, timedelta, timezone
    local = datetime(2026, 12, 30, 12, 0, 0)               # 12:00 hora del pozo, en -06:00
    utc = local - timedelta(minutes=-360)                  # → 18:00 UTC
    index = iso_utc(utc.replace(tzinfo=timezone.utc))
    assert index == "2026-12-30T18:00:00.000Z"
    assert _XSD_DATE_TIME.match(index), index
    _assert_update_valid("obj_log.xsd", o.log_append_xml("W1", "B1", "L1", ["TIME", "ROPA"], ["", "m/h"],
                                                         [[index, "12.0"]]))


def test_log_append_rows_conform_to_update():
    _assert_update_valid("obj_log.xsd", o.log_append_xml("W1", "B1", "L1", ["DEPT", "ROPA"], ["m", "m/h"],
                                                         [["100.5", "12.0"]]))
