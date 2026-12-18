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
    ("log", lambda: o.log_xml("W1", "B1", "L4", "Con nulos", ("MD", "m"), [("MD", "m"), ("ROP", "m/h")],
                              [["1", ""], ["2", "3"]], null_value="-999.25")),
    ("trajectory", lambda: o.trajectory_xml("W1", "B1", "T1", "Tray",
                                            [o.TrajectoryStation("S1", 100.0, tvd=99.5, incl=1.2, azi=45.0)])),
    ("trajectory", lambda: o.trajectory_xml("W1", "B1", "T2", "Survey completo", [
        o.TrajectoryStation("S1", 0.0, type_traj_station="tie in point", tvd=0.0, incl=0.0, azi=0.0,
                            disp_ns=0.0, disp_ew=0.0, vert_sect=0.0, dls=0.0),
        o.TrajectoryStation("S2", 100.0, "ft", "unknown", tvd=99.9, incl=2.5, azi=45.0, disp_ns=1.5,
                            disp_ew=1.5, vert_sect=2.1, dls=2.5, dls_uom="dega/100ft")], azi_vert_sect=184.39)),
    ("mudLog", lambda: o.mudlog_xml("W1", "B1", "M1", "Mud", [o.GeologyInterval("G1", 100, 110)])),
]


@pytest.mark.parametrize("object_type,build", CASES)
def test_write_xml_conforms_to_official_schema(object_type, build):
    schema = etree.XMLSchema(etree.parse(str(Path(XSD_DIR) / f"obj_{object_type}.xsd")))
    doc = etree.fromstring(build().encode("utf-8"))
    assert schema.validate(doc), [e.message for e in schema.error_log]
