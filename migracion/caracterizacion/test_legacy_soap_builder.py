"""Caracterización de soap_builder del cliente viejo (legacy/, solo lectura).

Fija el comportamiento actual antes de migrar. Se ejecuta desde la carpeta del cliente viejo:
    cd legacy/sentinel-witslm-cliente && python -m pytest ../../migracion/caracterizacion -q
"""
import datetime

import pytest

from features.witsml_transmission.domain import soap_builder as sb


@pytest.mark.parametrize("raw, expected", [
    (None, "-999.25"),
    ("nan", "-999.25"),
    ("inf", "-999.25"),
    ("null", "-999.25"),
    ("0", "0"),
    (0.0, "0"),
    (" 7 ", "7"),
    ("12.5", "12.5"),
    ("abc", "abc"),  # no numérico: se conserva para que el llamador decida
])
def test_sanitize_wits_value_maps_nulls_and_keeps_text(raw, expected):
    assert sb.sanitize_wits_value(raw) == expected


def test_escape_text_protects_markup():
    assert sb._escape_text("<a>&") == "&lt;a&gt;&amp;"


def test_escape_attr_also_escapes_quotes():
    assert sb._escape_attr('x"<&') == "x&quot;&lt;&amp;"


def test_data_values_are_escaped_before_entering_the_xml():
    # Los valores de datos pasan por sanitize y luego por _escape_text: el markup no se inyecta.
    assert sb._escape_text(sb.sanitize_wits_value("<x>")) == "&lt;x&gt;"


def test_datetime_uses_the_fixed_mexico_offset_even_for_naive_values():
    # Hallazgo C: la zona horaria es fija (-06:00), no la del equipo.
    out = sb.format_witsml_datetime(datetime.datetime(2026, 12, 30, 12, 0, 0))
    assert out == "2026-12-30T12:00:00.000-06:00"


def test_utc_datetime_is_converted_to_mexico_offset():
    dt = datetime.datetime(2026, 12, 30, 12, 0, 0, tzinfo=datetime.timezone.utc)
    assert sb.format_witsml_datetime(dt) == "2026-12-30T06:00:00.000-06:00"


def test_schema_details_per_version():
    assert sb.get_schema_details("RN") == ("http://www.witsml.org/schemas/1series", "1.4.1.1")
    assert sb.get_schema_details("XX") == ("http://www.witsml.org/schemas/131", "1.3.1.1")


def test_version_envelope_declares_the_witsml_body_namespace():
    xml = sb.build_get_version_soap()
    assert xml.startswith("<?xml")
    assert sb.WITSML_BODY_NS in xml
    assert "soapenv:Body" in xml
