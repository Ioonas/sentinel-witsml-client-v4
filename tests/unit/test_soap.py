import xml.dom.minidom

from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.soap import envelope, log_xml, query_xml, soap_action, well_xml


def _valid_xml(text):
    xml.dom.minidom.parseString(text.encode("utf-8"))


def test_envelope_escapa_valores():
    sobre = envelope("WMLS_GetFromStore", {"OptionsIn": "a=1&b=2"})
    assert "a=1&amp;b=2" in sobre
    _valid_xml(sobre)


def test_accion_soap_del_store():
    assert soap_action("WMLS_UpdateInStore") == '"http://www.witsml.org/action/120/Store.WMLS_UpdateInStore"'


def test_query_usa_plural_correcto():
    q = query_xml(ObjectType.TRAJECTORY, well_uid="W1", uid="T1")
    assert "<trajectorys" in q
    assert 'uidWell="W1"' in q and 'uid="T1"' in q
    _valid_xml(q)


def test_well_xml_escapa_nombre():
    texto = well_xml("W&1", "Pozo <A>")
    assert "Pozo &lt;A&gt;" in texto
    _valid_xml(texto)


def test_log_incluye_index_curve():
    texto = log_xml(
        "W1", "B1", "L1", "Log prueba",
        index_curve=("MD", "m"),
        curves=[("MD", "m"), ("ROP", "m/h")],
        rows=[["100.0", "12.5"], ["101.0", "13.0"]],
    )
    assert "<indexCurve>MD</indexCurve>" in texto
    assert texto.count("<data>") == 2
    _valid_xml(texto)


def test_log_exige_indice_primero():
    try:
        log_xml("W1", "B1", "L1", "x", ("MD", "m"), [("ROP", "m/h"), ("MD", "m")], [["1", "2"]])
    except ValueError:
        return
    raise AssertionError("debió rechazar índice fuera de posición")
