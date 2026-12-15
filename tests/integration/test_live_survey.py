"""
Extremo a extremo: survey en XLSX → diálogo de trayectoria (curvatura mínima) → DataStore,
y después agregar estaciones con la última existente como punto de enlace.
Requiere las variables de tests/integration/test_live_datastore.py y WMLS_ALLOW_WRITES=1.
"""
import os
import time

import pytest

from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.growing_service import GrowingService
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD and os.environ.get("WMLS_ALLOW_WRITES") == "1"),
                                reason="requiere credenciales y WMLS_ALLOW_WRITES=1")
TS = time.strftime("%Y%m%d%H%M%S")


def test_imported_survey_is_created_and_extended(tmp_path):
    from PySide6.QtWidgets import QApplication

    from features.witsml_transmission.presentation.growing_dialogs import TrajectoryDialog
    from features.witsml_transmission.presentation.witsml_controller import _tie_in
    from tests.unit.test_survey_files import make_xlsx

    QApplication.instance() or QApplication([])
    w, b, t = f"SWC-TEST-W-SV{TS}", f"SWC-TEST-B-SV{TS}", f"SWC-TEST-T-SV{TS}"
    rows = [["MD (ft)", "Inc (°)", "Azi (°)", "Tipo"], [0, 0, 0, "tie in point"]]
    rows += [[i * 95.0, round(max(0.0, (i * 95.0 - 500) / 100 * 2.0), 2), 132.0, "MWD"] for i in range(1, 16)]
    path = make_xlsx(tmp_path / "survey.xlsx", {"Survey": rows})
    with HttpxWmlsClient(URL, USER, PWD) as port:
        store, growing = StoreClient(port), GrowingService(port)
        store.add(ObjectType.WELL, o.well_xml(w, "SWC survey"))
        store.add(ObjectType.WELLBORE, o.wellbore_xml(w, b, "SWC survey wb", name_well="SWC survey"))
        try:
            dlg = TrajectoryDialog(None, DataObjectCap(10000, 0))
            dlg.uid.setText(t)
            dlg.name.setText("SWC survey MWD")
            dlg.import_file(path)
            dlg.vs_azimuth.setText("132")  # dirección del plan
            dlg.compute.setChecked(True)
            assert dlg.current_errors() == [], dlg.current_errors()
            form = dlg.form()
            growing.create(ObjectType.TRAJECTORY, w, b,
                           form.to_xml(w, b, name_well="SWC survey", name_wellbore="SWC survey wb"), t)
            nodes, _ = store.read_trajectory(w, b, t)
            assert len(nodes) == 16 and nodes[-1].values["md_uom"] == "ft"
            from features.witsml_transmission.domain.readers import trajectory_vs_azimuth
            header = port.get_from_store(ObjectType.TRAJECTORY, o.query_xml(ObjectType.TRAJECTORY, w, b, t),
                                         "returnElements=header-only")
            assert trajectory_vs_azimuth(header.xml_out) == 132
            last = nodes[-1].values
            assert float(last["tvd"]) < 1425 and float(last["dispEw"]) > 0 and float(last["dispNs"]) < 0
            assert "dls" in last and float(last["dls"]) == pytest.approx(2.0, abs=0.05)

            tie, unit = _tie_in(nodes)
            assert unit == "ft" and tie.md == 1425
            more = TrajectoryDialog(None, DataObjectCap(10000, 0), append_to=t, name="SWC survey MWD",
                                    existing_uids=frozenset(n.uid for n in nodes), tie_in=tie, length_uom=unit)
            more.paste_rows("1520,,20,132\n1615,,22,132")
            more.compute.setChecked(True)
            assert more.current_errors() == [], more.current_errors()
            stations = more.form().stations()
            assert [s.uid for s in stations] == ["S17", "S18"] and stations[0].tvd > tie.tvd
            growing.append(ObjectType.TRAJECTORY, w, b, t, o.trajectory_stations_update_xml(w, b, t, stations))
            nodes, _ = store.read_trajectory(w, b, t)
            assert len(nodes) == 18 and float(nodes[-1].values["tvd"]) > float(nodes[-3].values["tvd"])
        finally:
            store.delete(ObjectType.TRAJECTORY, o.query_xml(ObjectType.TRAJECTORY, w, b, t))
            store.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
            store.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
