from features.witsml_transmission.presentation.summary import pretty_xml, summarize

XML = ('<wells xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"><well uid="W1">'
       '<name>Pozo 1</name><timeZone>-06:00</timeZone>'
       '<commonData><dTimLastChange>2026-12-14T21:00:00Z</dTimLastChange></commonData></well></wells>')


def test_summary_has_uid_name_and_local_time():
    rows = dict(summarize(XML))
    assert rows["UID"] == "W1" and rows["Nombre"] == "Pozo 1" and rows["Zona horaria"] == "-06:00"
    assert "(UTC" in rows["Último cambio"]


def test_pretty_xml_keeps_default_namespace():
    out = pretty_xml(XML)
    assert "ns0:" not in out and "\n" in out


def test_empty_inputs():
    assert summarize("") == [] and pretty_xml("") == ""
