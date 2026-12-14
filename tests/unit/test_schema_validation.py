"""
Valida el XML de escritura del cliente contra los esquemas oficiales WITSML 1.4.1.1
(generated_write_schemas). Requiere WITSML_XSD_DIR apuntando a esa carpeta del
paquete de datos de Energistics; si no está, la prueba se omite.
"""
import os
from pathlib import Path

import pytest

from features.witsml_transmission.domain import objects as o

XSD_DIR = os.environ.get("WITSML_XSD_DIR", "")
etree = pytest.importorskip("lxml.etree")
pytestmark = pytest.mark.skipif(not XSD_DIR or not Path(XSD_DIR).is_dir(),
                                reason="WITSML_XSD_DIR no configurado")

CASES = [
    ("well", lambda: o.well_xml("W1", "Pozo", time_zone="-06:00")),
    ("well", lambda: o.well_xml("", "Pozo sin uid")),
    ("wellbore", lambda: o.wellbore_xml("W1", "B1", "Wellbore", name_well="Pozo")),
    ("log", lambda: o.log_xml("W1", "B1", "L1", "Prof", ("MD", "m"),
                              [("MD", "m"), ("ROP", "m/h")], [["1", "2"], ["2", "3"]])),
    ("log", lambda: o.log_xml("W1", "B1", "L2", "Tiempo", ("TIME", "s"), [("TIME", "s"), ("ROP", "m/h")],
                              [["2026-01-01T00:00:00Z", "2"]], index_type=o.TIME_INDEX)),
    ("log", lambda: o.log_xml("W1", "B1", "L3", "Solo encabezado", ("MD", "m"), [("MD", "m")], [])),
    ("trajectory", lambda: o.trajectory_xml("W1", "B1", "T1", "Tray",
                                            [o.TrajectoryStation("S1", 100.0, tvd=99.5, incl=1.2, azi=45.0)])),
    ("mudLog", lambda: o.mudlog_xml("W1", "B1", "M1", "Mud", [o.GeologyInterval("G1", 100, 110)])),
]


@pytest.mark.parametrize("object_type,build", CASES)
def test_write_xml_conforms_to_official_schema(object_type, build):
    schema = etree.XMLSchema(etree.parse(str(Path(XSD_DIR) / f"obj_{object_type}.xsd")))
    doc = etree.fromstring(build().encode("utf-8"))
    assert schema.validate(doc), [e.message for e in schema.error_log]
